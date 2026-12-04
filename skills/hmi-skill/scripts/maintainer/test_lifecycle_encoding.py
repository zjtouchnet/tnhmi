"""Native-compatible lifecycle encoding guards; no Lua/native execution."""
import base64
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "hmi.py"
SPEC = importlib.util.spec_from_file_location("hmi_lifecycle_check", SCRIPT)
HMI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HMI)


class LifecycleEncodingTest(unittest.TestCase):
    def test_inactive_entry_warning_is_advisory_and_does_not_enable_code(self):
        encoded = base64.b64encode(b"actual_callback()").decode("ascii")
        for field, flag in (("initScriptBase64", "enable_init_script"),
                            ("closeScriptBase64", "enable_end_script"),
                            ("userTimerScriptBase64", "enable_user_timer")):
            for enabled in (None, False, True):
                value = {field: encoded, "futureMetadata": {"keep": [1, True]}}
                if enabled is not None:
                    value[flag] = enabled
                before = copy.deepcopy(value)
                warnings = []
                HMI.warn_inactive_lifecycle(value, "new.tui", warnings)
                self.assertEqual(value, before)
                self.assertEqual(len(warnings), 0 if enabled is True else 1)
                if warnings:
                    self.assertIn(field, warnings[0])
                    self.assertIn(flag, warnings[0])
        for value in (None, {}, {"initScriptBase64": ""}, {"initScriptBase64": "***"},
                      {"initScriptBase64": base64.b64encode(b" \n").decode("ascii")}):
            warnings = []
            HMI.warn_inactive_lifecycle(value, "new.tui", warnings)
            self.assertEqual(warnings, [])

    def test_deep_check_warns_without_rejecting_or_rewriting_disabled_script(self):
        with tempfile.TemporaryDirectory(prefix="hmi-lifecycle-warning-") as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(HMI.SKILL / "assets" / "starter", project)
            path = project / "pages/home.tui"
            page = HMI.read_json(path)
            page["lifecycle"] = {"initScriptBase64": base64.b64encode(b"return true").decode("ascii")}
            path.write_text(json.dumps(page), encoding="utf-8")
            before = path.read_bytes()
            result = HMI.check(project / "project.tnp", deep=True)
            self.assertTrue(result["success"], result["errors"])
            self.assertTrue(any("enable_init_script is not true" in item for item in result["warnings"]))
            self.assertEqual(path.read_bytes(), before)

    def test_helper_input_cannot_be_saved_as_native_page_but_unknown_fields_remain_valid(self):
        with tempfile.TemporaryDirectory(prefix="hmi-lifecycle-helper-") as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(HMI.SKILL / "assets" / "starter", project)
            path = project / "pages/home.tui"
            page = HMI.read_json(path)
            page["lifecycleScripts"] = {"init": "return true"}
            page["enable_init_script"] = True
            page["futureMetadata"] = {"keep": [1, "2", True]}
            path.write_text(json.dumps(page), encoding="utf-8")
            before = path.read_bytes()
            result = HMI.check(project / "project.tnp", deep=True)
            self.assertFalse(result["success"])
            self.assertTrue(any("lifecycleScripts is page_builder input" in e for e in result["errors"]))
            self.assertEqual(path.read_bytes(), before)
            del page["lifecycleScripts"]
            del page["enable_init_script"]
            page["lifecycle"] = {"enable_init_script": True,
                "initScriptBase64": base64.b64encode(b"return true").decode("ascii")}
            path.write_text(json.dumps(page), encoding="utf-8")
            before = path.read_bytes()
            result = HMI.check(project / "project.tnp", deep=True)
            self.assertTrue(result["success"], result["errors"])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(HMI.read_json(path)["futureMetadata"], {"keep": [1, "2", True]})

    def errors(self, value):
        before = copy.deepcopy(value)
        errors = []
        HMI.validate_page_lifecycle(value, "home.tui", errors)
        self.assertEqual(value, before)
        return errors

    def test_canonical_utf8_empty_fields_and_native_outer_trim(self):
        for script in ("continuity_init()", "continuity_tick()", "ui:set('status', '中文')"):
            encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
            self.assertEqual(self.errors({"initScriptBase64": encoded}), [])
            self.assertEqual(self.errors({"initScriptBase64": " \n" + encoded + "\n "}), [])
        self.assertEqual(self.errors({"initScriptBase64": "", "closeScriptBase64": " ",
                                     "userTimerScriptBase64": "", "futureMetadata": {"x": 1}}), [])

    def test_observed_invalid_utf8_is_rejected_even_when_disabled(self):
        for key, encoded in (("initScriptBase64", "Y29udGLudWl0eV9pbml0KCk="),
                             ("userTimerScriptBase64", "Y29udGLudWl0eV90aWNrKCk=")):
            errors = self.errors({key: encoded, "enable_init_script": False})
            self.assertEqual(len(errors), 1)
            self.assertIn(key, errors[0])
            self.assertIn("UTF-8", errors[0])

    def test_malformed_noncanonical_and_wrong_json_types(self):
        for value in ("***", "Zg", "Zh==", "Zg=", "Zg==\nZg==", "你好", 1, [], {}):
            with self.subTest(value=value):
                self.assertTrue(self.errors({"closeScriptBase64": value}))

    def test_native_absent_and_nonobject_compatibility_does_not_rewrite(self):
        for value in (None, [], "plain script", False, 0):
            self.assertEqual(self.errors(value), [])
        self.assertEqual(self.errors({"initScriptBase64": None}), [])

    def test_valid_encoding_does_not_claim_symbol_or_lua_syntax_validity(self):
        encoded = base64.b64encode(b"missing_function(").decode("ascii")
        self.assertEqual(self.errors({"initScriptBase64": encoded}), [])

    def test_deep_check_catches_observed_payload_without_source_rewrite(self):
        with tempfile.TemporaryDirectory(prefix="hmi-lifecycle-encoding-") as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(HMI.SKILL / "assets" / "starter", project)
            path = project / "pages/home.tui"
            page = HMI.read_json(path)
            page["lifecycle"] = {"enable_init_script": True,
                                 "initScriptBase64": "Y29udGLudWl0eV9pbml0KCk="}
            path.write_text(json.dumps(page), encoding="utf-8")
            before = path.read_bytes()
            result = HMI.check(project / "project.tnp", deep=True)
            self.assertFalse(result["success"])
            self.assertTrue(any("lifecycle.initScriptBase64" in error for error in result["errors"]))
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
