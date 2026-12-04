"""Regression for published Action V2 deviceAddress targets; no native launch."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "hmi.py"
SPEC = importlib.util.spec_from_file_location("hmi_write_target_check", SCRIPT)
HMI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HMI)


def props(target):
    return {"interactions": {"schemaVersion": 2, "events": [{
        "id": "write", "enabled": True, "trigger": {"type": "click", "parameters": {}},
        "steps": [{"id": "write_value", "actionType": "variable.write",
                   "parameters": {"target": target, "write.algorithm": {
                       "type": "writeConstant", "config": {"writeValue": {
                           "sourceType": "constant", "constant": {"value": 23}}}}},
                   "execution": {"onError": "stopEvent", "retryCount": 0,
                                 "retryDelayMs": 0}}]}]}}


class VariableWriteTargetTest(unittest.TestCase):
    target = {"deviceId": "0", "segment": "RECIPE",
              "address": "RECIPE.batch_recipe.current.temperature",
              "type": "UINT16", "length": 1, "bitStart": -1}

    def errors(self, target):
        value = props(target)
        before = copy.deepcopy(value)
        errors = []
        HMI.validate_variable_write_targets(value, "home.tui/save", errors)
        self.assertEqual(value, before)
        return errors

    def test_real_address_shapes_and_opaque_metadata(self):
        self.assertEqual(self.errors(self.target), [])
        local = {**self.target, "segment": "LW", "address": "5"}
        self.assertEqual(self.errors(local), [])
        self.assertEqual(self.errors({**local, "deviceId": "plc", "legacyNote": {"x": 1}}), [])
        optional = {k: v for k, v in local.items() if k != "bitStart"}
        self.assertEqual(self.errors(optional), [])

    def test_recipe_field_pair_cannot_replace_device_address(self):
        self.assertEqual(len(self.errors({"recipeId": "batch_recipe", "fieldName": "temperature"})), 5)
        for value in (None, [], "RECIPE.batch_recipe.current.temperature"):
            self.assertIn("deviceAddress object", self.errors(value)[0])

    def test_required_strings_and_exact_integer_types(self):
        for key in ("deviceId", "segment", "address", "type"):
            for invalid in (None, "", "   ", 0, False, [], {}):
                with self.subTest(key=key, value=invalid):
                    self.assertTrue(self.errors({**self.target, key: invalid}))
        for invalid in (None, 0, -1, True, 1.0, "1", [], {}):
            self.assertTrue(self.errors({**self.target, "length": invalid}))
        for invalid in (None, -2, True, 0.0, "-1", [], {}):
            self.assertTrue(self.errors({**self.target, "bitStart": invalid}))
        self.assertEqual(self.errors({**self.target, "bitStart": 0}), [])

    def test_other_action_target_contracts_are_not_device_addresses(self):
        value = props("status_label")
        value["interactions"]["events"][0]["steps"][0]["actionType"] = "control.update"
        errors = []
        HMI.validate_variable_write_targets(value, "home.tui/button", errors)
        self.assertEqual(errors, [])

    def test_deep_check_rejects_missing_write_target_without_rewriting_source(self):
        with tempfile.TemporaryDirectory(prefix="hmi-write-target-") as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(HMI.SKILL / "assets" / "starter", project)
            page_path = project / "pages" / "home.tui"
            page = HMI.read_json(page_path)
            page["widgets"].append({"widgetId": "save", "widgetType": "button",
                "displayName": "Save", "x": 48, "y": 240, "z": 2,
                "width": 200, "height": 48,
                "props": props({"recipeId": "batch_recipe", "fieldName": "temperature"})})
            page_path.write_text(json.dumps(page), encoding="utf-8")
            before = page_path.read_bytes()
            report = HMI.check(project / "project.tnp", deep=True)
            self.assertFalse(report["success"])
            self.assertTrue(any("parameters.target.deviceId" in error for error in report["errors"]))
            self.assertEqual(page_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
