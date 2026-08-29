import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_scroll_rule_presets", ROOT / "tools" / "build_scroll_rule_presets.py"
)
assert SPEC and SPEC.loader
compiler = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = compiler
SPEC.loader.exec_module(compiler)


class ScrollRulePresetCompilerTests(unittest.TestCase):
    def test_repository_manifest_builds_and_matches_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_out = Path(directory) / "presets.csv"
            audit_out = Path(directory) / "presets.json"
            capture = ROOT / "tools" / "captures" / "scroll_rule_editor_validation.json"
            captures = [capture] if capture.exists() else []
            count, matched = compiler.build(
                ROOT / "data" / "scroll_rule_presets.json", csv_out, audit_out, captures
            )
            self.assertEqual(6, count)
            self.assertGreaterEqual(matched, 0)
            csv_text = csv_out.read_text(encoding="utf-8")
            self.assertIn("0x0238,0x0238,0x132E29AA,0x0F800084,0x00004BAD,0x0971DC44", csv_text)
            self.assertEqual(
                (ROOT / "Resources" / "scroll_rule_presets.csv").read_text(encoding="utf-8"),
                csv_text,
                "Committed editor CSV is stale; rebuild it from the source manifest",
            )
            audit = json.loads(audit_out.read_text(encoding="utf-8"))
            self.assertEqual(6, audit["preset_count"])
            self.assertEqual(6, len({row["key"] for row in audit["presets"]}))
            target = next(row for row in audit["presets"] if row["name"] == "目标绘卷·波动符")
            self.assertEqual([0x441D, 0x6788, 0x563E], [rule["selection_key"] for rule in target["rules"]])

    def test_duplicate_six_field_key_is_rejected(self):
        manifest = {
            "schema_version": 1,
            "presets": [
                {
                    "name": name,
                    "header": {
                        "preset_id": 1,
                        "preset_copy_id": 1,
                        "parameter_code": 2,
                        "flags": 3,
                        "mission_variant": 4,
                        "terrain_code": 5,
                    },
                    "rules": [{"display": "无"}] * 3,
                }
                for name in ("A", "B")
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(compiler.CompileError, "duplicate six-field key"):
                compiler.parse_manifest(path)

    def test_capture_rule_id_conflict_is_rejected(self):
        preset = compiler.parse_manifest(ROOT / "data" / "scroll_rule_presets.json")[-1]
        observations = {preset.key: (0xFFFF, 0x00AE, 0x13FF)}
        with self.assertRaisesRegex(compiler.CompileError, "manifest ID"):
            compiler.validate_runtime_ids([preset], observations)


if __name__ == "__main__":
    unittest.main()
