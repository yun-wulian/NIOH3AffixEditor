"""Build parameterized scroll-rule variants from unpacked game archives."""

from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

from dump_affix_names import load_archive_entry, load_simplified_chinese_localizations


DEFAULT_ARCHIVE_DIR = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
DEFAULT_CSV = ROOT / "Resources" / "scroll_rule_variants.csv"
DEFAULT_CANDIDATE_CSV = ROOT / "Resources" / "scroll_rule_candidates.csv"
DEFAULT_AUDIT = ROOT / "tools" / "generated" / "scroll_rule_variants.json"

AUTO_HASH = 0x034BA650
DROP_HASH = 0x0378F7D2
ICHINAN_HASH = 0x03606B44
COMPANION_HASH = 0x0377EE67
AUTO_RECOVERY_HASH = 0x03692EB8

CSV_FIELDS = (
    "family",
    "target",
    "tier",
    "display",
    "rule_id",
    "selection_key",
    "target_id",
    "target_hash",
    "rank_delta",
    "raw_max",
    "subtype",
    "selectable",
)
CANDIDATE_FIELDS = (
    "rule_id", "selection_key", "rank_delta",
    "weight1", "weight2", "weight3", "weight4", "weight5",
    "conflict_key1", "conflict_key2", "enabled",
)


class BuildError(ValueError):
    pass


def format_number(value: float) -> str:
    return f"{value:g}"


def with_rank(display: str, rank_delta: float) -> str:
    sign = "+" if rank_delta > 0 else ""
    return f"{display} | 点数 {sign}{format_number(rank_delta)}"


def apply_tier(name: str, tier: str) -> str:
    if "{}" in name:
        return name.replace("{}", tier)
    return f"{name}{tier}" if tier else name


def records(data: bytes, stride: int, header: int = 8):
    payload = len(data) - header
    if payload < 0 or payload % stride:
        raise BuildError(
            f"table length {len(data)} is not header {header} plus a multiple of 0x{stride:X}"
        )
    for offset in range(header, len(data), stride):
        yield data[offset : offset + stride]


def build_rows(archive_dir: Path) -> list[dict]:
    locale, _ = load_simplified_chinese_localizations(archive_dir, "archive_17.bin")
    rules, _ = load_archive_entry(archive_dir, "archive_03.bin", 1116)
    skills, _ = load_archive_entry(archive_dir, "archive_03.bin", 235)
    drop_links, _ = load_archive_entry(archive_dir, "archive_03.bin", 758)
    graces, _ = load_archive_entry(archive_dir, "archive_03.bin", 278)
    characters, _ = load_archive_entry(archive_dir, "archive_03.bin", 970)

    auto_names: dict[int, tuple[int, str]] = {}
    for row in records(skills, 0x1A0):
        target_id = struct.unpack_from("<H", row, 0x152)[0]
        name_hash = struct.unpack_from("<I", row, 0x68)[0]
        if target_id and name_hash in locale:
            auto_names[target_id] = (name_hash, locale[name_hash])

    grace_names: dict[int, tuple[int, str]] = {}
    for row in records(graces, 0x70):
        grace_id = struct.unpack_from("<H", row, 0x0C)[0]
        name_hash = struct.unpack_from("<I", row, 0x2C)[0]
        if grace_id and name_hash in locale:
            grace_names[grace_id] = (name_hash, locale[name_hash])

    drop_names: dict[int, tuple[int, str]] = {}
    for row in records(drop_links, 0xD8):
        target_id, grace_id = struct.unpack_from("<HH", row, 0)
        if target_id and grace_id in grace_names:
            drop_names[target_id] = grace_names[grace_id]

    companion_ids = {
        struct.unpack_from("<I", row, 0x04)[0]
        for row in records(rules, 0x38)
        if struct.unpack_from("<I", row, 0x0C)[0] == COMPANION_HASH
    }
    companion_names: dict[int, tuple[int, str]] = {}
    for target_id in companion_ids:
        needle = struct.pack("<I", target_id)
        candidates: set[tuple[int, str]] = set()
        start = 0
        while (offset := characters.find(needle, start)) >= 0:
            if offset + 0x40 <= len(characters):
                name_hash = struct.unpack_from("<I", characters, offset + 0x3C)[0]
                if name_hash in locale:
                    candidates.add((name_hash, locale[name_hash]))
            start = offset + 1
        if len(candidates) != 1:
            raise BuildError(
                f"companion 0x{target_id:X} resolved to {sorted(candidates)!r}"
            )
        companion_names[target_id] = candidates.pop()

    result: list[dict] = []
    for row in records(rules, 0x38):
        name_hash = struct.unpack_from("<I", row, 0x0C)[0]
        rule_id = struct.unpack_from("<H", row, 0x00)[0]
        rank_delta = struct.unpack_from("<f", row, 0x14)[0]
        raw_max = struct.unpack_from("<f", row, 0x18)[0]
        selection_key = struct.unpack_from("<H", row, 0x20)[0]
        subtype = struct.unpack_from("<H", row, 0x34)[0]
        selectable = (row[0x36] & 1) != 0

        if rule_id == 0 or selection_key == 0:
            continue

        if name_hash == AUTO_HASH:
            family = "automatic_activation"
            target_id = struct.unpack_from("<H", row, 0x30)[0]
            if target_id == 0 and not selectable:
                target_hash, target = 0, "（未启用）"
            else:
                target_hash, target = auto_names.get(target_id, (0, f"未知符术 0x{target_id:04X}"))
            value = int(raw_max / 60.0)
            tier = f"{value}秒"
            display = f"自动发动（{target}）{tier}"
        elif name_hash == DROP_HASH:
            family = "preferred_drop"
            target_id = struct.unpack_from("<H", row, 0x32)[0]
            target_hash, target = drop_names.get(target_id, (0, f"未知恩宠 0x{target_id:04X}"))
            value = int(raw_max / 10.0)
            tier = f"+{value}%"
            display = f"优先掉落率上升（{target}）{tier}"
        elif name_hash == ICHINAN_HASH:
            family = "ichinan"
            target_id = subtype
            target_hash = struct.unpack_from("<I", row, 0x08)[0]
            target = locale.get(target_hash, f"未知对象 0x{target_hash:08X}")
            value = int(raw_max / 10.0)
            tier = f"+{value}%"
            display = f"一难横行（{target}）{tier}"
        elif name_hash == COMPANION_HASH:
            family = "companion"
            target_id = struct.unpack_from("<I", row, 0x04)[0]
            target_hash, target = companion_names.get(
                target_id, (0, f"未知同行者 0x{target_id:08X}")
            )
            tier = ""
            display = f"同行者（{target}）"
        else:
            family = "generic"
            target_id = 0
            target_hash = name_hash
            target = locale.get(name_hash, f"未知规则 0x{name_hash:08X}")
            if name_hash == AUTO_RECOVERY_HASH:
                tier = f"{format_number(raw_max / 60.0)}秒"
            elif raw_max:
                tier = f"+{format_number(raw_max / 10.0)}%"
            else:
                tier = ""
            display = apply_tier(target, tier)

        display = with_rank(display, rank_delta)

        result.append(
            {
                "family": family,
                "target": target,
                "tier": tier,
                "display": display,
                "rule_id": rule_id,
                "selection_key": selection_key,
                "target_id": target_id,
                "target_hash": target_hash,
                "rank_delta": rank_delta,
                "raw_max": raw_max,
                "subtype": subtype,
                "selectable": selectable,
            }
        )

    expected = {
        "automatic_activation": 103,
        "preferred_drop": 60,
        "ichinan": 69,
        "companion": 13,
        "generic": 55,
    }
    actual = {family: sum(row["family"] == family for row in result) for family in expected}
    if actual != expected:
        raise BuildError(f"unexpected family counts: {actual}, expected {expected}")
    unresolved = [
        row for row in result
        if row["selectable"]
        and row["family"] in ("automatic_activation", "preferred_drop", "ichinan", "companion")
        and row["target_hash"] == 0
    ]
    if unresolved:
        raise BuildError(f"{len(unresolved)} parameterized rule target(s) could not be resolved")
    return sorted(result, key=lambda row: (row["family"], row["target"], row["raw_max"]))


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        for source in rows:
            row = dict(source)
            row["rule_id"] = f"0x{source['rule_id']:04X}"
            row["selection_key"] = f"0x{source['selection_key']:04X}"
            row["target_id"] = f"0x{source['target_id']:04X}"
            row["target_hash"] = f"0x{source['target_hash']:08X}"
            row["rank_delta"] = f"{source['rank_delta']:g}"
            row["raw_max"] = f"{source['raw_max']:g}"
            row["subtype"] = f"0x{source['subtype']:04X}"
            row["selectable"] = "true" if source["selectable"] else "false"
            writer.writerow(row)


