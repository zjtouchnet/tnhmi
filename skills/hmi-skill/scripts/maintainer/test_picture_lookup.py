"""Regression checks for real catalog lookup and typed presets (stdlib only)."""
import importlib.util
import json
from pathlib import Path
import unittest
import subprocess
import sys
import tempfile

FILE = Path(__file__).resolve().parents[1] / "picture_lookup.py"
SPEC = importlib.util.spec_from_file_location("picture_lookup", FILE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PictureLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lookup = MODULE.Lookup()

    def test_add_does_not_match_address(self):
        result = self.lookup.search("新增图标", "icon", limit=1)
        item = result["items"][0]
        self.assertIn(result["status"], ("matched", "needs-review"))
        self.assertEqual(item["kind"], "icon")
        self.assertNotIn("address", item["picture"])
        self.assertIn(item["picture"], [state["imageSource"] for state in item["stateGroup"]["states"]])

    def test_specific_pump_uses_reviewed_subject_not_filename(self):
        result = self.lookup.search("centrifugal pump", "picture", limit=1)
        item = result["items"][0]
        self.assertIn("离心泵", item.get("aiSubject") or item["aiFields"]["ai_subject"])
        self.assertEqual(result["searchSource"], "bs_file.ai-fields-v1")
        self.assertNotEqual(item["picture"], "000_centrifugal_pump_0.svg")
        self.assertTrue(item["presetComplete"])
        self.assertTrue(item["stateGroup"]["states"])

    def test_standard_controls_precede_artwork(self):
        self.assertEqual(self.lookup.search("管道")["widgetTypes"], ["pipe"])
        switch_types = self.lookup.search("开关")["widgetTypes"]
        self.assertEqual(switch_types, ["switch-gauge", "switch", "toggle_switch", "multi_state_switch"])

    def test_material_cannot_enter_default_generation(self):
        self.assertEqual(self.lookup.search("home", "icon", "icon_library.material.home")["status"], "not-found")

    def test_original_filename_and_native_on_demand_preview(self):
        original = "add_flat.svg"
        item = self.lookup.show(original)
        self.assertEqual(item["picture"], original)
        self.assertEqual(item["preset"]["imageSource"], original)
        self.assertEqual(item["previewImages"], [])
        self.assertIsNone(item["contactSheet"])
        self.assertEqual(item["previewAccess"], "hmi_picture_query")
        self.assertEqual(item["previewArguments"][:2], ["preview", original])

    def test_live_multistate_keeps_family_names_defaults_and_all_states(self):
        names = [f"authored_horizontal_single_knob_four_detent_selector_state_{i}.svg" for i in range(4)]
        family, member = names[:2]
        first, second = self.lookup.show(family), self.lookup.show(member)
        self.assertEqual(first["picture"], family)
        self.assertEqual(second["picture"], family)
        self.assertEqual(first["preset"], second["preset"])
        self.assertEqual([x["value"] for x in first["preset"]["imageStates"]], ["0", "1", "2", "3"])
        self.assertEqual([x["imageSource"] for x in first["preset"]["imageStates"]], names)

    def test_container_widget_types_do_not_corrupt_registered_image_options(self):
        item = self.lookup.show("container_horizontal_leg_tank.svg")
        self.assertEqual(item["recommendedWidgetType"], "container")
        self.assertIsInstance(item["preset"]["phase"], (int, float))
        self.assertIsInstance(item["preset"]["showAccessories"], bool)
        self.assertIsInstance(item["preset"]["showTop"], bool)
        options = item["preset"]["imageStates"][0]["pic_options"]
        self.assertIsInstance(options["phase"], str)
        self.assertIsInstance(options["showAccessories"], str)

    def test_explicit_liquid_level_requests_use_continuous_container_presets(self):
        for query in ("液位容器", "tank liquid level container", "fluid level tank"):
            with self.subTest(query=query):
                result = self.lookup.search(query, limit=1)
                self.assertTrue(result["items"])
                item = result["items"][0]
                self.assertEqual(item["group"], "component.container")
                self.assertEqual(item["recommendedWidgetType"], "container")
                self.assertIsInstance(item["preset"]["phase"], (int, float))
                self.assertNotEqual(result["status"], "partial")

    def test_explicit_picture_group_is_not_overridden_by_liquid_intent(self):
        group = "industrial_configuration.container_storage.containers"
        result = self.lookup.search("tank liquid level container", group=group, limit=1)
        for item in result["items"]:
            self.assertEqual(item["group"], group)
            self.assertEqual(item["recommendedWidgetType"], "picture")

    def test_cli_output_is_complete_utf8_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "结果.json"
            command = [sys.executable, "-B", str(FILE), "search", "液位容器", "--limit", "1", "--output", str(output)]
            first = subprocess.run(command, capture_output=True, encoding="utf-8")
            self.assertEqual(first.returncode, 0, first.stderr)
            summary = json.loads(first.stdout)
            self.assertTrue(summary["success"])
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["items"][0]["recommendedWidgetType"], "container")
            original = output.read_bytes()
            again = subprocess.run(command, capture_output=True, encoding="utf-8")
            self.assertEqual(again.returncode, 1)
            self.assertEqual(output.read_bytes(), original)

    def test_cli_output_refuses_skill_mutation(self):
        output = MODULE.SKILL / "must-not-be-created.json"
        self.assertFalse(output.exists())
        result = subprocess.run([sys.executable, "-B", str(FILE), "search", "设置图标", "--output", str(output)],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
