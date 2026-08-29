import csv
import importlib.util
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_scroll_rule_variants", ROOT / "tools" / "build_scroll_rule_variants.py"
)
assert SPEC and SPEC.loader
builder = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = builder
SPEC.loader.exec_module(builder)


class ScrollRuleVariantTests(unittest.TestCase):
    def test_committed_catalog_has_expected_families_and_known_targets(self):
        path = ROOT / "Resources" / "scroll_rule_variants.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(300, len(rows))
        counts = {
            family: sum(row["family"] == family for row in rows)
            for family in (
                "automatic_activation", "preferred_drop", "ichinan", "companion", "generic"
            )
        }
        self.assertEqual(
            {
                "automatic_activation": 103,
                "preferred_drop": 60,
                "ichinan": 69,
                "companion": 13,
                "generic": 55,
            },
            counts,
        )
        by_display = {row["display"]: row for row in rows}
        self.assertEqual(
            "0x671E", by_display["自动发动（禁风符）60秒 | 点数 +4"]["selection_key"]
        )
        self.assertEqual(
            "0x0F30", by_display["优先掉落率上升（月读的恩宠）+15% | 点数 +1"]["selection_key"]
        )
        self.assertEqual(
            "0xF03E", by_display["一难横行（手甲钩）+50% | 点数 -2"]["selection_key"]
        )
        self.assertEqual(
            "0x2589", by_display["同行者（本多忠胜） | 点数 +3"]["selection_key"]
        )
        self.assertEqual(
            "0xCA69", by_display["追击和近身刺击伤害增加+100% | 点数 +5"]["selection_key"]
        )

    def test_archive_rebuild_matches_committed_catalog_when_available(self):
        if not builder.DEFAULT_ARCHIVE_DIR.exists():
            self.skipTest("unpacked game archive is not installed")
        rows = builder.build_rows(builder.DEFAULT_ARCHIVE_DIR)
        self.assertEqual(300, len(rows))
        candidates = builder.build_candidate_rows(builder.DEFAULT_ARCHIVE_DIR)
        self.assertEqual(301, len(candidates))

    def test_committed_candidate_table_has_runtime_order(self):
        path = ROOT / "Resources" / "scroll_rule_candidates.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(301, len(rows))
        by_key = {row["selection_key"]: row for row in rows}
        self.assertEqual("0x0525", by_key["0x634C"]["rule_id"])
        self.assertEqual("3", by_key["0x634C"]["rank_delta"])


if __name__ == "__main__":
    unittest.main()
