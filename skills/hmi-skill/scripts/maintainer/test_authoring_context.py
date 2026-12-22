"""Real bundled catalog regression; does not mock a model or execute TN."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("authoring_context", SKILL / "scripts/authoring_context.py")
MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MODULE)


class AuthoringContextTest(unittest.TestCase):
    def test_compact_display_guidance(self):
        context = MODULE.build(["add-control"], controls=["picture", "lcd", "numeric-indicator"],
                               detail="compact")
        self.assertIn("06_仪表盘", context["policy"])
        self.assertIn("03_容器", context["policy"])
        picture, lcd, numeric = context["controls"]["data"]["results"]
        self.assertIn("svg-gauge-panel", picture["authoringHint"])
        self.assertIn('displayStyle:"text"', lcd["authoringHint"])
        self.assertIn("lcd", numeric["authoringHint"])

    def test_custom_lua_only_loads_authoring_guide_and_links_the_contract(self):
        for detail in ("full", "compact"):
            result = MODULE.build(["write-custom-lua"], detail=detail)
            self.assertNotIn("editCommands", result)
            self.assertNotIn("deviceCommands", result)
            guide, = result["documents"]
            self.assertEqual(result["protocolSelection"]["standard"], "add-device-and-points")
            self.assertEqual(guide["path"], "references/devices/custom-lua.md")
            self.assertEqual("content" in guide, detail == "full")
            self.assertIn("device.customLua.create", result["policy"])
            if detail == "full":
                self.assertEqual(guide["content"], (SKILL / guide["path"]).read_text(encoding="utf-8"))
                for path in result["routes"][0]["optionalRead"]:
                    self.assertTrue((SKILL / path).is_file())
                    self.assertIn("(" + Path(path).name + ")", guide["content"])

    def test_request_json_and_read_only_cursor_share_a_stable_result(self):
        command = [sys.executable, "-B", str(SKILL / "scripts/authoring_context.py"), "--request-file", "-"]
        request = json.dumps({"tasks": ["add-control", "write-lua"], "controls": ["label", "grid"],
                              "properties": ["text", "selectionBehavior"], "lua": ["ui:read", "ui:set"]})

        def run(*args):
            return subprocess.run([*command, *args], input=request, capture_output=True,
                                  encoding="utf-8", timeout=15)

        complete = run("--max-bytes", "0")
        self.assertEqual(complete.returncode, 0, complete.stderr + complete.stdout)
        data = json.loads(complete.stdout)
        self.assertTrue(data["success"])
        self.assertEqual(data["lua:ui:read"]["data"]["apiId"], "CUILuaUtil.read")
        self.assertNotIn("examples", data["lua:ui:read"]["data"])
        first = run("--max-bytes", "1024")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        page = json.loads(first.stdout)
        self.assertTrue(page["nextCursor"])
        second = run("--max-bytes", "1024", "--cursor", page["nextCursor"])
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        resumed = json.loads(second.stdout)
        self.assertEqual(page["sha256"], resumed["sha256"])
        self.assertEqual(resumed["start"], len(page["parts"]))
        for reply in (first, second):
            self.assertLessEqual(len(reply.stdout.encode("utf-8")), 1024)
        conflict = run("--tasks", "add-control")
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn("cannot be combined", json.loads(conflict.stdout)["error"])

    def test_full_export_splits_oversized_documents_and_preserves_full_json(self):
        data = MODULE.build(["modify-control"], detail="full")
        long_document = "汉" * 20480 + "\n" * 1900 + "末尾"
        data["documents"] = [{"path": "long-document.md", "content": long_document}]
        with tempfile.TemporaryDirectory(prefix="hmi-long-context-") as directory:
            receipt = MODULE.save_parts(data, Path(directory))
            self.assertEqual(MODULE.read_json(Path(receipt["resultFile"])), data)
            self.assertEqual(MODULE.read_json(Path(receipt["partsFile"])), receipt)
            parts = [Path(item["path"]).read_bytes() for item in receipt["mustReadParts"]]
            for part in parts:
                self.assertLessEqual(len(part), 40001)
                self.assertLessEqual(part.count(b"\n"), 1801)
            joined = b"".join(part[:-1] for part in parts).decode("utf-8")
            self.assertIn(long_document, joined)

    def test_dynamic_queries_distinguish_markers_color_targets_and_scene_actions(self):
        context = MODULE.build(["modify-control"], controls=["line", "label", "scene3d"],
                               properties=["colorCondition", "animations.color"], detail="compact")
        line, label, scene = context["controls"]["data"]["results"]
        for item, targets in ((line, ["border"]), (label, ["text"]), (scene, None)):
            self.assertFalse(item["runtimeContracts"])
            routing = item["animationCapabilities"]
            self.assertEqual(routing.get("colorTargets"), targets)
            self.assertIn("colorCondition", routing["doNotWrite"])
        self.assertIn("scene3d-draft", scene["animationCapabilities"]["reference"])
        self.assertIn("color", line["animationCapabilities"]["definitions"])
        self.assertIn("color", scene["animationCapabilities"]["unsupported"])

    def test_verification_only_reads_target_rules_without_saved_defaults_or_commands(self):
        with patch.object(MODULE, "command", side_effect=AssertionError("No property/Lua subprocess for verification-only context")):
            result = MODULE.build(["verify-runtime-interaction"], ["tree", "edit"], detail="compact")
        self.assertTrue(result["success"])
        self.assertNotIn("controls", result)
        self.assertNotIn("editCommands", result)
        rules = result["runtimeVerification"]
        self.assertEqual(rules["requestedControlTypes"], ["tree", "edit"])
        self.assertEqual(rules["unmappedControlTypes"], [])
        self.assertEqual(len(rules["rows"]), 6)
        self.assertTrue(all(set(row) == {"target", "operation", "observations", "pitfalls"}
                            for row in rules["rows"]))
        self.assertTrue(all(row["target"].startswith(("tree", "edit", "密码"))
                            for row in rules["rows"]))

    def test_verification_unmapped_type_does_not_guess_a_button_operation(self):
        with patch.object(MODULE, "command", side_effect=AssertionError("No unrelated catalog lookup")):
            result = MODULE.build(["verify-runtime-interaction"], ["label"], detail="compact")
        self.assertEqual(result["runtimeVerification"]["rows"], [])
        self.assertEqual(result["runtimeVerification"]["unmappedControlTypes"], ["label"])

    def test_verification_rules_survive_bounded_file_output(self):
        result = MODULE.build(["verify-runtime-interaction"], ["tree"], detail="compact")
        with tempfile.TemporaryDirectory() as directory:
            summary = MODULE.save_parts(result, Path(directory))
            records = []
            for part in summary["mustReadParts"]:
                text = Path(part["path"]).read_text(encoding="utf-8")
                records.extend(json.loads(block.split("\n```", 1)[0])
                               for block in text.split("```json\n")[1:])
        retained = [record["data"] for record in records if record["kind"] == "runtimeVerification"]
        self.assertEqual(retained, [result["runtimeVerification"]])
        self.assertLess(sum(part["bytes"] for part in summary["mustReadParts"]), 10000)

    def test_mixed_authoring_and_verification_keeps_requested_typed_properties(self):
        result = MODULE.build(["modify-control", "verify-runtime-interaction"], ["edit"],
                              properties=["decimalPlaces"], detail="compact")
        self.assertTrue(result["success"])
        self.assertIn("editCommands", result)
        fields = result["controls"]["data"]["results"][0]["fields"]
        self.assertTrue(any(f["pathComponents"] == ["props", "decimalPlaces"] for f in fields))
        self.assertEqual(len(result["runtimeVerification"]["rows"]), 2)

    def test_device_routes_resolve_only_relevant_documents_without_lua_queries(self):
        with patch.object(MODULE, "command", side_effect=AssertionError("No Lua/control query for a device route")):
            create = MODULE.build(["add-device-and-points"], detail="compact")
            modify = MODULE.build(["modify-device-and-points"], detail="compact")
        for result in (create, modify):
            self.assertTrue(result["success"])
            self.assertTrue(all("content" not in doc for doc in result["documents"]))
            self.assertTrue(all((SKILL / doc["path"]).is_file() for doc in result["documents"]))
            self.assertFalse(any(key.startswith("lua:") for key in result))
        canonical = MODULE.build(["manage-device-point-bindings"], detail="compact")
        for result in (create, modify):
            self.assertEqual(result["documents"], canonical["documents"])
            self.assertEqual(result["deviceCommands"], canonical["deviceCommands"])
            self.assertNotIn("editCommands", result)
        self.assertIn("--draft-mode metadataPreset", create["routes"][0]["exactQuery"])

    def test_device_context_preserves_page_commands_for_binding_and_mixed_tasks(self):
        with patch.object(MODULE, "command", side_effect=AssertionError("No model/catalog execution needed")):
            binding = MODULE.build(["bind-control"], detail="compact")
            mixed = MODULE.build(["modify-device-and-points", "modify-control"], detail="compact")
            full = MODULE.build(["modify-device-and-points"], detail="full")
        for result in (binding, mixed):
            self.assertIn("deviceCommands", result)
            self.assertIn("updateSpec", result["editCommands"])
        self.assertNotIn("editCommands", full)
        self.assertEqual(full["deviceCommands"], binding["deviceCommands"])
        # Combined legacy task names share one required workflow, not repeated document bundles.
        combined=MODULE.build(["add-device-and-points", "modify-device-and-points", "bind-control"], detail="compact")
        self.assertEqual(len(combined["documents"]),1)
        with tempfile.TemporaryDirectory() as directory:
            saved=MODULE.save_parts(mixed,Path(directory))
            texts='\n'.join(Path(p['path']).read_text(encoding='utf8') for p in saved['mustReadParts'])
            self.assertIn(json.dumps(mixed['deviceCommands'],ensure_ascii=False,separators=(',',':')),texts)
            self.assertIn(json.dumps(mixed['editCommands'],ensure_ascii=False,separators=(',',':')),texts)

    def test_compact_grid_unknown_default_field_keeps_real_semantic_route(self):
        result = MODULE.build(["modify-control"], controls=["grid"],
                              properties=["selectionBehavior"], detail="compact")
        self.assertTrue(result["success"])
        control = result["controls"]["data"]["results"][0]
        self.assertEqual(control["fields"], [])  # Do not invent native defaults.
        self.assertEqual(control["fieldQueryKeys"], ["selectionBehavior"])
        self.assertIn("references/pages/property-grid.md", control["semanticReferences"])
        self.assertTrue(all((SKILL / path).is_file() for path in control["semanticReferences"]))
        self.assertTrue(all("content" not in doc for doc in result["documents"]))
        # Optional native contracts are separate from exact authored defaults.
        contract = next(field for field in control["runtimeContracts"]
                        if field["path"] == "selectionBehavior")
        self.assertFalse(contract["presentByDefault"])
        self.assertEqual(contract["enum"], ["SelectRows", "SelectColumns", "SelectItems"])
        self.assertEqual(contract["defaultValue"], "SelectRows")
        self.assertTrue((SKILL / control["runtimeContractSource"]).is_file())

    def test_compact_unknown_optional_field_is_not_invented(self):
        result = MODULE.build(["modify-control"], controls=["grid"],
                              properties=["not_a_grid_property_789"], detail="compact")
        control = result["controls"]["data"]["results"][0]
        self.assertEqual(control["fields"], [])
        self.assertEqual(control["runtimeContracts"], [])
        self.assertIsNone(control["runtimeContractSource"])

    def test_compact_update_shape_modifies_actual_page_preserving_other_fields(self):
        import copy
        spec = importlib.util.spec_from_file_location("context_page_builder", SKILL / "scripts/page_builder.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        original = builder.Builder().apply({"page": {"ui_code": "context_update"},
            "widgets": [{"id": "grid_a", "type": "grid"}, {"id": "keep_label", "type": "label"}]})
        original["widgets"][0]["preserve_unknown"] = {"nested": [1, True]}
        frozen = copy.deepcopy(original)
        context = MODULE.build(["modify-control"], detail="compact")
        update = context["editCommands"]["updateSpec"]
        update["changes"][0] = {"id": "grid_a", "props": {"selectionBehavior": "SelectRows"}}
        result = builder.Builder().apply(update, original)
        expected = copy.deepcopy(frozen)
        expected["widgets"][0]["props"]["selectionBehavior"] = "SelectRows"
        self.assertEqual(result, expected)
        self.assertEqual(original, frozen)
        for item in ({"id": "grid_a", "properties": {"selectionBehavior": "SelectRows"}},
                     {"id": "grid_a", "props": {"selectionBehavior": "SelectRows"}},
                     {"id": "grid_a", "type": "grid", "props": {"selectionBehavior": "SelectRows"}}):
            with self.subTest(item=item):
                with self.assertRaisesRegex(ValueError, "widgets adds controls.*must use changes"):
                    builder.Builder().apply({"widgets": [item]}, original)
                self.assertEqual(original, frozen)

    def test_compact_grid_known_field_retains_typed_value_and_topic_once(self):
        result = MODULE.build(["modify-control"], controls=["grid"],
                              properties=["headerSortable"], detail="compact")
        self.assertTrue(result["success"])
        control = result["controls"]["data"]["results"][0]
        field = next(field for field in control["fields"]
                     if field["pathComponents"] == ["props", "headerSortable"])
        self.assertEqual(field["type"], "boolean")
        self.assertTrue(field["default"])
        self.assertEqual(control["semanticReferences"].count("references/pages/property-grid.md"), 1)

    def test_picture_context_uses_one_real_native_query_without_python_lookup(self):
        if not os.environ.get("TN_HMI_PICTURE_QUERY_PATH") or not os.environ.get("TN_HMI_PICTURE_DATABASE"):
            self.skipTest("Set the actual native helper and installed picture database for this integration test")
        original = MODULE.native_pictures
        native_values = []
        def capture(*args, **kwargs):
            value = original(*args, **kwargs)
            native_values.append(json.loads(json.dumps(value)))
            return value
        with patch.object(MODULE, "native_pictures", side_effect=capture) as native:
            with patch.object(MODULE, "command", side_effect=AssertionError("Python picture helper must not be invoked")):
                result = MODULE.build(["choose-or-replace-picture"], picture_queries=["离心泵", "管道"], detail="compact")
        self.assertTrue(result["success"])
        self.assertEqual(native.call_count, 1)
        data = result["pictures"]["data"]
        pump = data["results"][0]["items"][0]
        self.assertTrue(pump["presetComplete"])
        self.assertFalse(pump["presetReadRequired"])
        self.assertTrue(pump["stateGroup"]["states"])
        self.assertEqual(pump["preset"], native_values[0]["data"]["results"][0]["items"][0]["preset"],
                         "Preserve the complete current native preset, not an old gallery snapshot")
        self.assertEqual(data["results"][1]["widgetTypes"], ["pipe"])
        self.assertEqual(data["imagePayloadReads"], 0)
        projected = MODULE.stdout_context(result)["pictures"]["data"]
        self.assertTrue(projected["shortlistOnly"])
        self.assertNotIn("elapsedMs", projected)
        self.assertNotIn("preset", projected["results"][0]["items"][0])
        self.assertEqual(projected["results"][0]["items"][0]["matchedSource"], pump["matchedSource"])

    def test_existing_control_edit_bundles_update_contract_without_create_docs(self):
        result = MODULE.build(["modify-existing-project", "modify-control"])
        self.assertTrue(result["success"])
        paths = [document["path"] for document in result["documents"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn("references/project/editing.md", paths)
        self.assertIn("references/pages/page-builder.md", paths)
        self.assertNotIn("references/pages/creation-fast-path.md", paths)
        helper = next(document for document in result["documents"]
                      if document["path"] == "references/pages/page-builder.md")
        self.assertEqual(helper["content"],
                         (SKILL / helper["path"]).read_text(encoding="utf-8-sig"))

    def test_existing_project_commands_follow_page_script_and_point_without_edits(self):
        import shutil
        result = MODULE.build(["continue-project-task", "modify-existing-project", "modify-control"],
                              detail="compact")
        lookup = result["projectLookup"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            project = root / "existing project"
            shutil.copytree(SKILL / "assets/examples/pump-station-business", project)
            def snapshot():
                return {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
            original = snapshot()
            values = {"<project>": str(project), "<ui_code>": "home",
                      "<widgetId>": "refresh_status", "<pointId>": "1002"}
            replies = {}
            for query in ("inspect", "trace", "widgetRefs", "pageRefs", "pointRefs"):
                args = [values.get(arg, arg) for arg in lookup[query].split()[1:]]
                proc = subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=SKILL,
                                      capture_output=True, encoding="utf-8", timeout=20)
                self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
                replies[query] = json.loads(proc.stdout)
                self.assertTrue(replies[query]["success"])
            self.assertEqual(original, snapshot())
            self.assertEqual(replies["trace"]["widgetId"], "refresh_status")
            self.assertIn("pages/home.lua", replies["trace"]["sources"])
            self.assertTrue(any(r.get("method") == "setClickEvent"
                                for r in replies["widgetRefs"]["matches"]))
            self.assertTrue(any(r["kind"] == "definition" for r in replies["pointRefs"]["matches"]))
            parts = MODULE.save_parts(result, root / "output")
            saved = "".join(Path(item["path"]).read_text(encoding="utf-8") for item in parts["mustReadParts"])
            self.assertIn(lookup["trace"], saved)
            self.assertIn(lookup["pageRefs"], saved)
        self.assertNotIn("projectLookup", MODULE.build(["create-basic-project"], detail="compact"))

    def test_single_bundle_has_complete_docs_defaults_presets_and_signatures(self):
        result = MODULE.build(["create-basic-project", "add-control", "choose-or-replace-picture"],
                              ["label", "pipe", "picture"],
                              SKILL / "assets/examples/picture-lookup/requests.json", ["ui:read", "ui:setClickEvent"])
        self.assertTrue(result["success"])
        paths = [doc["path"] for doc in result["documents"]]
        self.assertEqual(len(paths), len(set(paths)))
        for doc in result["documents"]:
            self.assertEqual(doc["content"], (SKILL / doc["path"]).read_text(encoding="utf-8-sig"))
        self.assertEqual(result["controls"]["data"]["results"][1]["defaults"]["widgetType"], "pipe")
        self.assertEqual(result["lua:ui:read"]["data"]["apiId"], "CUILuaUtil.read")
        self.assertIn("pictures", result)

    def test_unknown_routes_and_forbidden_controls_do_not_pass(self):
        with self.assertRaises(ValueError):
            MODULE.build(["../../source"])
        self.assertFalse(MODULE.build(["add-control"], ["pipeh"])["success"])

    def test_failed_control_query_remains_visible_in_bounded_stdout(self):
        result = MODULE.build(["add-control"], ["label", "table"])
        self.assertFalse(result["success"])
        with tempfile.TemporaryDirectory() as directory:
            summary = MODULE.save_parts(result, Path(directory))
        self.assertFalse(summary["success"])
        self.assertEqual(summary["queryErrors"], [{
            "query": "controls", "requestedType": "table",
            "error": "Unknown requested control type", "controlType": "table",
            "suggestedControlType": "grid"
        }])

    def test_comma_separated_lua_names_are_exact_separate_queries(self):
        result = MODULE.build(["write-lua"], lua=["ui:read,ui:get", "ui:set", "ui:get"])
        self.assertTrue(result["success"])
        self.assertEqual({key for key in result if key.startswith("lua:")}, {"lua:ui:read", "lua:ui:get", "lua:ui:set"})
        self.assertEqual(result["lua:ui:read"]["data"]["apiId"], "CUILuaUtil.read")

    def test_controls_accept_shell_or_comma_separation_and_dedupe_after_expansion(self):
        fake_result = {"exitCode": 0, "data": {"success": True, "results": []}}
        with patch.object(MODULE, "command", return_value=fake_result) as query:
            result = MODULE.build(
                ["add-control"],
                controls=["label, button", "pipe", "LABEL,label"],
            )
        self.assertTrue(result["success"])
        query.assert_called_once_with(
            "catalog.py", "controls", "show-many", "label", "button", "pipe"
        )

    def test_cli_expands_comma_separated_control_list(self):
        with tempfile.TemporaryDirectory(prefix="hmi-controls-cli-") as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SKILL / "scripts/authoring_context.py"),
                    "--tasks",
                    "add-control",
                    "--controls",
                    "label, button",
                    "--output",
                    directory,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            summary = json.loads(result.stdout)
            self.assertTrue(summary["success"])
            contents = "\n".join(
                Path(part["path"]).read_text(encoding="utf-8")
                for part in summary["mustReadParts"]
            )
            self.assertIn('"requestedType":"label"', contents)
            self.assertIn('"requestedType":"button"', contents)

    def test_control_limit_applies_after_comma_expansion(self):
        names = [f"control-{index}" for index in range(21)]
        with self.assertRaisesRegex(ValueError, "expanded control types"):
            MODULE.build(["add-control"], controls=[",".join(names)])

    def test_preferred_vessel_pictures_resolve_in_installed_gallery(self):
        if not os.environ.get("TN_HMI_PICTURE_QUERY_PATH") or not os.environ.get("TN_HMI_PICTURE_DATABASE"):
            self.skipTest("Requires installed gallery and native query tool")
        choices = json.loads((SKILL / "assets/ui-style/vessel-choices.json").read_bytes())
        self.assertEqual(len(set(choices.values())), 14)
        self.assertTrue(set(choices.values()).isdisjoint({
            "horizontal_water_storage_tank_twin_saddles_variable_level_base.svg",
            "spherical_process_liquid_tank_cross_braced_columns_variable_level_base.svg",
        }))
        result = MODULE.build(["choose-or-replace-picture"], picture_queries=list(choices))
        self.assertTrue(result["success"])
        for row, expected in zip(result["pictures"]["data"]["results"], choices.values(), strict=True):
            item = row["items"][0]
            self.assertEqual(item["shortFileName"], expected)
            self.assertEqual(item["recommendedWidgetType"], "picture")
            self.assertTrue(item["presetComplete"])

    def test_plain_picture_queries_and_explicit_file_argument_contract(self):
        result = MODULE.build(["choose-or-replace-picture"], picture_queries=["离心泵", "settings gear icon", "管道"])
        self.assertTrue(result["success"])
        pictures = result["pictures"]["data"]["results"]
        self.assertIn(pictures[0]["status"], ("matched", "needs-review"))
        pump = pictures[0]["items"][0]
        self.assertTrue(pump["picture"])
        self.assertIn(pump["picture"], [state["imageSource"].lstrip("@")
                                      for state in pump["stateGroup"]["states"]])
        self.assertIn(pictures[1]["status"], ("matched", "needs-review"))
        self.assertTrue(pictures[1]["items"][0]["presetComplete"])
        self.assertEqual(pictures[2]["widgetTypes"], ["pipe"])
        missing = MODULE.build(["choose-or-replace-picture"], picture_queries=["unknown-asset-no-such-98765"])
        self.assertFalse(missing["success"])
        self.assertEqual(missing["unresolvedPictureRequests"], ["0"])
        with self.assertRaisesRegex(ValueError, "JSON file"):
            MODULE.build(["choose-or-replace-picture"], pictures="离心泵,设置")

    def test_bounded_parts_preserve_every_document_and_do_not_overwrite(self):
        result = MODULE.build(["create-basic-project", "create-basic-project", "add-control"], ["label", "pipe"])
        with tempfile.TemporaryDirectory(prefix="hmi-context-test-") as directory:
            first = MODULE.save_parts(result, Path(directory))
            second = MODULE.save_parts(result, Path(directory))
            self.assertNotEqual(first["output"], second["output"])
            contents = []
            for part in first["mustReadParts"]:
                raw = Path(part["path"]).read_bytes()
                self.assertLessEqual(len(raw), 40001)
                contents.append(raw.decode("utf-8"))
                self.assertLessEqual(raw.count(b"\n"), 1801)
            for doc in result["documents"]:
                self.assertTrue(any(doc["content"] in content for content in contents))
            self.assertEqual(len(result["tasks"]), 2)
        with self.assertRaises(ValueError):
            MODULE.save_parts(result, SKILL / "do-not-write")

    def test_builtin_local_device_is_not_queried_as_plugin(self):
        result = MODULE.command("catalog.py", "devices", "show", "local_hmi")
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["data"]["deviceTemplate"]["deviceId"], "0")
        self.assertEqual(result["data"]["kind"], "builtin-local-device")
        self.assertTrue((SKILL / result["data"]["reference"]).is_file())
        invalid = MODULE.command("catalog.py", "devices", "show", "local_hmi", "--model", "S7-1200")
        self.assertNotEqual(invalid["exitCode"], 0)
        self.assertFalse(invalid["data"]["success"])

    def test_fractional_numeric_indicator_value_has_source_supported_number_type(self):
        fields = json.loads((SKILL / "catalogs/controls/fields/numeric-indicator.json").read_text(encoding="utf-8-sig"))["fields"]
        value = next(field for field in fields if field["pathComponents"] == ["props", "value"])
        self.assertEqual(value["type"], "number")
        self.assertIn("doubleProp", value["typeEvidence"])

    def test_linear_gauge_fractional_range_value_and_step_have_source_evidence(self):
        fields = json.loads((SKILL / "catalogs/controls/fields/linear-gauge.json").read_text(encoding="utf-8-sig"))["fields"]
        for key in ("minValue", "maxValue", "value", "step", "majorTickStep", "scaleOffsetFromFrame"):
            field = next(item for item in fields if item["pathComponents"] == ["props", key])
            self.assertEqual(field["type"], "number", key)
            self.assertIn("configureLinearGauge", field["typeEvidence"])

    def test_compact_control_query_preserves_fractional_type_hints_without_duplicates(self):
        result = MODULE.command("catalog.py", "controls", "show", "linear-gauge", "--compact")
        self.assertEqual(result["exitCode"], 0)
        self.assertNotIn("defaultPropertyTypes", result["data"]["defaults"])
        self.assertIn(["props", "step"], result["data"]["fractionalValuePaths"])
        self.assertIsNone(result["data"]["fields"])


if __name__ == "__main__":
    unittest.main()
