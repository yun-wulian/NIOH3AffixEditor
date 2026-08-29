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


if __name__ == "__main__":
    unittest.main()
