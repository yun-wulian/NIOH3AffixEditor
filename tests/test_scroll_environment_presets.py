import csv
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ScrollEnvironmentPresetTests(unittest.TestCase):
    def test_committed_catalog_contains_captured_environments_and_exclusions(self):
        with (ROOT / "Resources" / "scroll_environment_presets.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(13, len(rows))
        by_enemies = {row["enemies"]: row for row in rows}
        yanagi = by_enemies["柳生宗矩／小海坊主／古笼火"]
        self.assertEqual("0x441D", yanagi["excluded_selection_keys"])
        self.assertEqual("0x0971DC44", yanagi["source_seed"])
        self.assertEqual(
            "0x0066E9DE;0x004852EA;0x00486512",
            yanagi["enemy_name_hashes"],
        )
        self.assertEqual("地狱", by_enemies["鬼火／亡骸武者／乌鸦天狗"]["terrain_kind"])
        self.assertTrue(all(row["enemy_name_hashes"] for row in rows))


if __name__ == "__main__":
    unittest.main()
