"""Build the embedded tables used by the offline scroll enemy selector.

The source data is read from the installed game's archives.  The generated
CSV is self-contained; the editor never needs the game archives at runtime.
"""

from __future__ import annotations

import argparse
import csv
import struct
import sys
from pathlib import Path


TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_ARCHIVE_DIR = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
DEFAULT_OUTPUT = TOOLS_DIR.parent / "Resources" / "scroll_enemy_tables.csv"


def records(data: bytes, stride: int) -> list[bytes]:
    if len(data) < 8 or (len(data) - 8) % stride:
        raise ValueError(f"invalid 0x{stride:X}-byte table length {len(data)}")
    return [data[offset : offset + stride] for offset in range(8, len(data), stride)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build scroll enemy selector tables")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    sys.path.insert(0, str(TOOLS_DIR))
    from dump_affix_names import load_archive_entry

    candidates, _ = load_archive_entry(args.archive_dir, "archive_03.bin", 740)
    low, _ = load_archive_entry(args.archive_dir, "archive_03.bin", 791)
    high, _ = load_archive_entry(args.archive_dir, "archive_03.bin", 544)
    characters, _ = load_archive_entry(args.archive_dir, "archive_03.bin", 970)

    character_fields: dict[int, tuple[int, int]] = {}
    count = struct.unpack_from("<I", characters, 4)[0]
    for index in range(count):
        base = 8 + index * 0x398
        if base + 0x398 > len(characters):
            break
        enemy_id = struct.unpack_from("<I", characters, base + 0x64)[0]
        enemy_class = struct.unpack_from("<I", characters, base + 0x80)[0]
        name_hash = struct.unpack_from("<I", characters, base + 0xA0)[0]
        character_fields[enemy_id] = (enemy_class, name_hash)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((
            "type", "index", "enemy_id", "name_hash", "enemy_class",
            "auxiliary", "cost", "restriction_bits", "category_mask",
            "relation_group", "subtype_requirement", "kind",
            "environment_link", "data_hex",
        ))
        for index, row in enumerate(records(candidates, 0x1C)):
            enemy_id = struct.unpack_from("<I", row, 4)[0]
            enemy_class, name_hash = character_fields.get(enemy_id, (0xFFFFFFFF, 0))
            writer.writerow((
                "candidate", index, f"0x{enemy_id:08X}", f"0x{name_hash:08X}",
                enemy_class, f"0x{struct.unpack_from('<I', row, 8)[0]:08X}",
                format(struct.unpack_from("<f", row, 0x0C)[0], ".9g"),
                f"0x{struct.unpack_from('<H', row, 0x14)[0]:04X}", row[0x16],
                row[0x18], row[0x19], row[0x1A], row[0x1B], "",
            ))
        for table_type, rows in (("low", records(low, 0x30)), ("high", records(high, 0x34))):
            for index, row in enumerate(rows):
                writer.writerow((table_type, index, "", "", "", "", "", "", "", "", "", "", "", row.hex()))

    print(f"candidates={len(records(candidates, 0x1C))} low={len(records(low, 0x30))} high={len(records(high, 0x34))}")
    print(f"out: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
