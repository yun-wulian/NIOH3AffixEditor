"""Offline reproduction of all three scroll enemy-selector branches.

The implementation follows Nioh3.exe+0x1029440 and its budget helper at
Nioh3.exe+0x1026FD0.  Its input tables are ordinary archive_03 entries:

* 740: enemy candidates (A80, 0x1c-byte records)
* 791: low environment presets (A98, 0x30-byte records)
* 544: high environment presets (A88, 0x34-byte records)
* 970: character records used by the candidate eligibility check

No game process access is required.

Group 0 uses the configured 20 percent alternate Boss-pool threshold captured
from runtime setting 0xCEFC.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_ARCHIVE_DIR = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
LCG_MULTIPLIER = 0x10DCD
SEED_MASK = 0x0FFFFFFF
GROUP_ZERO_ALTERNATE_POOL_THRESHOLD = 2000


def f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


class GameRandom:
    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF

    def next_float(self) -> float:
        self.state = (self.state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
        return f32((self.state >> 16) * f32(1.0 / 65536.0))

    def next_u16(self) -> int:
        return self.advance_u16()

    def advance_u16(self) -> int:
        self.state = (self.state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
        return self.state >> 16


class Mt19937:
    """The std::mt19937 engine constructed by MSVC's scroll builder."""

    def __init__(self, seed: int):
        self.values = [0] * 624
        self.values[0] = seed & 0xFFFFFFFF
        for index in range(1, 624):
            previous = self.values[index - 1]
            self.values[index] = (
                0x6C078965 * (previous ^ (previous >> 30)) + index
            ) & 0xFFFFFFFF
        self.index = 624

    def next_u32(self) -> int:
        if self.index >= 624:
            for index in range(624):
                value = (self.values[index] & 0x80000000) | (
                    self.values[(index + 1) % 624] & 0x7FFFFFFF
                )
                self.values[index] = (
                    self.values[(index + 397) % 624]
                    ^ (value >> 1)
                    ^ (0x9908B0DF if value & 1 else 0)
                ) & 0xFFFFFFFF
            self.index = 0
        value = self.values[self.index]
        self.index += 1
        value ^= value >> 11
        value ^= (value << 7) & 0xFF3A58AD
        value ^= (value << 15) & 0xFFFFDF8C
        value ^= value >> 18
        return value & 0xFFFFFFFF

    def uniform(self, count: int) -> int:
        if count <= 0:
            raise ValueError("count must be positive")
        # This is the one-word path through MSVC's _Rng_from_urng.  Rejection
        # removes the small modulo bias and is normally taken zero times here.
        maximum = 0xFFFFFFFF
        limit = maximum - ((maximum - count + 1) % count)
        while True:
            value = self.next_u32()
            if value <= limit:
                return value % count


@dataclass(frozen=True)
class EnemyCandidate:
    index: int
    enemy_id: int
    auxiliary: int
    cost: float
    relation_group: int
    kind: int
    category_mask: int
    subtype_requirement: int
    environment_link: int
    restriction_bits: int


@dataclass(frozen=True)
class EnemySelection:
    groups: tuple[tuple[EnemyCandidate, ...], ...]
    anchors: tuple[EnemyCandidate, ...]

    @property
    def signature_ids(self) -> tuple[int, ...]:
        """All IDs that can contribute to the rendered enemy summary."""
        result: list[int] = []
        for candidate in (*self.anchors, *(item for group in self.groups for item in group)):
            if candidate.enemy_id not in result:
                result.append(candidate.enemy_id)
        return tuple(result)

def records(data: bytes, stride: int) -> list[bytes]:
    if len(data) < 8 or (len(data) - 8) % stride:
        raise ValueError(f"invalid 0x{stride:X}-byte table length {len(data)}")
    return [data[offset : offset + stride] for offset in range(8, len(data), stride)]