def build_candidate_rows(archive_dir: Path) -> list[dict]:
    rules, _ = load_archive_entry(archive_dir, "archive_03.bin", 1116)
    conflict_table, _ = load_archive_entry(archive_dir, "archive_03.bin", 582)
    active_conflicts = {
        struct.unpack_from("<H", row, 0x08)[0]
        for row in records(conflict_table, 0x18)
        if (row[0x0C] & 1) != 0
    }
    result: list[dict] = []
    for row in records(rules, 0x38):
        weights = struct.unpack_from("<5H", row, 0x22)
        conflicts = struct.unpack_from("<2H", row, 0x2C)
        result.append(
            {
                "rule_id": struct.unpack_from("<H", row, 0x00)[0],
                "selection_key": struct.unpack_from("<H", row, 0x20)[0],
                "rank_delta": struct.unpack_from("<f", row, 0x14)[0],
                **{f"weight{index + 1}": value for index, value in enumerate(weights)},
                "conflict_key1": conflicts[0] if conflicts[0] in active_conflicts else 0,
                "conflict_key2": conflicts[1] if conflicts[1] in active_conflicts else 0,
                "enabled": (row[0x36] & 1) != 0,
            }
        )
    if len(result) != 301:
        raise BuildError(f"unexpected Entry 1116 candidate count: {len(result)}")
    return result


def write_candidate_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CANDIDATE_FIELDS, lineterminator="\n")
        writer.writeheader()
        for source in rows:
            row = dict(source)
            for field in ("rule_id", "selection_key", "conflict_key1", "conflict_key2"):
                row[field] = f"0x{source[field]:04X}"
            row["rank_delta"] = f"{source['rank_delta']:g}"
            row["enabled"] = "true" if source["enabled"] else "false"
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build parameterized scroll-rule variants")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--csv-out", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--candidate-csv-out", type=Path, default=DEFAULT_CANDIDATE_CSV)
    parser.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT)
    args = parser.parse_args()
    try:
        rows = build_rows(args.archive_dir)
        candidates = build_candidate_rows(args.archive_dir)
        write_csv(args.csv_out, rows)
        write_candidate_csv(args.candidate_csv_out, candidates)
        args.audit_out.parent.mkdir(parents=True, exist_ok=True)
        args.audit_out.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, BuildError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    counts = {family: sum(row["family"] == family for row in rows) for family in (
        "automatic_activation", "preferred_drop", "ichinan", "companion", "generic"
    )}
    print(f"built {len(rows)} variants: {counts}")
    print(f"csv: {args.csv_out}")
    print(f"candidates: {args.candidate_csv_out}")
    print(f"audit: {args.audit_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
