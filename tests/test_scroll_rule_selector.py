import importlib.util
import struct
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "scroll_rule_selector", ROOT / "tools" / "scroll_rule_selector.py"
)
assert SPEC and SPEC.loader
selector = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = selector
SPEC.loader.exec_module(selector)


class ScrollRuleSelectorTests(unittest.TestCase):
    def test_entry_1116_layout_uses_header_and_runtime_offsets(self):
        row = bytearray(0x38)
        struct.pack_into("<H", row, 0x00, 0x1321)
        struct.pack_into("<f", row, 0x14, -3.0)
        struct.pack_into("<H", row, 0x20, 0x6788)
        struct.pack_into("<5H", row, 0x22, 100, 100, 300, 700, 0)
        struct.pack_into("<2H", row, 0x2C, 0x223A, 0x9A63)
        row[0x36] = 1
        data = struct.pack("<II", 0x20042200, 1) + row

        candidate = selector.parse_entry_1116(data)[0]
        self.assertEqual(0x1321, candidate.rule_id)
        self.assertEqual(0x6788, candidate.selection_key)
        self.assertEqual((100, 100, 300, 700, 0), candidate.weights)
        self.assertEqual((0x223A, 0x9A63), candidate.conflict_keys)
        self.assertTrue(candidate.enabled)

    def test_captured_seed_matches_game_when_archive_is_available(self):
        if not selector.DEFAULT_ARCHIVE_DIR.exists():
            self.skipTest("unpacked game archive is not installed")
        candidates = selector.load_candidates(selector.DEFAULT_ARCHIVE_DIR)
        keys = selector.select_rule_keys(
            candidates,
            seed=0x0971DC44,
            category=3,
            excluded_selection_keys=(0x441D, 0xFFFF),
        )
        self.assertEqual((0xA47F, 0x7878, 0x4839), keys)
        by_key = {candidate.selection_key: candidate.rule_id for candidate in candidates}
        self.assertEqual((0x03A2, 0x00AE, 0x13FF), tuple(by_key[key] for key in keys))

    def test_rank_budget_zero_stops_after_preferred_drop(self):
        if not selector.DEFAULT_ARCHIVE_DIR.exists():
            self.skipTest("unpacked game archive is not installed")
        candidates = selector.load_candidates(selector.DEFAULT_ARCHIVE_DIR)
        keys = selector.select_rule_keys(
            candidates,
            seed=0x0785446C,
            category=3,
            excluded_selection_keys=(0x4760, 0xFFFF),
        )
        self.assertEqual((0x2141, 0x0000, 0x0000), keys)

    def test_rank_budget_zero_stops_after_automatic_and_ichinan(self):
        if not selector.DEFAULT_ARCHIVE_DIR.exists():
            self.skipTest("unpacked game archive is not installed")
        candidates = selector.load_candidates(selector.DEFAULT_ARCHIVE_DIR)
        keys = selector.select_rule_keys(
            candidates,
            seed=0x02C4F15C,
            category=3,
            excluded_selection_keys=(0xFFFF,),
        )
        self.assertEqual((0x634C, 0xF03E, 0x0000), keys)


if __name__ == "__main__":
    unittest.main()
