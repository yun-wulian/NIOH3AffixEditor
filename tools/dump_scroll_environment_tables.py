"""Dump the two read-only runtime tables used by the scroll environment decoder."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import frida


MODULE = "Nioh3.exe"
ENVIRONMENT_MANAGER_POINTER_RVA = 0x45B1E00

JS = r"""
'use strict';
const mod = Process.findModuleByName(%s);
const manager = mod.base.add(%d).readPointer();

function bytes(address, count) {
  return Array.from(new Uint8Array(address.readByteArray(count)));
}

function table(offset, stride) {
  const wrapper = manager.add(offset).readPointer();
  const block = wrapper.readPointer();
  const count = block.add(4).readU32();
  const index = wrapper.add(0x20).readPointer();
  const begin = index.add(8).readPointer();
  const end = index.add(0x10).readPointer();
  const indexLength = end.sub(begin).toInt32();
  return {
    manager_offset: offset,
    stride: stride,
    count: count,
    records: bytes(block.add(8), count * stride),
    index_entries: indexLength >= 0 && indexLength <= 0x10000
      ? bytes(begin, indexLength) : []
  };
}

send({kind: 'scroll_environment_tables',
      manager: manager.toString(),
      table_a80: table(0xa80, 0x1c),
      table_a98: table(0xa98, 0x30),
      table_a88: table(0xa88, 0x34)});
""" % (json.dumps(MODULE), ENVIRONMENT_MANAGER_POINTER_RVA)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", type=Path,
        default=Path("tools/captures/scroll_environment_tables.json"),
    )
    args = parser.parse_args()
    device = frida.get_local_device()
    process = next(
        (item for item in device.enumerate_processes() if item.name.casefold() == MODULE.casefold()),
        None,
    )
    if process is None:
        print(f"ERROR: {MODULE} not found")
        return 1
    session = device.attach(process.pid)
    script = session.create_script(JS)
    result: list[dict] = []

    def on_message(message: dict, _data: bytes | None) -> None:
        if message["type"] == "send":
            result.append(message["payload"])
        else:
            print(json.dumps(message, ensure_ascii=False), flush=True)

    script.on("message", on_message)
    script.load()
    deadline = time.time() + 5
    while not result and time.time() < deadline:
        time.sleep(0.05)
    if not result:
        print("ERROR: no table data received")
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result[0], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name in ("table_a80", "table_a98", "table_a88"):
        table = result[0][name]
        print(
            f"{name}: count={table['count']} stride=0x{table['stride']:X} "
            f"index_bytes={len(table['index_entries'])}"
        )
    print(f"out: {args.out}")
    script.unload()
    session.detach()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