def load_archive_tables(archive_dir: Path):
    sys.path.insert(0, str(TOOLS_DIR))
    from dump_affix_names import load_archive_entry

    a80, _ = load_archive_entry(archive_dir, "archive_03.bin", 740)
    a98, _ = load_archive_entry(archive_dir, "archive_03.bin", 791)
    a88, _ = load_archive_entry(archive_dir, "archive_03.bin", 544)
    characters, _ = load_archive_entry(archive_dir, "archive_03.bin", 970)
    return a80, a98, a88, characters


def parse_candidates(data: bytes) -> list[EnemyCandidate]:
    result = []
    for index, row in enumerate(records(data, 0x1C)):
        result.append(
            EnemyCandidate(
                index=index,
                enemy_id=struct.unpack_from("<I", row, 4)[0],
                auxiliary=struct.unpack_from("<I", row, 8)[0],
                cost=struct.unpack_from("<f", row, 0x0C)[0],
                restriction_bits=struct.unpack_from("<H", row, 0x14)[0],
                category_mask=row[0x16],
                relation_group=row[0x18],
                subtype_requirement=row[0x19],
                kind=row[0x1A],
                environment_link=row[0x1B],
            )
        )
    return result


def parse_character_classes(data: bytes) -> dict[int, int]:
    # Entry 970 has an eight-byte table header and 0x398-byte records.  The
    # lookup key is +0x64 and the runtime field read at +0x80 has the same
    # offset in the archive record.
    stride = 0x398
    count = struct.unpack_from("<I", data, 4)[0]
    result: dict[int, int] = {}
    for index in range(count):
        base = 8 + index * stride
        if base + stride > len(data):
            break
        enemy_id = struct.unpack_from("<I", data, base + 0x64)[0]
        enemy_class = struct.unpack_from("<I", data, base + 0x80)[0]
        result[enemy_id] = enemy_class
    return result


def choose_record(rows: Sequence[bytes], key: int, offset: int) -> bytes:
    for row in rows:
        if row[offset] == key:
            return row
    raise ValueError(f"table key 0x{key:02X} not found")


def decode_environment_records(seed: int, a98: bytes, a88: bytes) -> tuple[bytes, bytes]:
    low_rows = records(a98, 0x30)
    high_rows = records(a88, 0x34)

    state = ((seed & 0x01E3C78F) << 3) | ((seed >> 4) & 0x00E1C387)
    low_random = GameRandom(state)
    roll = min(int(f32(low_random.next_float() * 10000.0)), 9999)
    group = 2
    if roll >= 2000:
        group = 1 if min(int(f32(low_random.next_float() * 2.0)), 1) == 0 else 0
    eligible_low = [row for row in low_rows if row[0x29] == group]
    low = eligible_low[min(int(f32(low_random.next_float() * len(eligible_low))), len(eligible_low) - 1)]

    state = ((seed >> 14) & 0x3FFF) | ((seed & 0x3FFF) << 14)
    high_random = GameRandom(state)
    eligible_high = [
        row for row in high_rows
        if group == 2 or (struct.unpack_from("<H", row, 0x2E)[0] & 2) == 0
    ]
    high = eligible_high[min(int(f32(high_random.next_float() * len(eligible_high))), len(eligible_high) - 1)]
    return low, high


def eligible_candidates(
    candidates: Sequence[EnemyCandidate],
    character_classes: dict[int, int],
    category: int,
    high: bytes,
) -> list[EnemyCandidate]:
    result = []
    category_bit = category - 1
    for candidate in candidates:
        if category_bit < 0 or category_bit > 4:
            continue
        if ((candidate.category_mask >> category_bit) & 1) == 0:
            continue

        enemy_class = character_classes.get(candidate.enemy_id)
        if enemy_class in (None, 0, 3) and candidate.kind not in (4, 5):
            continue

        rejected = False
        for bit in range(3):
            if ((candidate.restriction_bits >> bit) & 1) == 0:
                continue
            if bit == 0:
                rejected = struct.unpack_from("<H", high, 0x2C)[0] != 0
            else:
                rejected = ((struct.unpack_from("<H", high, 0x2E)[0] >> (bit - 1)) & 1) != 0
            if rejected:
                break
        if not rejected:
            result.append(candidate)
    return result


