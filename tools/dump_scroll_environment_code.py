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
    # UI-side conversion of generated 0x14-byte enemy records into the
    # ordered 0x0C-byte summary array.  The renderer calls RVA 0x5F681C
    # immediately before localizing exactly the first three records.
    (0x005F6000, 0x3000),
    # Renderer-side vector helpers. RVA 0xF63FC0 appends converted enemy
    # summaries and RVA 0xF63FFC appends their name hashes for UI text.
    # The range starting at 0xF54000 contains the concrete sorting templates
    # reached from the final-summary wrappers (notably 0xF5CD50/0xF55200).
    (0x00F54000, 0xC000),
    (0x00F06000, 0x3000),
    (0x00F63000, 0x3000),
    # Exact final-summary transformation called after RVA 0x1F0C6B9 has
    # flattened the generated 0x14-byte groups.  These helpers operate on the
    # 0x0C-byte summary vector immediately before the UI reads its first three
    # entries, so this is the ordering/filtering chain we need to reproduce.
    (0x00F69000, 0x5000),  # 0xF69DE0, 0xF6B7C0, 0xF6C360
    (0x00F8D000, 0x2000),  # 0xF8DA10
    # Caller and loop that build the ordered 0x0C record array consumed at
    # RVA 0x1F0C843 and then pass records to the localization path.
    (0x01F0B000, 0x3000),
    # Related renderer-side caller observed above the three-name renderer.
    (0x01EC2000, 0x3000),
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
