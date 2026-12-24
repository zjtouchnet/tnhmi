"""Regression checks for real catalog lookup and typed presets (stdlib only)."""
import importlib.util
import json
from pathlib import Path
import unittest
import subprocess
import sys
import tempfile
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / "picture_lookup.py"
SPEC = importlib.util.spec_from_file_location("picture_lookup", FILE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PictureLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lookup = MODULE.Lookup()

    def test_compact_terms_batch_preserves_misses_and_state_warning(self):
        rows = [dict(status="matched", items=[dict(shortFileName="a.svg", title="A", isMultiState=True,
                                                 preset={"heavy": "hidden"})]),
                dict(status="not-found", items=[], broaderQuery="B")]
        with patch.object(self.lookup, "_canonical_native", return_value=rows) as native:
            result = MODULE.candidates(self.lookup, [" A", "A", "Missing"])
            native.assert_called_once()
            self.assertEqual([x["query"] for x in native.call_args.args[0]], ["A","Missing"])
            self.assertEqual(result["results"][0]["items"], [
                dict(shortFileName="a.svg", title="A", useFullPreset=True)])
            self.assertEqual(result["results"][1], dict(query="Missing",status="not-found",items=[],broaderQuery="B"))
            with self.assertRaises(ValueError):
                MODULE.candidates(self.lookup, [" "])

    def test_native_batch_filters_and_directory_requests_survive(self):
        requests = [{"usageCategories": True}, {"directoryQuery": "设备"},
                    {"browse": True, "directoryId": "12", "sampleLimit": 2},
                    {"query": "按钮", "usageCategory": "control", "stateCount": 2,
                     "directoryId": "12", "includeDescendants": True},
                    {"shortFileName": "part.svg", "stateGroupId": "hardware"}]
        self.assertEqual(MODULE.batch_requests(requests),
                         [dict(row, id=str(i)) for i, row in enumerate(requests)])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            MODULE.batch_requests([dict(query="泵", group="pump", groupKey="switch")])

    def test_oversize_batch_splits_at_group_boundaries_and_preserves_order(self):
        def native(command, **kwargs):
            entries = json.loads(kwargs["input"])["requests"]
            if len(entries) > 1:
                return subprocess.CompletedProcess(command, 1, json.dumps(
                    {"success": False, "error": "Complete preset output exceeds 256 KiB; reduce the batch"}))
            return subprocess.CompletedProcess(command, 0, json.dumps(dict(
                success=True, readOnly=True, imagePayloadReads=0, metadataHeaderReads=2,
                results=[dict(id=entries[0]["id"], items=[dict(picture="pump.svg",
                    stateGroup={"states": [1,2]}, preset={"value": 0})])])))
        lookup = MODULE.Lookup()
        requests = MODULE.batch_requests([dict(query="泵")] * 3)
        with patch.object(MODULE, "native_helper_path", return_value=FILE), \
             patch.object(MODULE.subprocess, "run", side_effect=native):
            rows = lookup._canonical_native(requests, split_large=True)
        self.assertEqual([row["id"] for row in rows], ["0","1","2"])
        self.assertEqual(lookup.last_metadata["metadataHeaderReads"], 6)
        self.assertEqual(lookup.last_metadata["batchCount"], 3)
        self.assertEqual(MODULE.shortlist(rows[1])["items"][0]["stateCount"], 2)
        self.assertEqual(rows[1]["items"][0]["preset"], {"value": 0})

    def test_cli_brief_keeps_full_typed_data_in_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "完整预设.json"
            command = [sys.executable, "-B", str(FILE), "batch", "--requests", "-",
                       "--brief", "--output", str(path)]
            requests = [dict(query="四档钥匙选择开关", stateCount=4, kind="picture"), dict(usageCategories=True)]
            proc = subprocess.run(command, input=json.dumps(dict(requests=requests),
                                  ensure_ascii=False).encode("utf-8"), capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout[:300])
            brief = json.loads(proc.stdout)
            self.assertTrue(brief["shortlistOnly"])
            item = brief["results"][0]["items"][0]
            self.assertNotIn("preset", item)
            self.assertEqual(item["stateCount"], 4)
            full = json.loads(path.read_bytes())
            self.assertEqual(full["imagePayloadReads"], 0)
            self.assertEqual(len(full["results"][0]["items"][0]["preset"]["imageStates"]), 4)
            self.assertEqual(full["results"][1]["status"], "usage-categories")

    def test_large_brief_export_returns_receipt_not_replay_cursor(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.json"
            query = [sys.executable, "-I", "-B", str(FILE), "batch", "--requests", "-",
                     "--brief", "--output", str(path), "--max-bytes", "1024"]
            requests = [{"query": "离心泵", "limit": 3}, {"query": "报警灯", "limit": 3}]
            data = json.dumps(requests).encode()
            r = subprocess.run(query, input=data, capture_output=True, check=True)
            receipt = json.loads(r.stdout)
            self.assertLessEqual(len(r.stdout), 1024)
            self.assertTrue(receipt["summaryOnly"])
            self.assertNotIn("nextCursor", receipt)
            self.assertEqual(Path(receipt["output"]), path.resolve())
            saved = path.read_bytes()
            self.assertEqual(len(json.loads(saved)["results"]), 2)
            again = subprocess.run(query + ["--cursor", "wrong"], input=data, capture_output=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(saved, path.read_bytes())

    def test_brief_keeps_native_pipe_geometry_in_mixed_batch(self):
        requests = [{"query": "向上流动的管道"}, {"query": "三通"}, {"query": "三通阀", "limit": 1},
                    {"query": "垂直管道", "kind": "picture", "limit": 1}]
        output = subprocess.run([sys.executable, "-B", str(FILE), "batch", "--requests", "-", "--brief"],
                                input=json.dumps({"requests": requests}).encode(), capture_output=True, check=True)
        pipe, branch, valve, picture = json.loads(output.stdout)["results"]
        self.assertEqual(pipe["status"], "native-control")
        self.assertEqual(pipe["items"], [])
        self.assertEqual(pipe["capabilityRequest"], {"widgetType": "pipe"})
        self.assertEqual(pipe["reference"], "references/pages/pipes.md")
        self.assertEqual(pipe["recommendedProperties"], {"pipe.type": "straight", "pipe.rotation.orientation": 1,
                                                        "pipe.rotation.angle_degrees": 0, "pipe.flow_direction": -1})
        self.assertEqual(branch["recommendedProperties"]["pipe.type"], "tee")
        self.assertIn("阀", valve["items"][0]["aiSubject"])
        self.assertEqual(picture["items"][0]["matchedSource"], "pipe_straight_vertical_base_soft_modelled.svg")

    def test_page_previews_keep_selected_frame_and_preset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "page"
            rows = self.lookup._canonical_native(
                [dict(query=term, limit=2) for term in
                 ("电动蝶阀开启", "黄色报警灯", "实时趋势图", "电动蝶阀开启")])
            self.assertEqual(rows[0]["pageSeries"], "process_line")
            item = next(i for i in rows[0]["items"] if i.get("pageChoice"))
            self.assertNotEqual(item["matchedSource"], item["picture"])
            original = json.dumps(item["preset"])
            MODULE.preview_choices(self.lookup, rows, path)
            self.assertEqual(len(list(path.glob("*.png"))), 2)
            self.assertEqual(item["previewImages"], rows[3]["items"][0]["previewImages"])
            self.assertEqual(original, json.dumps(item["preset"]))
            brief = MODULE.shortlist(rows[0])
            self.assertTrue(brief["items"][0]["pageChoice"])
            self.assertEqual(brief["items"][0]["previewImages"], item["previewImages"])
            self.assertTrue(Path(item["previewImages"][0]).read_bytes().startswith(b"\x89PNG"))
            with self.assertRaises(FileExistsError):
                MODULE.preview_choices(self.lookup, rows, path)

    def test_subject_suggestion_preserves_not_found_in_brief(self):
        row = dict(query="带刻度的玻璃转子流量计", status="not-found", items=[],
                   broaderQuery="转子流量计", moreCandidates=False)
        self.assertEqual(MODULE.shortlist(row), row)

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