def random_affordable(
    random: GameRandom,
    candidates: Sequence[EnemyCandidate],
    budget: float,
) -> EnemyCandidate | None:
    draw = min(int(f32(random.next_float() * 65536.0)), 65535)
    eligible = [candidate for candidate in candidates if candidate.cost <= budget]
    return eligible[draw % len(eligible)] if eligible else None


def shuffle_related(items: list[EnemyCandidate], seed: int) -> None:
    random = Mt19937(seed)
    for index in range(1, len(items)):
        selected = random.uniform(index + 1)
        if selected != index:
            items[index], items[selected] = items[selected], items[index]


def fill_budget(
    global_random: GameRandom,
    selected: list[EnemyCandidate],
    candidates: Sequence[EnemyCandidate],
    budget: float,
    prefer_largest: bool,
    related_count: int,
    generic: Sequence[EnemyCandidate],
) -> None:
    local_state = min(int(f32(global_random.next_float() * 65536.0)), 65535)
    prefer_largest_count = 1 if prefer_largest else 0
    zero = f32(0.0)
    while budget > zero:
        eligible = [candidate for candidate in candidates if candidate.cost <= budget]
        if not eligible:
            break
        local_state = (local_state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
        if prefer_largest_count == 1:
            largest = max(candidate.cost for candidate in eligible)
            eligible = [candidate for candidate in eligible if candidate.cost == largest]
        chosen = eligible[(local_state >> 16) % len(eligible)]
        selected.append(chosen)
        budget = f32(budget - chosen.cost)
        if prefer_largest_count > 0:
            prefer_largest_count -= 1

    if related_count <= 0:
        return
    ordinary = [candidate for candidate in selected if candidate.kind not in (4, 5)]
    if not ordinary:
        return
    local_state = (local_state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
    anchor = ordinary[(local_state >> 16) % len(ordinary)]
    if anchor.relation_group == 0:
        return
    related = [
        candidate for candidate in generic
        if candidate.relation_group == anchor.relation_group and candidate not in selected
    ]
    if not related:
        return
    local_state = (local_state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
    shuffle_related(related, local_state >> 16)
    for index in range(related_count):
        selected.append(related[index % len(related)])


def fill_group_zero_budget(
    global_random: GameRandom,
    candidates: Sequence[EnemyCandidate],
    budget: float,
) -> list[EnemyCandidate]:
    local_state = min(int(f32(global_random.next_float() * 65536.0)), 65535)
    selected: list[EnemyCandidate] = []
    prefer_largest = True
    zero = f32(0.0)
    while budget > zero:
        eligible = [candidate for candidate in candidates if candidate.cost <= budget]
        if not eligible:
            break
        local_state = (local_state * LCG_MULTIPLIER + 1) & 0xFFFFFFFF
        if prefer_largest:
            largest = max(candidate.cost for candidate in eligible)
            eligible = [candidate for candidate in eligible if candidate.cost == largest]
            prefer_largest = False
        chosen = eligible[(local_state >> 16) % len(eligible)]
        selected.append(chosen)
        budget = f32(budget - chosen.cost)
    return selected


def select_enemy_decisions(
    seed: int,
    category: int,
    candidates: Sequence[EnemyCandidate],
    character_classes: dict[int, int],
    a98: bytes,
    a88: bytes,
) -> EnemySelection:
    low, high = decode_environment_records(seed, a98, a88)
    environment_group = low[0x29]
    if environment_group not in (0, 1, 2):
        raise NotImplementedError(
            f"environment group {environment_group} is not implemented yet"
        )
    eligible = eligible_candidates(candidates, character_classes, category, high)
    bosses = [candidate for candidate in eligible if candidate.kind == 5]
    generic = [candidate for candidate in eligible if candidate.kind not in (4, 5)]
    type_02 = [candidate for candidate in generic if candidate.kind in (0, 2)]
    type_13 = [candidate for candidate in generic if candidate.kind not in (0, 2)]

    budgets = [struct.unpack_from("<f", low, offset)[0] for offset in (4, 8, 0x0C, 0x10, 0x14)]
    stage_count = next((index for index, value in enumerate(budgets) if value <= 0.0), len(budgets))
    random = GameRandom(seed & SEED_MASK)
    # Nioh3.exe+0x9DA3F8 stores the seed; the first draw is made by the helper.
    groups: list[list[EnemyCandidate]] = []
    anchors: list[EnemyCandidate] = []

    if environment_group == 0:
        primary = [candidate for candidate in eligible if candidate.kind == 5]
        alternate = [candidate for candidate in eligible if candidate.kind == 4]
        for stage in range(stage_count - 1, -1, -1):
            if stage == stage_count - 1:
                pool = primary
            elif not primary:
                pool = alternate
            else:
                roll = min(int(f32(random.next_float() * 10000.0)), 9999)
                pool = alternate if roll < GROUP_ZERO_ALTERNATE_POOL_THRESHOLD else primary
            selected = fill_group_zero_budget(
                random, pool, f32(budgets[stage])
            )
            groups.append(selected)
            for chosen in selected:
                if chosen in pool:
                    pool.remove(chosen)
                if chosen.relation_group:
                    primary = [
                        candidate for candidate in primary
                        if candidate.relation_group != chosen.relation_group
                    ]
                    alternate = [
                        candidate for candidate in alternate
                        if candidate.relation_group != chosen.relation_group
                    ]
        return EnemySelection(
            tuple(tuple(group) for group in groups),
            (),
        )

    stages = (
        range(stage_count - 1, -1, -1)
        if environment_group == 1
        else range(stage_count)
    )
    for stage in stages:
        budget = f32(budgets[stage])
        selected: list[EnemyCandidate] = []
        working = list(generic)
        first = environment_group == 1 and stage == stage_count - 1

        if environment_group == 2 or not first:
            forced = random_affordable(random, type_13, budget)
            if forced is not None:
                selected.append(forced)
                budget = f32(budget - forced.cost)

            # The second draw is a replacement anchor. Every kind-0/2 slot in
            # the working pool is replaced by this exact candidate, preserving
            # the original slot count as its selection weight. The anchor is
            # neither emitted directly nor charged to the budget.
            anchor = random_affordable(random, type_02, budget)
            if anchor is not None:
                for index, candidate in enumerate(working):
                    if candidate.kind in (0, 2):
                        working[index] = anchor

        related_count = low[0x2A + stage]
        fill_budget(
            random,
            selected,
            bosses if first else working,
            budget,
            prefer_largest=first,
            related_count=related_count,
            generic=generic,
        )
        groups.append(selected)
    return EnemySelection(
        tuple(tuple(group) for group in groups),
        tuple(anchors),
    )


def select_enemy_groups(
    seed: int,
    category: int,
    candidates: Sequence[EnemyCandidate],
    character_classes: dict[int, int],
    a98: bytes,
    a88: bytes,
) -> list[list[EnemyCandidate]]:
    """Compatibility wrapper returning only the four battle groups."""
    selection = select_enemy_decisions(
        seed, category, candidates, character_classes, a98, a88
    )
    return [list(group) for group in selection.groups]


def unique_enemy_ids(groups: Sequence[Sequence[EnemyCandidate]]) -> list[int]:
    result: list[int] = []
    for group in groups:
        for candidate in group:
            if candidate.enemy_id not in result:
                result.append(candidate.enemy_id)
    return result


def parse_int(value: str) -> int:
    return int(value, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Decode scroll enemy groups offline")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--seed", type=parse_int, required=True)
    parser.add_argument("--category", type=int, default=3)
    args = parser.parse_args()
    a80, a98, a88, characters = load_archive_tables(args.archive_dir)
    selection = select_enemy_decisions(
        args.seed,
        args.category,
        parse_candidates(a80),
        parse_character_classes(characters),
        a98,
        a88,
    )
    print(json.dumps({
        "seed": f"0x{args.seed:08X}",
        "groups": [[f"0x{x.enemy_id:06X}" for x in group] for group in selection.groups],
        "anchors": [f"0x{x.enemy_id:06X}" for x in selection.anchors],
        "signature_ids": [f"0x{x:06X}" for x in selection.signature_ids],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
