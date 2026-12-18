"""Real catalog/default and native TUI preservation regression."""
import copy
import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
spec = importlib.util.spec_from_file_location("page_builder", SKILL / "scripts/page_builder.py")
MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MODULE)


class PageBuilderTest(unittest.TestCase):
    def test_animation_profiles_round_trip_and_reject_unpublished_keys(self):
        from control_animations import catalog, profile
        kinds = {entry["widgetType"] for entry in self.builder.entries.values()} - set(self.builder.forbidden)
        self.assertEqual(kinds, set(catalog()["controls"]))
        binding = {"deviceId": "0", "segment": "LW", "address": "0", "type": "UINT16"}
        all_keys = set().union(*catalog()["profiles"])
        for kind in sorted(kinds):
            for key in sorted(all_keys):
                with self.subTest(kind=kind, animation=key):
                    animation = {"enabled": True, "binding": binding, "trigger": {"type": "==", "value": "1"}}
                    if key == "color" and key in profile(kind):
                        target = profile(kind)[key]["properties"]["params"]["properties"]["target"]["enum"][0]
                        animation["params"] = {"target": target, "color": "#2244aa"}
                    if key == "image_switch":
                        animation["params"] = {"imageSource": "000_centrifugal_pump_0.svg"}
                    spec = {"id": "a", "type": kind, "props": {"animations": {key: animation}}}
                    if key not in profile(kind):
                        with self.assertRaisesRegex(ValueError, "does not support"):
                            self.builder.widget(spec)
                        continue
                    saved = MODULE.parse_json(json.dumps(self.builder.widget(spec)))
                    self.assertEqual(saved["props"]["animations"][key], animation)

    def test_animation_delta_preserves_legacy_and_checks_effective_settings(self):
        from control_animations import MARKERS
        props = {"animations": {"color": {"enabled": True, "params": {"target": "text", "color": "#00ff00"},
                 "binding": {"deviceId": "0", "segment": "LW", "address": "0"}}}}
        page = self.builder.apply({"page": {"ui_code": "main"},
                                   "widgets": [{"type": "label", "id": "a", "props": props}]})
        page["widgets"][0]["props"]["colorCondition"] = {"expression": "old"}
        before = copy.deepcopy(page)
        def update(delta):
            return self.builder.apply({"changes": [{"id": "a", "props": delta}]}, page)
        for marker in MARKERS:
            with self.assertRaisesRegex(ValueError, "design marker"):
                update({marker: "value"})
        for patch in [{"color": {"params": {"target": "fill"}}}, {"color": {"enabled": 1}},
                      {"blink": {"enabled": True}}, {"rotate": {"enabled": True}},
                      {"color": {"trigger": {"type": "range", "minimum": "4", "maximum": "3"}}}]:
            with self.assertRaises(ValueError):
                update({"animations": patch})
        updated = update({"animations": {"color": {"params": {"color": "#ff0000"}}}})
        expected = copy.deepcopy(before)
        expected["widgets"][0]["props"]["animations"]["color"]["params"]["color"] = "#ff0000"
        self.assertEqual(updated, expected)
        self.assertEqual(page, before)

    def test_inspect_csv_mistake_is_explained_without_inferred_values_or_writes(self):
        with tempfile.TemporaryDirectory(prefix="hmi-inspect-args-") as directory:
            target = Path(directory) / "home.tui"
            page = {"ui_code": "home", "widgets": [
                {"widgetId": "title", "widgetType": "label", "props": {
                    "text": "原文", "functionKey": {"future": [1, "1", False]},
                    "interactions": {"schemaVersion": 2, "events": []}}},
                {"widgetId": "status", "widgetType": "label", "props": {"text": "就绪"}}]}
            raw = json.dumps(page, ensure_ascii=False).encode("utf-8")
            target.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "separate arguments, not CSV"):
                MODULE.inspect_page(target, ["title,status"], ["text"])
            result = MODULE.inspect_page(target, ["title"], ["text,functionKey,interactions"])
            self.assertEqual(result["widgets"][0]["properties"],
                             [{"key": "text,functionKey,interactions", "exists": False}])
            self.assertEqual(result["argumentHints"][0]["requestedLiteralKey"], "text,functionKey,interactions")
            corrected = MODULE.inspect_page(target, ["title"], ["text", "functionKey", "interactions"])
            self.assertNotIn("argumentHints", corrected)
            self.assertEqual([p["value"] for p in corrected["widgets"][0]["properties"]],
                             list(page["widgets"][0]["props"].values()))
            self.assertEqual(result["sha256"], corrected["sha256"])
            self.assertEqual(target.read_bytes(), raw)

    def test_inspect_existing_literal_comma_id_and_key_are_not_split(self):
        with tempfile.TemporaryDirectory(prefix="hmi-inspect-literal-") as directory:
            target = Path(directory) / "home.tui"
            value = {"typed": [False, 1, "1"]}
            page = {"widgets": [{"widgetId": "a,b", "widgetType": "label",
                                  "props": {"a": 1, "b": 2, "a,b": value}},
                                 {"widgetId": "a", "props": {}}, {"widgetId": "b", "props": {}}]}
            raw = json.dumps(page).encode("utf-8")
            target.write_bytes(raw)
            result = MODULE.inspect_page(target, ["a,b"], ["a,b"])
            self.assertNotIn("argumentHints", result)
            self.assertEqual(result["widgets"][0]["id"], "a,b")
            self.assertEqual(result["widgets"][0]["properties"], [{"key": "a,b", "exists": True, "value": value}])
            self.assertEqual(target.read_bytes(), raw)

    def setUp(self):
        self.builder = MODULE.Builder()
        self.spec = {"page": {"ui_code": "home", "pageWidth": 800, "pageHeight": 480},
                     "widgets": [{"id": "title", "type": "label", "x": 20, "y": 20,
                                  "props": {"text": "泵站演示", "textStyle": {"size": 24}}},
                                 {"id": "pump", "type": "picture", "picture": "000_centrifugal_pump_0.svg", "x": 40, "y": 100}]}

    def test_defaults_and_picture_preset_are_complete(self):
        page = self.builder.apply(self.spec)
        label, pump = page["widgets"]
        self.assertEqual(label["props"]["text"], "泵站演示")
        defaults = MODULE.read(SKILL / "catalogs/controls/authoritative/label.json")["defaultProperties"]
        for key in defaults:
            self.assertIn(key, label["props"])
        self.assertEqual(label["props"]["textStyle"]["family"], defaults["textStyle"]["family"])
        self.assertEqual(len(pump["props"]["imageStates"]), 5)
        self.assertEqual(pump["props"]["imageStates"][0]["imageSource"], "000_centrifugal_pump_0.svg")

    def test_all_allowed_catalog_controls_preserve_complete_defaults(self):
        count = 0
        for name, entry in self.builder.entries.items():
            if name in self.builder.forbidden:
                continue
            with self.subTest(control=name):
                widget = self.builder.widget({"id": "fixture", "type": name})
                defaults = MODULE.read(SKILL / "catalogs/controls" / entry["defaults"])
                self.assertEqual(widget["props"], defaults["defaultProperties"])
                self.assertEqual(widget["widgetType"], defaults["widgetType"])
                count += 1
        # Current native export adds media controls; legacy pipeh/pipev remain forbidden.
        self.assertIn("video", self.builder.entries)
        self.assertIn("inference", self.builder.entries)
        catalog = MODULE.read(SKILL / "catalogs/controls/authoritative-index.json")
        expected = {item["requestedType"] for item in catalog["controls"]} - set(self.builder.forbidden)
        self.assertEqual(set(self.builder.entries) - set(self.builder.forbidden), expected)
        self.assertEqual(count, len(expected))

    def test_preserves_unknown_fields_bindings_and_original_ids(self):
        original = self.builder.apply(self.spec)
        original["futureExtension"] = {"opaque": [1, "2", True]}
        original["bindings"] = [{"futureBinding": "retain"}]
        original["widgets"][0]["props"]["futureProperty"] = {"typed": False}
        changed = self.builder.apply({"changes": [{"id": "title", "props": {"text": "修改后"}}]}, original)
        expected = copy.deepcopy(original)
        expected["widgets"][0]["props"]["text"] = "修改后"
        self.assertEqual(changed, expected)
        self.assertNotEqual(original["widgets"][0]["props"]["text"], "修改后")

    def test_lifecycle_plaintext_encoding_preserves_other_configuration(self):
        original = self.builder.apply(self.spec)
        original["lifecycle"] = {"enable_user_timer": False, "user_timer_interval_ms": 1000,
                                 "initScriptBase64": "eCgp", "userTimerScriptBase64": "",
                                 "futureFlag": {"typed": True}}
        changed = self.builder.apply({"lifecycleScripts": {"userTimer": "update_status_tick() -- 中文\n"}}, original)
        expected = copy.deepcopy(original)
        expected["lifecycle"]["userTimerScriptBase64"] = base64.b64encode("update_status_tick() -- 中文\n".encode("utf-8")).decode("ascii")
        self.assertEqual(changed, expected)
        self.assertEqual(base64.b64decode(changed["lifecycle"]["userTimerScriptBase64"]).decode("utf-8"), "update_status_tick() -- 中文\n")
        self.assertNotIn("lifecycleScripts", changed)
        self.assertEqual(original["lifecycle"]["userTimerScriptBase64"], "")

    def test_list_discovers_real_ids_by_type_and_text_without_writing(self):
        with tempfile.TemporaryDirectory(prefix="hmi-page-list-") as directory:
            target = Path(directory) / "home.tui"
            page = self.builder.apply(self.spec)
            page["widgets"][0]["props"]["text"] = "报警" + "x" * 200 + "末尾"
            raw = json.dumps(page, ensure_ascii=False).encode("utf-8")
            target.write_bytes(raw)
            result = MODULE.list_page(target, ["label"], "末尾", 1)
            self.assertEqual(result["widgets"][0]["id"], "title")
            self.assertEqual(result["widgets"][0]["type"], "label")
            self.assertEqual(len(result["widgets"][0]["textPreview"]), 160)
            self.assertTrue(result["widgets"][0]["textTruncated"])
            self.assertEqual(result["sha256"], MODULE.inspect_page(target, ["title"])["sha256"])
            self.assertFalse(result["executionPerformed"])
            self.assertEqual(target.read_bytes(), raw)
            for limit in (0, 101):
                with self.assertRaises(ValueError):
                    MODULE.list_page(target, limit=limit)

    def test_list_limits_and_rejects_duplicate_ids_instead_of_guessing(self):
        with tempfile.TemporaryDirectory(prefix="hmi-page-list-") as directory:
            target = Path(directory) / "home.tui"
            page = self.builder.apply(self.spec)
            target.write_text(json.dumps(page), encoding="utf-8")
            result = MODULE.list_page(target, limit=1)
            self.assertEqual(result["matchedCount"], 2)
            self.assertTrue(result["truncated"])
            self.assertEqual(len(result["widgets"]), 1)
            page["widgets"][1]["widgetId"] = "TITLE"
            target.write_text(json.dumps(page), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                MODULE.list_page(target)

    def test_lifecycle_rejects_ambiguous_wrong_or_unknown_inputs(self):
        for spec in ({"lifecycleScripts": []}, {"lifecycleScripts": {"timer": "x()"}},
                     {"lifecycleScripts": {"init": False}},
                     {"page": {"lifecycle": {"initScriptBase64": "eCgp"}}, "lifecycleScripts": {"init": "x()"}}):
            with self.assertRaises(ValueError):
                self.builder.apply(spec)

    def test_nested_lifecycle_helper_is_rejected_without_mutating_original(self):
        original = self.builder.apply(self.spec)
        before = copy.deepcopy(original)
        with self.assertRaisesRegex(ValueError, "spec root"):
            self.builder.apply({"page": {"lifecycleScripts": {"init": "initialize()"}}}, original)
        self.assertEqual(original, before)
        self.assertNotIn("lifecycleScripts", original)

    def test_flat_page_metadata_is_rejected_and_nested_form_preserves_types(self):
        flat = {"ui_code": "probe", "pageWidth": 800, "pageHeight": 480, "widgets": []}
        before = copy.deepcopy(flat)
        with self.assertRaisesRegex(ValueError, "under spec.page"):
            self.builder.apply(flat)
        self.assertEqual(flat, before)
        nested = {"page": {key: value for key, value in flat.items() if key != "widgets"}, "widgets": []}
        page = self.builder.apply(nested)
        self.assertEqual(page["ui_code"], "probe")
        self.assertEqual(page["pageWidth"], 800)
        self.assertIsInstance(page["pageWidth"], int)
        self.assertEqual(page["pageHeight"], 480)

    def test_flat_metadata_update_never_mutates_existing_page(self):
        original = self.builder.apply({"page": {"ui_code": "probe"}, "widgets": []})
        original["opaque"] = {"typed": [1, False, "2"]}
        before = copy.deepcopy(original)
        with self.assertRaisesRegex(ValueError, "under spec.page"):
            self.builder.apply({"displayName": "wrong level", "changes": []}, original)
        self.assertEqual(original, before)
        with self.assertRaisesRegex(ValueError, "spec accepts only"):
            self.builder.apply({"unknownRoot": True}, original)
        self.assertEqual(original, before)

    def test_rejects_legacy_types_duplicate_ids_wrong_shapes(self):
        for widgets in ([{"id": "a", "type": "pipeh"}], [{"id": "a", "type": "pipev"}],
                        [{"id": "a", "type": "label"}, {"id": "a", "type": "button"}],
                        [{"id": "a", "type": "label", "visible": "true"}],
                        [{"id": "a", "type": "label", "props": []}],
                        [{"id": "a", "type": "label", "fontSize": 24}],
                        [{"id": "a", "type": "label", "group_id": "1"}]):
            with self.assertRaises(ValueError):
                self.builder.apply({"widgets": widgets})
        with self.assertRaises(ValueError):
            self.builder.apply({"changes": [{"id": "missing", "props": {}}]}, self.builder.apply(self.spec))
        with self.assertRaises(ValueError):
            self.builder.apply({"controls": [{"id": "a", "type": "label"}]})
        page = self.builder.apply({"widgets": [{"id": "member", "type": "label", "group_id": 7}]})
        self.assertEqual(page["widgets"][0]["group_id"], 7)

    def test_cli_refuses_overwrite_or_stale_hash_without_changing_page(self):
        with tempfile.TemporaryDirectory(prefix="hmi-page-test-") as directory:
            base = Path(directory)
            spec_file, page = base / "layout.json", base / "home.tui"
            spec_file.write_text(json.dumps(self.spec, ensure_ascii=False), encoding="utf-8")
            def run(mode, *extra):
                return subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts/page_builder.py"), mode,
                                       "--spec", str(spec_file), "--page", str(page), *extra], capture_output=True, encoding="utf-8")
            self.assertEqual(run("create").returncode, 0)
            self.assertTrue(page.with_suffix(".lua").is_file())
            original = page.read_bytes()
            self.assertNotEqual(run("create").returncode, 0)
            self.assertNotEqual(run("update", "--expected-sha256", "wrong").returncode, 0)
            self.assertEqual(page.read_bytes(), original)

    def test_create_preserves_preexisting_paired_lua(self):
        with tempfile.TemporaryDirectory(prefix="hmi-pair-test-") as directory:
            base = Path(directory)
            spec_file, page = base / "spec.json", base / "home.tui"
            script = page.with_suffix(".lua")
            script.write_text("function retained() return 42 end\n", encoding="utf-8")
            original = script.read_bytes()
            spec_file.write_text(json.dumps(self.spec), encoding="utf-8")
            result = subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts/page_builder.py"),
                                     "create", "--spec", str(spec_file), "--page", str(page)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(script.read_bytes(), original)
            self.assertFalse(json.loads(result.stdout)["pairedLuaCreated"])

    def test_update_requires_hash_and_accepts_the_fresh_list_hash(self):
        with tempfile.TemporaryDirectory(prefix="hmi-update-hash-") as directory:
            page = Path(directory) / "home.tui"
            original = self.builder.apply({"page": {"ui_code": "home", "opaque": [0, False, "2"]}, "widgets": []})
            page.write_text(json.dumps(original), encoding="utf-8")
            raw = page.read_bytes()
            script = page.with_suffix(".lua")
            script.write_bytes(b"-- retain script\n")
            change = {"page": {"displayName": "Hash-probe"}}
            command = [sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/page_builder.py")]
            update = command + ["update", "--page", str(page), "--spec", "-"]
            missing = subprocess.run(update, input=json.dumps(change), capture_output=True, encoding="utf-8")
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("requires --expected-sha256", json.loads(missing.stdout)["error"])
            self.assertEqual(page.read_bytes(), raw)
            missing_ids = subprocess.run(command + ["inspect", "--page", str(page)], capture_output=True, encoding="utf-8")
            self.assertNotEqual(missing_ids.returncode, 0)
            self.assertIn("requires --ids", json.loads(missing_ids.stdout)["error"])
            self.assertEqual(page.read_bytes(), raw)
            inspected = subprocess.run(command + ["list", "--page", str(page)], capture_output=True, encoding="utf-8")
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            saved = subprocess.run(update + ["--expected-sha256", json.loads(inspected.stdout)["sha256"]],
                                   input=json.dumps(change), capture_output=True, encoding="utf-8")
            self.assertEqual(saved.returncode, 0, saved.stdout)
            expected = copy.deepcopy(original)
            expected["displayName"] = "Hash-probe"
            self.assertEqual(json.loads(page.read_bytes()), expected)
            self.assertEqual(script.read_bytes(), b"-- retain script\n")


if __name__ == "__main__":
    unittest.main()
