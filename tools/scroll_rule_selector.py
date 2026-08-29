"""Pure core of Nioh 3's deterministic scroll-rule selector.

The game stores the candidate records in archive_03 Entry 1116.  The decoded
entry starts with an eight-byte table header followed by 0x38-byte records.
This module intentionally accepts the context-generated exclusion keys as an
input: producing that list is a separate stage of the terrain decoder.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence


TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_ARCHIVE_DIR = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
ENTRY_SIZE = 0x38
TABLE_HEADER_SIZE = 8
SEED_MASK = 0x0FFFFFFF
LCG_MULTIPLIER = 0x10DCD


class SelectorError(ValueError):
    pass


@dataclass(frozen=True)
class RuleCandidate:
    rule_id: int
    rank_delta: float
    selection_key: int
    weights: tuple[int, int, int, int, int]
    conflict_keys: tuple[int, int]
    enabled: bool


def _float32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


class GameRandom:
    """The 32-bit LCG used by the selector, including single-precision output."""

    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF

    def next_float(self) -> float:
        self.state = (self.state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
        return _float32((self.state >> 16) * _float32(1.0 / 65536.0))


def parse_entry_1116(data: bytes) -> list[RuleCandidate]:
    if len(data) < TABLE_HEADER_SIZE:
        raise SelectorError("Entry 1116 is shorter than its eight-byte header")
    declared_count = struct.unpack_from("<I", data, 4)[0]
    available_count, remainder = divmod(len(data) - TABLE_HEADER_SIZE, ENTRY_SIZE)
    if remainder:
        raise SelectorError(f"Entry 1116 has {remainder} trailing byte(s)")
    if declared_count != available_count:
        raise SelectorError(
            f"Entry 1116 declares {declared_count} records but contains {available_count}"
        )

    result: list[RuleCandidate] = []
    for index in range(available_count):
        offset = TABLE_HEADER_SIZE + index * ENTRY_SIZE
        row = data[offset : offset + ENTRY_SIZE]
        result.append(
            RuleCandidate(
                rule_id=struct.unpack_from("<H", row, 0x00)[0],
                rank_delta=struct.unpack_from("<f", row, 0x14)[0],
                selection_key=struct.unpack_from("<H", row, 0x20)[0],
                weights=struct.unpack_from("<5H", row, 0x22),
                conflict_keys=struct.unpack_from("<2H", row, 0x2C),
                enabled=(row[0x36] & 1) != 0,
            )
        )
    return result


ConflictCheck = Callable[[Sequence[int], RuleCandidate], bool]


def select_rule_keys(
    candidates: Sequence[RuleCandidate],
    seed: int,
    category: int,
    excluded_selection_keys: Iterable[int] = (),
    conflicts: ConflictCheck | None = None,
) -> tuple[int, int, int]:
    """Select three keys using the verified core of Nioh3.exe+0x1028880.

    ``conflicts`` returns true when a candidate conflicts with keys already
    selected.  It is injectable because the game's conflict-key lookup table
    is owned by the surrounding archive manager, not Entry 1116 itself.
    """

    if category < 1 or category > 5:
        raise SelectorError(f"category must be in 1..5, got {category}")
    excluded = {key & 0xFFFF for key in excluded_selection_keys}
    random = GameRandom(seed & SEED_MASK)
    initial_rank = min(int(_float32(random.next_float() * 5.0)), 4) + 1
    current_rank = float(initial_rank)
    selected: list[int] = []

    for slot in range(3):
        eligible: list[tuple[RuleCandidate, int]] = []
        total_weight = 0
        largest_absolute_delta = 0.0

        for candidate in candidates:
            key = candidate.selection_key
            if not candidate.enabled or key in excluded or key in selected:
                continue
            if conflicts is not None and conflicts(selected, candidate):
                continue

            delta = candidate.rank_delta
            if slot == 1:
                rank_change = _float32(current_rank - float(initial_rank))
                if rank_change < 0.0 and delta >= 0.0:
                    continue
                if rank_change > 0.0 and delta <= 0.0:
                    continue
            elif slot == 2:
                if current_rank < 0.0 and delta > 0.0:
                    continue
                if current_rank > 0.0 and delta < 0.0:
                    continue
                absolute_delta = abs(delta)
                if absolute_delta > abs(current_rank):
                    continue
                if largest_absolute_delta > absolute_delta:
                    continue
                if absolute_delta > largest_absolute_delta:
                    largest_absolute_delta = absolute_delta

            weight = candidate.weights[category - 1]
            eligible.append((candidate, weight))
            total_weight += weight

        # The game stops and leaves the remaining output words zero when no
        # eligible weight remains.  It also stops as soon as the selected
        # rank deltas bring the initial rank budget exactly back to zero.
        if total_weight == 0:
            break
        if total_weight < 0 or total_weight > 0xFFFF:
            raise SelectorError(f"slot {slot + 1} has invalid total weight {total_weight}")

        draw = _float32(random.next_float() * _float32(float(total_weight)))
        remaining = min(int(draw), total_weight - 1)
        chosen: RuleCandidate | None = None
        for candidate, weight in eligible:
            if remaining < weight:
                chosen = candidate
                break
            remaining -= weight
        if chosen is None:
            raise SelectorError(f"slot {slot + 1} weighted selection did not resolve")

        selected.append(chosen.selection_key)
        current_rank = _float32(current_rank - chosen.rank_delta)
        if current_rank == 0.0:
            break

    selected.extend([0] * (3 - len(selected)))
    return selected[0], selected[1], selected[2]


def parse_int(text: str) -> int:
    return int(text, 0)


def load_candidates(archive_dir: Path) -> list[RuleCandidate]:
    sys.path.insert(0, str(TOOLS_DIR))
    from dump_affix_names import load_archive_entry

    data, _ = load_archive_entry(archive_dir, "archive_03.bin", 1116)
    return parse_entry_1116(data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Decode the core scroll-rule seed selection")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--seed", type=parse_int, required=True)
    parser.add_argument("--category", type=int, required=True)
    parser.add_argument("--exclude", type=parse_int, action="append", default=[])
    args = parser.parse_args()
    try:
        candidates = load_candidates(args.archive_dir)
        keys = select_rule_keys(candidates, args.seed, args.category, args.exclude)
    except (OSError, SelectorError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    by_key = {candidate.selection_key: candidate.rule_id for candidate in candidates}
    print(
        json.dumps(
            {
                "seed": f"0x{args.seed:08X}",
                "category": args.category,
                "selection_keys": [f"0x{key:04X}" for key in keys],
                "rule_ids": [f"0x{by_key[key]:04X}" for key in keys],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
