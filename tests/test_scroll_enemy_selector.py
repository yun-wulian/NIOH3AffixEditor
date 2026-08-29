import csv
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

from scroll_enemy_selector import (  # noqa: E402
    load_archive_tables,
    parse_candidates,
    parse_character_classes,
    select_enemy_decisions,
)


class ScrollEnemySelectorTests(unittest.TestCase):
    def test_embedded_selector_table_has_expected_shape(self):
        with (ROOT / "Resources" / "scroll_enemy_tables.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(487, sum(row["type"] == "candidate" for row in rows))
        self.assertEqual(7, sum(row["type"] == "low" for row in rows))
        self.assertEqual(20, sum(row["type"] == "high" for row in rows))

    def test_known_group_one_seeds_have_distinct_enemy_signatures(self):
        archive = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
        if not archive.exists():
            self.skipTest("game archive is not installed")
        a80, a98, a88, characters = load_archive_tables(archive)
        candidates = parse_candidates(a80)
        classes = parse_character_classes(characters)
        desired = select_enemy_decisions(
            0x0971DC44, 3, candidates, classes, a98, a88
        ).signature_ids
        wrong = select_enemy_decisions(
            0x0131A05C, 3, candidates, classes, a98, a88
        ).signature_ids
        self.assertTrue({0x0BD9D5, 0x0ECDB4, 0x08BC34}.issubset(desired))
        self.assertTrue({0x0A0477, 0x02D571, 0x05E52D}.issubset(wrong))
        self.assertFalse({0x0BD9D5, 0x0ECDB4, 0x08BC34}.issubset(wrong))

    def test_known_group_two_seeds_match_displayed_enemy_hashes(self):
        archive = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
        if not archive.exists():
            self.skipTest("game archive is not installed")
        a80, a98, a88, characters = load_archive_tables(archive)
        candidates = parse_candidates(a80)
        classes = parse_character_classes(characters)
        cases = {
            0x02C4F15C: {0x0D651D, 0x08BC99, 0x0ED0D6},
            0x05679BAA: {0x02E05C, 0x0BCC5B, 0x060E01},
        }
        for seed, expected in cases.items():
            with self.subTest(seed=f"0x{seed:08X}"):
                selection = select_enemy_decisions(
                    seed, 3, candidates, classes, a98, a88
                )
                self.assertTrue(expected.issubset(selection.signature_ids))

    def test_known_group_zero_seeds_match_displayed_enemy_ids(self):
        archive = Path(r"D:\SteamLibrary\steamapps\common\Nioh3\archive")
        if not archive.exists():
            self.skipTest("game archive is not installed")
        a80, a98, a88, characters = load_archive_tables(archive)
        candidates = parse_candidates(a80)
        classes = parse_character_classes(characters)
        cases = {
            0x0EE90301: {0x0DA5FE, 0x0147F1, 0x093F79},
            0x0B74351D: {0x0C327F, 0x0B0DAA, 0x0BE2C7},
            0x02C25633: {0x02E4BB, 0x0202A7, 0x04B03B},
            0x074CA98B: {0x0C327F, 0x00A5D2},
        }
        for seed, expected in cases.items():
            with self.subTest(seed=f"0x{seed:08X}"):
                selection = select_enemy_decisions(
                    seed, 3, candidates, classes, a98, a88
                )
                self.assertTrue(expected.issubset(selection.signature_ids))


if __name__ == "__main__":
    unittest.main()
