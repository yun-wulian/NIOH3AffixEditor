"""Summarize a scroll enemy branch trace without expanding raw events."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


# 0x102B643 belongs to the common post-selection shuffle. It must not be
# used to infer group 2 because every branch can reach it.
BRANCH_CALLS = {
    "0x102ac30": 0,
    "0x102ad15": 0,
    "0x1029b25": 2,
    "0x1029bae": 2,
    "0x102a349": 1,
    "0x102a3d0": 1,
}


def classify(event: dict) -> int | None:
    branch_groups = set(event.get("branch_groups") or [])
    if len(branch_groups) == 1:
        return next(iter(branch_groups))
    dispatch_group = event.get("group")
    if dispatch_group in (0, 1, 2):
        return dispatch_group
    votes = Counter(
        BRANCH_CALLS[call["return_rva"].lower()]
        for call in event.get("random", [])
        if call.get("return_rva", "").lower() in BRANCH_CALLS
    )
    return votes.most_common(1)[0][0] if votes else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=Path("tools/captures/scroll_enemy_branch_trace.json"))
    parser.add_argument("--out", type=Path, default=Path("tools/generated/scroll_enemy_branch_trace_summary.json"))
    args = parser.parse_args()

    events = json.loads(args.trace.read_text(encoding="utf-8"))
    config_cefc = next(
        (event for event in reversed(events) if event.get("kind") == "config_cefc"),
        None,
    )
    grouped: dict[tuple[int | None, str], list[dict]] = defaultdict(list)
    for event in events:
        if event.get("kind") == "generator":
            grouped[(classify(event), event["seed_hex"].upper())].append(event)

    records = []
    for (group, seed), matches in sorted(grouped.items(), key=lambda item: (item[0][0] is None, item[0])):
        event = matches[0]
        calls = Counter(call.get("return_rva", "").lower() for call in event.get("random", []))
        records.append({
            "seed": seed,
            "inferred_group": group,
            "captures": len(matches),
            "random_call_count": len(event.get("random", [])),
            "random_call_sites": dict(sorted(calls.items())),
            "a98": event.get("a98"),
            "a98_hex": event.get("a98_hex"),
            "dispatch_rdi": event.get("dispatch_rdi"),
            "dispatch_error": event.get("dispatch_error"),
            "a98_hex_error": event.get("a98_hex_error"),
            "a98_error": event.get("a98_error"),
            "dispatch_group": event.get("group"),
            "branch_groups": event.get("branch_groups"),
            "config_cefc": config_cefc,
        })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} grouped seed records to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
