"""Compile captured scroll enemy/terrain environments into an editor CSV."""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CAPTURE = ROOT / "tools" / "captures" / "scroll_environment_presets.json"
DEFAULT_CSV = ROOT / "Resources" / "scroll_environment_presets.csv"
DEFAULT_AUDIT = ROOT / "tools" / "generated" / "scroll_environment_presets.json"
FIELDS = (
    "name", "preset_id", "preset_copy_id", "parameter_code", "flags",
    "mission_variant", "source_seed", "environment_key", "terrain_kind",
    "enemies", "excluded_selection_keys", "enemy_name_hashes",
)
MARKUP = re.compile(r"^\^[0-9]+~[^~]+~")


class BuildError(ValueError):
    pass


def build_rows(capture: Path) -> list[dict]:
    try:
        events = json.loads(capture.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"cannot read {capture}: {exc}") from exc
    if not isinstance(events, list):
        raise BuildError("capture root must be an array")

    sequences: dict[int, list[dict]] = defaultdict(list)
    for event in events:
        if isinstance(event, dict) and isinstance(event.get("sequence"), int):
            sequences[event["sequence"]].append(event)

    result: list[dict] = []
    seen_headers: set[tuple[int, ...]] = set()
    for sequence, group in sorted(sequences.items()):
        header = next((item for item in group if item.get("kind") == "environment_scroll"), None)
        decoded = next(
            (item for item in group if item.get("kind") == "environment_seed_decoded"), None
        )
        exclusions = next(
            (item for item in group if item.get("kind") == "environment_rule_exclusions"), None
        )
        if header is None or decoded is None or exclusions is None:
            continue
        decoded_bytes = decoded.get("decoded")
        if not isinstance(decoded_bytes, list) or len(decoded_bytes) < 32:
            raise BuildError(f"sequence {sequence}: incomplete decoded seed output")
        header_key = tuple(
            int(header[field]) for field in (
                "preset_id", "preset_copy_id", "parameter_code", "flags",
                "mission_variant", "terrain_seed",
            )
        )
        if header_key in seen_headers:
            continue
        seen_headers.add(header_key)

        enemy_events = [
            item
            for item in group
            if item.get("kind") == "environment_localization"
            and item.get("callsite_rva") == "0x1f0ce26"
            and item.get("text")
        ]
        enemies = [MARKUP.sub("", str(item["text"])) for item in enemy_events]
        if not enemies:
            raise BuildError(f"sequence {sequence}: no rendered enemy names")
        is_hell = any(
            item.get("kind") == "environment_localization"
            and item.get("callsite_rva") == "0x1f0e0b3"
            for item in group
        )
        terrain_kind = "地狱" if is_hell else "通常"
        enemy_text = "／".join(enemies)
        raw_exclusions = exclusions.get("excluded_selection_keys", [])
        real_exclusions = [
            int(key) for key in raw_exclusions
            if isinstance(key, int) and key not in (0, 0xFFFF)
        ]
        result.append({
            "name": f"{enemy_text} · {terrain_kind}",
            "preset_id": header_key[0],
            "preset_copy_id": header_key[1],
            "parameter_code": header_key[2],
            "flags": header_key[3],
            "mission_variant": header_key[4],
            "source_seed": header_key[5],
            "environment_key": int(decoded_bytes[30]) | (int(decoded_bytes[31]) << 8),
            "terrain_kind": terrain_kind,
            "enemies": enemy_text,
            "excluded_selection_keys": real_exclusions,
            "enemy_name_hashes": [
                int(item["hash"]) for item in enemy_events
                if isinstance(item.get("hash"), int)
            ],
        })
    if not result:
        raise BuildError("capture contains no complete environment records")
    displays = [(row["name"], row["preset_id"]) for row in result]
    if len(displays) != len(set(displays)):
        raise BuildError("capture contains duplicate editor display names")
    return result


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for source in rows:
            row = dict(source)
            for field in ("preset_id", "preset_copy_id", "environment_key"):
                row[field] = f"0x{source[field]:04X}"
            for field in ("parameter_code", "flags", "mission_variant", "source_seed"):
                row[field] = f"0x{source[field]:08X}"
            row["excluded_selection_keys"] = ";".join(
                f"0x{key:04X}" for key in source["excluded_selection_keys"]
            )
            row["enemy_name_hashes"] = ";".join(
                f"0x{value:08X}" for value in source["enemy_name_hashes"]
            )
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path, default=DEFAULT_CAPTURE)
    parser.add_argument("--csv-out", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT)
    args = parser.parse_args()
    try:
        rows = build_rows(args.capture)
        write_csv(args.csv_out, rows)
        args.audit_out.parent.mkdir(parents=True, exist_ok=True)
        args.audit_out.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except BuildError as exc:
        print(f"error: {exc}")
        return 2
    print(f"built {len(rows)} enemy/terrain environment presets")
    print(f"csv: {args.csv_out}")
    print(f"audit: {args.audit_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
