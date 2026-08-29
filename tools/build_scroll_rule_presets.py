"""Compile verified scroll rule/mission presets into editor resources.

The six writable header fields form the preset identity.  PresetId alone is
not unique in the game data and must never be used as a dictionary key here.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "data" / "scroll_rule_presets.json"
DEFAULT_CSV = ROOT / "Resources" / "scroll_rule_presets.csv"
DEFAULT_AUDIT = ROOT / "tools" / "generated" / "scroll_rule_presets.json"

HEADER_FIELDS = (
    "preset_id",
    "preset_copy_id",
    "parameter_code",
    "flags",
    "mission_variant",
    "terrain_code",
)
CSV_FIELDS = ("name", *HEADER_FIELDS, "rule1", "rule2", "rule3")


class CompileError(ValueError):
    pass


@dataclass(frozen=True, order=True)
class PresetKey:
    preset_id: int
    preset_copy_id: int
    parameter_code: int
    flags: int
    mission_variant: int
    terrain_code: int

    @property
    def text(self) -> str:
        return "-".join(
            (
                f"{self.preset_id:04X}",
                f"{self.preset_copy_id:04X}",
                f"{self.parameter_code:08X}",
                f"{self.flags:08X}",
                f"{self.mission_variant:08X}",
                f"{self.terrain_code:08X}",
            )
        )

    def as_dict(self) -> dict[str, int]:
        return dict(zip(HEADER_FIELDS, self, strict=True))

    def __iter__(self):
        yield self.preset_id
        yield self.preset_copy_id
        yield self.parameter_code
        yield self.flags
        yield self.mission_variant
        yield self.terrain_code


@dataclass(frozen=True)
class Rule:
    display: str
    rule_id: int | None
    selection_key: int | None


@dataclass(frozen=True)
class Preset:
    name: str
    key: PresetKey
    rules: tuple[Rule, Rule, Rule]
    verification: dict[str, Any]


def parse_integer(value: Any, field: str, maximum: int) -> int:
    if isinstance(value, bool):
        raise CompileError(f"{field}: boolean is not an integer")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str):
        text = value.strip()
        try:
            result = int(text, 16 if text.lower().startswith("0x") else 10)
        except ValueError as exc:
            raise CompileError(f"{field}: invalid integer {value!r}") from exc
    else:
        raise CompileError(f"{field}: expected integer or string, got {type(value).__name__}")
    if result < 0 or result > maximum:
        raise CompileError(f"{field}: {result} is outside 0..{maximum}")
    return result


def parse_key(raw: Any, context: str) -> PresetKey:
    if not isinstance(raw, dict):
        raise CompileError(f"{context}.header: expected object")
    missing = [field for field in HEADER_FIELDS if field not in raw]
    if missing:
        raise CompileError(f"{context}.header: missing {', '.join(missing)}")
    values = [
        parse_integer(raw[field], f"{context}.header.{field}", 0xFFFF if field.endswith("id") else 0xFFFFFFFF)
        for field in HEADER_FIELDS
    ]
    return PresetKey(*values)


def parse_manifest(path: Path) -> list[Preset]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CompileError(f"cannot read manifest {path}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CompileError("manifest schema_version must be 1")
    records = payload.get("presets")
    if not isinstance(records, list):
        raise CompileError("manifest presets must be an array")

    result: list[Preset] = []
    keys: dict[PresetKey, str] = {}
    displays: set[str] = set()
    for index, raw in enumerate(records):
        context = f"presets[{index}]"
        if not isinstance(raw, dict):
            raise CompileError(f"{context}: expected object")
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise CompileError(f"{context}.name: expected non-empty string")
        name = name.strip()
        key = parse_key(raw.get("header"), context)
        if key in keys:
            raise CompileError(f"{context}: duplicate six-field key {key.text} (already used by {keys[key]!r})")
        keys[key] = name
        display_key = f"{name} (0x{key.preset_id:04X})".casefold()
        if display_key in displays:
            raise CompileError(f"{context}: duplicate editor display name {name!r}")
        displays.add(display_key)

        raw_rules = raw.get("rules")
        if not isinstance(raw_rules, list) or len(raw_rules) != 3:
            raise CompileError(f"{context}.rules: expected exactly three entries")
        rules: list[Rule] = []
        for rule_index, raw_rule in enumerate(raw_rules):
            rule_context = f"{context}.rules[{rule_index}]"
            if not isinstance(raw_rule, dict):
                raise CompileError(f"{rule_context}: expected object")
            display = raw_rule.get("display")
            if not isinstance(display, str) or not display.strip():
                raise CompileError(f"{rule_context}.display: expected non-empty string")
            raw_id = raw_rule.get("rule_id")
            rule_id = None if raw_id is None else parse_integer(raw_id, f"{rule_context}.rule_id", 0xFFFF)
            raw_key = raw_rule.get("selection_key")
            selection_key = (
                None
                if raw_key is None
                else parse_integer(raw_key, f"{rule_context}.selection_key", 0xFFFF)
            )
            rules.append(Rule(display.strip(), rule_id, selection_key))

        verification = raw.get("verification", {})
        if not isinstance(verification, dict):
            raise CompileError(f"{context}.verification: expected object")
        result.append(Preset(name, key, tuple(rules), verification))  # type: ignore[arg-type]
    return result


def load_capture_observations(paths: Iterable[Path]) -> dict[PresetKey, tuple[int, int, int]]:
    observations: dict[PresetKey, tuple[int, int, int]] = {}
    for path in paths:
        try:
            events = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CompileError(f"cannot read capture {path}: {exc}") from exc
        if not isinstance(events, list):
            raise CompileError(f"capture {path}: root must be an array")

        selected: dict[int, PresetKey] = {}
        rules: dict[int, dict[int, int]] = {}
        for event_index, event in enumerate(events):
            if not isinstance(event, dict):
                continue
            kind = event.get("kind")
            if kind == "scroll_selected":
                sequence = parse_integer(event.get("sequence"), f"{path}[{event_index}].sequence", 0x7FFFFFFF)
                selected[sequence] = parse_key(event, f"{path}[{event_index}]")
            elif kind == "runtime_rule":
                sequence = parse_integer(event.get("sequence"), f"{path}[{event_index}].sequence", 0x7FFFFFFF)
                slot = parse_integer(event.get("slot_index"), f"{path}[{event_index}].slot_index", 0xFFFF)
                rule_id = parse_integer(event.get("rule_id"), f"{path}[{event_index}].rule_id", 0xFFFF)
                rules.setdefault(sequence, {})[slot] = rule_id

        for sequence, key in selected.items():
            by_slot = rules.get(sequence, {})
            if not all(slot in by_slot for slot in (10, 11, 12)):
                continue
            ids = (by_slot[10], by_slot[11], by_slot[12])
            previous = observations.get(key)
            if previous is not None and previous != ids:
                raise CompileError(
                    f"capture conflict for {key.text}: {previous} versus {ids} in {path} sequence {sequence}"
                )
            observations[key] = ids
    return observations


def validate_runtime_ids(
    presets: Iterable[Preset], observations: dict[PresetKey, tuple[int, int, int]]
) -> tuple[list[dict[str, Any]], int]:
    audit: list[dict[str, Any]] = []
    matched = 0
    for preset in presets:
        observed = observations.get(preset.key)
        if observed is not None:
            matched += 1
        resolved_ids: list[int | None] = []
        for index, rule in enumerate(preset.rules):
            actual = None if observed is None else observed[index]
            if rule.rule_id is not None and actual is not None and rule.rule_id != actual:
                raise CompileError(
                    f"{preset.name} ({preset.key.text}) rule {index + 1}: "
                    f"manifest ID 0x{rule.rule_id:04X} != capture ID 0x{actual:04X}"
                )
            resolved_ids.append(rule.rule_id if rule.rule_id is not None else actual)
        audit.append(
            {
                "key": preset.key.text,
                "name": preset.name,
                "header": preset.key.as_dict(),
                "rules": [
                    {
                        "slot": index + 1,
                        "selection_key": rule.selection_key,
                        "rule_id": resolved_ids[index],
                        "display": rule.display,
                    }
                    for index, rule in enumerate(preset.rules)
                ],
                "capture_verified": observed is not None,
                "verification": preset.verification,
            }
        )
    return audit, matched


def write_csv(path: Path, presets: Iterable[Preset]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        for preset in presets:
            row: dict[str, str] = {
                "name": preset.name,
                "preset_id": f"0x{preset.key.preset_id:04X}",
                "preset_copy_id": f"0x{preset.key.preset_copy_id:04X}",
                "parameter_code": f"0x{preset.key.parameter_code:08X}",
                "flags": f"0x{preset.key.flags:08X}",
                "mission_variant": f"0x{preset.key.mission_variant:08X}",
                "terrain_code": f"0x{preset.key.terrain_code:08X}",
            }
            for index, rule in enumerate(preset.rules, 1):
                row[f"rule{index}"] = rule.display
            writer.writerow(row)


def write_audit(path: Path, source: Path, audit: list[dict[str, Any]], capture_count: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        source_name = source.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        source_name = source.as_posix()
    payload = {
        "schema_version": 1,
        "source_manifest": source_name,
        "preset_count": len(audit),
        "capture_verified_count": capture_count,
        "presets": audit,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(manifest: Path, csv_out: Path, audit_out: Path, captures: Iterable[Path]) -> tuple[int, int]:
    presets = parse_manifest(manifest)
    observations = load_capture_observations(captures)
    audit, matched = validate_runtime_ids(presets, observations)
    write_csv(csv_out, presets)
    write_audit(audit_out, manifest, audit, matched)
    return len(presets), matched


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compile full six-field scroll rule/mission presets for Nioh3AffixEditor"
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--csv-out", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT)
    parser.add_argument(
        "--capture",
        type=Path,
        action="append",
        default=[],
        help="Optional verify_scroll_rule_editor.py JSON log; may be repeated",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        count, matched = build(args.manifest, args.csv_out, args.audit_out, args.capture)
    except CompileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"compiled {count} presets ({matched} matched by capture)")
    print(f"csv: {args.csv_out}")
    print(f"audit: {args.audit_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
