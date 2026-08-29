"""Dump the scroll environment builder's code without installing hooks."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
RANGES = (
    # Local RNG constructor and next-float routine used by the enemy builder.
    (0x009DA000, 0x1000),
    (0x0030D000, 0x1000),
    # Includes the budget-constrained enemy-party selector called by
    # Nioh3.exe+0x1029440 (the helper starts at RVA 0x1026FD0).
    (0x1026000, 0x2000),
    (0x1028000, 0xC000),
    (0x20DD000, 0x5000),
)

JS = r"""
'use strict';
const mod = Process.findModuleByName(%s);
const ranges = %s;
send({kind: 'scroll_environment_code', ranges: ranges.map(item => {
  const address = mod.base.add(item.rva);
  return {rva: item.rva, size: item.size,
          code: Array.from(new Uint8Array(address.readByteArray(item.size)))};
})});
""" % (
    json.dumps(MODULE),
    json.dumps([{"rva": rva, "size": size} for rva, size in RANGES]),
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", type=Path,
        default=Path("tools/captures/scroll_environment_code.json"),
    )
    args = parser.parse_args()
    device = frida.get_local_device()
    process = next(
        (item for item in device.enumerate_processes()
         if item.name.casefold() == MODULE.casefold()),
        None,
    )
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1
    session = device.attach(process.pid)
    script = session.create_script(JS)
    result: list[dict] = []
    script.on(
        "message",
        lambda message, _data: result.append(message["payload"])
        if message["type"] == "send" else print(json.dumps(message)),
    )
    script.load()
    deadline = time.time() + 5
    while not result and time.time() < deadline:
        time.sleep(0.05)
    if not result:
        print("ERROR: no code received")
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result[0], ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for rva, size in RANGES:
        print(f"rva=0x{rva:X} size=0x{size:X}")
    print(f"out: {args.out}")
    script.unload()
    session.detach()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
