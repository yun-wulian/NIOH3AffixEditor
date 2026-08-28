"""Read-only tracer for the soul-core preview copy routine.

The hook location was observed in the Nioh3.exe version used by this project:
    Nioh3.exe+0x572863: mov [rcx+0x1c], eax

It captures the source record in RDX before that instruction runs. Runtime heap
addresses change every game launch; this script resolves the module base each
time and writes captures to tools/captures/soul_core_copy.jsonl.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import frida


MODULE_NAME = "Nioh3.exe"
DEFAULT_RVA = 0x572863
EXPECTED_INSTRUCTION = bytes.fromhex("89 41 1C")
DEFAULT_RECORD_SIZE = 0xE4
DEFAULT_POINTEE_SIZE = 0x100
DEFAULT_OUTPUT = Path("tools/captures/soul_core_copy.jsonl")


SCRIPT_SOURCE = r"""
const moduleName = %MODULE_NAME%;
const rva = ptr(%RVA%);
const expected = [%EXPECTED_BYTES%];
const recordSize = %RECORD_SIZE%;
const pointeeSize = %POINTEE_SIZE%;

function bytesToHex(buffer) {
    if (buffer === null) return null;
    return Array.from(new Uint8Array(buffer), byte => byte.toString(16).padStart(2, "0")).join("").toUpperCase();
}

