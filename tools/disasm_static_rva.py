"""Disassemble an RVA directly from the on-disk executable; never attaches to the game."""

from __future__ import annotations

import argparse
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_64, Cs


DEFAULT_EXE = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\Nioh3.exe")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("rva", type=lambda text: int(text, 0))
    parser.add_argument("--size", type=lambda text: int(text, 0), default=0x400)
    parser.add_argument("--exe", type=Path, default=DEFAULT_EXE)
    args = parser.parse_args()

    image = pefile.PE(str(args.exe), fast_load=True)
    offset = image.get_offset_from_rva(args.rva)
    with args.exe.open("rb") as stream:
        stream.seek(offset)
        code = stream.read(args.size)
    base = image.OPTIONAL_HEADER.ImageBase
    for instruction in Cs(CS_ARCH_X86, CS_MODE_64).disasm(code, base + args.rva):
        print(
            f"{instruction.address - base:08X}: "
            f"{instruction.mnemonic:<8} {instruction.op_str}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
