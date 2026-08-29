"""Enrich the exhaustive enemy-combination catalog with Chinese names."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from dump_affix_names import load_simplified_chinese_localizations  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=ROOT / "tools/generated/scroll_enemy_combinations.csv")
    parser.add_argument("--archive-dir", type=Path, default=Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive"))
    parser.add_argument("--out", type=Path, default=ROOT / "Resources/scroll_enemy_combinations.csv")
    args = parser.parse_args()
    locale, _ = load_simplified_chinese_localizations(args.archive_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    missing: set[int] = set()
    count = 0
    with args.catalog.open(encoding="utf-8-sig", newline="") as source, args.out.open("w", encoding="utf-8", newline="") as target:
        reader = csv.DictReader(source)
        fields = ("seed", "enemy1", "enemy2", "enemy3", "hash1", "hash2", "hash3")
        writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in reader:
            hashes = [int(row[f"hash{i}"], 0) for i in range(1, 4)]
            names = []
            for value in hashes:
                if value == 0:
                    names.append("")
                elif value in locale:
                    names.append(locale[value])
                else:
                    missing.add(value)
                    names.append(f"未知敌人 0x{value:08X}")
            writer.writerow({
                "seed": row["seed"],
                "enemy1": names[0], "enemy2": names[1], "enemy3": names[2],
                "hash1": row["hash1"], "hash2": row["hash2"], "hash3": row["hash3"],
            })
            count += 1
    print(f"rows={count} missing_hashes={len(missing)} out={args.out}")
    if missing:
        print("missing=" + ",".join(f"0x{x:08X}" for x in sorted(missing)))
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