const module = Process.findModuleByName(moduleName);
if (module === null) {
    send({ kind: "error", message: "Module not found: " + moduleName });
} else {
    const target = module.base.add(rva);
    const actual = new Uint8Array(target.readByteArray(expected.length));
    const matches = actual.every((value, index) => value === expected[index]);

    send({
        kind: "ready",
        module: module.name,
        base: module.base.toString(),
        rva: rva.toString(),
        target: target.toString(),
        actualBytes: Array.from(actual),
        expectedBytes: expected,
        instructionMatches: matches
    });

    if (matches) {
        Interceptor.attach(target, {
            onEnter() {
                const source = this.context.rdx;
                const targetRecord = this.context.rcx;
                const value = this.context.rax.toUInt32();
                let record = null;
                let recordReadError = null;
                let pointee = null;
                let pointeeReadError = null;
                let affixPointer = NULL;

                try {
                    record = source.readByteArray(recordSize);
                    affixPointer = source.add(0x28).readPointer();
                    if (!affixPointer.isNull()) {
                        pointee = affixPointer.readByteArray(pointeeSize);
                    }
                } catch (error) {
                    if (record === null) {
                        recordReadError = String(error);
                    } else {
                        pointeeReadError = String(error);
                    }
                }

                send({
                    kind: "capture",
                    timestampMs: Date.now(),
                    source: source.toString(),
                    target: targetRecord.toString(),
                    eax: value,
                    affixPointer: affixPointer.toString(),
                    recordReadError: recordReadError,
                    pointeeReadError: pointeeReadError,
                    pointeeHex: bytesToHex(pointee)
                }, record);
            }
        });
    }
}
"""


def parse_int(value: str) -> int:
    return int(value, 0)


def read_unsigned(data: bytes, offset: int, format_string: str) -> int | None:
    size = struct.calcsize(format_string)
    if len(data) < offset + size:
        return None
    return struct.unpack_from(format_string, data, offset)[0]


def record_summary(data: bytes) -> dict[str, int | None]:
    """Known copied fields, named by offset until their game meaning is verified."""
    return {
        "u16_06": read_unsigned(data, 0x06, "<H"),
        "u16_08": read_unsigned(data, 0x08, "<H"),
        "u16_0a": read_unsigned(data, 0x0A, "<H"),
        "u16_0c": read_unsigned(data, 0x0C, "<H"),
        "u8_0e": read_unsigned(data, 0x0E, "<B"),
        "u8_0f": read_unsigned(data, 0x0F, "<B"),
        "u16_10": read_unsigned(data, 0x10, "<H"),
        "u16_12": read_unsigned(data, 0x12, "<H"),
        "u32_14": read_unsigned(data, 0x14, "<I"),
        "u32_18": read_unsigned(data, 0x18, "<I"),
        "u32_1c": read_unsigned(data, 0x1C, "<I"),
        "pointer_28": read_unsigned(data, 0x28, "<Q"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Nioh 3 soul-core copy tracer")
    parser.add_argument("--pid", type=int, help="Nioh3.exe process ID; auto-detected when omitted")
    parser.add_argument("--rva", type=parse_int, default=DEFAULT_RVA, help="Hook RVA, default: 0x572863")
    parser.add_argument("--record-size", type=parse_int, default=DEFAULT_RECORD_SIZE)
    parser.add_argument("--pointee-size", type=parse_int, default=DEFAULT_POINTEE_SIZE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if args.record_size <= 0 or args.record_size > 0x1000:
        parser.error("--record-size must be between 1 and 0x1000")
    if args.pointee_size <= 0 or args.pointee_size > 0x1000:
        parser.error("--pointee-size must be between 1 and 0x1000")

    device = frida.get_local_device()
    process = None
    for candidate in device.enumerate_processes():
        if args.pid == candidate.pid or (args.pid is None and candidate.name.lower() == MODULE_NAME.lower()):
            process = candidate
            break

    if process is None:
        print("Nioh3.exe is not running, or --pid does not identify a running process.", file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    session = device.attach(process.pid)
    source = (
        SCRIPT_SOURCE.replace("%MODULE_NAME%", json.dumps(MODULE_NAME))
        .replace("%RVA%", hex(args.rva))
        .replace("%EXPECTED_BYTES%", ", ".join(f"0x{byte:02X}" for byte in EXPECTED_INSTRUCTION))
        .replace("%RECORD_SIZE%", str(args.record_size))
        .replace("%POINTEE_SIZE%", str(args.pointee_size))
    )
    script = session.create_script(source)
    capture_count = 0

    def on_message(message: dict, data: bytes | None) -> None:
        nonlocal capture_count
        if message["type"] == "error":
            print(message["stack"], file=sys.stderr)
            return
        if message["type"] != "send":
            print(message, file=sys.stderr)
            return

        payload = message["payload"]
        if payload["kind"] == "ready":
            actual = bytes(payload["actualBytes"]).hex(" ").upper()
            expected = bytes(payload["expectedBytes"]).hex(" ").upper()
            print(f"Attached to PID {process.pid}; {payload['module']} base={payload['base']}")
            print(f"Hook {payload['target']} (RVA {payload['rva']}): actual={actual}, expected={expected}")
            if not payload["instructionMatches"]:
                print("Instruction mismatch. No hook was installed; check game version/RVA.", file=sys.stderr)
            return

        if payload["kind"] == "error":
            print(payload["message"], file=sys.stderr)
            return
        if payload["kind"] != "capture":
            print(payload, file=sys.stderr)
            return

        record = bytes(data or b"")
        entry = {
            "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
            **payload,
            "recordSize": len(record),
            "recordHex": record.hex().upper(),
            "pointeeSize": len(bytes.fromhex(payload["pointeeHex"])) if payload["pointeeHex"] else 0,
            "pointeeHex": payload["pointeeHex"],
            "fields": record_summary(record),
        }
        with args.output.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=True) + "\n")

        capture_count += 1
        fields = entry["fields"]
        print(
            f"#{capture_count} rdx={payload['source']} rcx={payload['target']} "
            f"eax={payload['eax']} (0x{payload['eax']:X}) "
            f"+06={fields['u16_06']} +08={fields['u16_08']} +1C={fields['u32_1c']} "
            f"ptr+28={payload['affixPointer']}"
        )

    script.on("message", on_message)
    script.load()
    print(f"Writing captures to {args.output}. Select and switch soul cores; press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print(f"Stopped after {capture_count} captures.")
    finally:
        script.unload()
        session.detach()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
