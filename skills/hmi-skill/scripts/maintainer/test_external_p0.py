"""Small real file/SQLite helper tests. No model, designer or case generation."""
import copy
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import authoring_context
import picture_db
import session_profile
import page_builder
import hmi


class ExternalP0Test(unittest.TestCase):
    def test_manifest_selection_never_prefers_project_tnp_in_a_shared_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "workspace"
            shutil.copytree(SKILL / "assets/starter", root)
            entry, other = root / "project.tnp", root / "Other.TnP"
            def cli(command, target, *extra):
                process = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SKILL / "scripts/hmi.py"),
                                          command, str(target), *map(str, extra)], cwd=root / "pages",
                                         capture_output=True, encoding="utf-8", timeout=20)
                self.assertEqual(process.stderr, "")
                return json.loads(process.stdout)
            initial = cli("inspect", "..")
            self.assertTrue(initial["success"])
            other.write_bytes(entry.read_bytes())
            for command in ("inspect", "check", "verify"):
                # A nonexistent executable makes even an unexpected fall-through offline.
                extra = ("--designer", root / "missing.exe", "--output", root / "unused") if command == "verify" else ()
                result = cli(command, "..", *extra)
                self.assertFalse(result["success"])
                self.assertIn("exactly one .tnp", result["error"])
            self.assertEqual(cli("inspect", entry)["manifest"], initial["manifest"])
            self.assertTrue(cli("check", other)["success"])
            self.assertNotEqual(cli("inspect", other)["manifest"]["projectKey"], initial["manifest"]["projectKey"])
            entry.unlink()
            self.assertEqual(cli("inspect", "..")["manifest"]["path"], other.name)
            self.assertTrue(cli("check", "..")["success"])

    def test_function_key_file_mode_warns_without_mutating_and_respects_trigger(self):
        props = {"functionKey": {"actionType": "executeScript",
                 "executeScript": {"functionName": "increase_total"}},
                 "future": [1, "1", False]}
        original = copy.deepcopy(props)
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("source-file build does not migrate", warnings[0])
        self.assertEqual(props, original)
        event = {"id": "add_click", "enabled": True,
                 "trigger": {"type": "click", "parameters": {}},
                 "steps": [{"id": "add_call", "actionType": "script.execute",
                            "parameters": {"code": "increase_total()"}}]}
        props["interactions"] = {"schemaVersion": 2, "events": [event]}
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(warnings, [])
        event["enabled"] = False
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(len(warnings), 1)
        event["enabled"] = True
        props["functionKey"]["releaseOnUp"] = True
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(len(warnings), 1)
        event["trigger"]["type"] = "release"
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(warnings, [])
        props["functionKey"]["executeScript"]["functionName"] = ""
        warnings = []
        hmi.validate_function_key_script_props(props, "home/fk_add", warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("functionName", warnings[0])
        warnings = []
        hmi.validate_function_key_script_props(
            {"functionKey": {"actionType": "window"}}, "home/fk_open", warnings)
        self.assertEqual(warnings, [])

    def test_combo_range_alias_is_reported_without_rewriting_saved_data(self):
        props = {"comboButton": {"indicator": {"mode": "word", "stateMode": "range",
            "ranges": [{"from": 7, "to": 7, "state": 1, "future": True}]}}}
        original = copy.deepcopy(props)
        warnings = []
        hmi.validate_combo_indicator_props(props, "switches/combo1", warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("min/max/stateIndex", warnings[0])
        self.assertEqual(props, original)
        props["comboButton"]["indicator"]["ranges"] = [{"min": 7, "max": 7, "stateIndex": 1, "future": True}]
        warnings = []
        hmi.validate_combo_indicator_props(props, "switches/combo1", warnings)
        self.assertEqual(warnings, [])

    def test_context_cli_errors_are_structured_and_do_not_infer_a_task(self):
        for args in (("query", "--types", "label"), ("--tasks", "label")):
            result = subprocess.run([sys.executable, "-X", "utf8", "-B",
                str(SKILL / "scripts/authoring_context.py"), *args],
                capture_output=True, encoding="utf-8", timeout=15)
            self.assertNotEqual(result.returncode, 0)
            data = json.loads(result.stdout)
            self.assertFalse(data["success"])
            self.assertTrue(data["error"])
            self.assertEqual(data["example"], authoring_context.CLI_EXAMPLE)
            self.assertNotIn("controls", data)  # No inferred lookup or file write.
            self.assertEqual(result.stderr, "")

    def test_literal_algorithm_suffix_warns_without_rewriting_real_object(self):
        props = {"write.algorithm": {"type": "setOn", "config": {"future": [1, True]}},
                 "write.algorithm.type": "toggle", "future": {"untouched": True}}
        original = copy.deepcopy(props)
        warnings = []
        hmi.validate_write_algorithm_props(props, "home/bit1", warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("home/bit1", warnings[0])
        self.assertIn("not consumed", warnings[0])
        self.assertEqual(props, original)
        valid = {"write.algorithm": {"type": "toggle", "config": {"future": [1, True]}}}
        warnings = []
        hmi.validate_write_algorithm_props(valid, "home/bit1", warnings)
        self.assertEqual(warnings, [])

    def page(self, root):
        page = {"ui_code": "home", "pageWidth": 800, "pageHeight": 480,
                "future": {"untouched": [1, "2", True]},
                "bindings": [{"controlId": "read1", "opaque": True}], "widgets": []}
        for n in range(1, 9):
            page["widgets"].append({"widgetId": f"read{n}", "widgetType": "edit",
                "x": n, "y": n, "z": 0, "width": 100, "height": 30,
                "readOnly": True, "visible": True, "enabled": True,
                "props": {"readDevice": {"deviceId": "0", "address": str(n), "enabled": True},
                          "future": [False, "keep"], "formatConfig": {"futureFlag": True}}})
        page["widgets"].append({"widgetId": "unrelated", "widgetType": "label", "x": 0,
            "y": 0, "z": 0, "width": 50, "height": 20, "props": {"text": "x" * 90000}})
        target = root / "home.tui"
        target.write_text(json.dumps(page), encoding="utf-8")
        target.with_suffix(".lua").write_bytes(b"-- preserve script\n")
        return target, page

    def run_page(self, target, *args, payload=None):
        return subprocess.run([sys.executable, "-X", "utf8", "-B",
            str(SKILL / "scripts/page_builder.py"), *args, "--page", str(target)],
            input=payload, capture_output=True, encoding="utf-8", timeout=15)

    def test_eight_formats_are_one_atomic_update_and_unknown_data_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            target, original = self.page(Path(folder))
            ids = [f"read{n}" for n in range(1, 9)]
            result = self.run_page(target, "inspect", "--ids", *ids, "--properties", "formatConfig", "missing")
            self.assertEqual(result.returncode, 0, result.stdout)
            inspected = json.loads(result.stdout)
            self.assertLess(len(result.stdout.encode()), 6000)
            self.assertEqual(inspected["sha256"], hashlib.sha256(target.read_bytes()).hexdigest())
            self.assertFalse(inspected["widgets"][0]["properties"][1]["exists"])
            config = {"type": "float", "precision": 2, "decimalPlaces": 2, "dataFormat": "real32"}
            delta = {"changes": [{"id": wid, "props": {"formatConfig": config}} for wid in ids]}
            result = self.run_page(target, "update", "--spec", "-", "--expected-sha256", inspected["sha256"], payload=json.dumps(delta))
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(json.loads(result.stdout)["changesApplied"], 8)
            expected = copy.deepcopy(original)
            for widget in expected["widgets"][:8]:
                widget["props"]["formatConfig"].update(config)
            self.assertEqual(json.loads(target.read_text()), expected)
            self.assertEqual(target.with_suffix(".lua").read_bytes(), b"-- preserve script\n")
            self.assertFalse(list(target.parent.glob(".hmi-page-*.tmp")))

    def test_missing_target_stale_hash_and_duplicate_batch_never_partially_write(self):
        with tempfile.TemporaryDirectory() as folder:
            target, _ = self.page(Path(folder))
            raw = target.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            for changes, pin in (([{"id": "read1", "props": {"value": 2}}, {"id": "missing", "props": {"value": 3}}], digest),
                                 ([{"id": "read1", "props": {"value": 2}}], "0" * 64),
                                 ([{"id": "read1", "props": {"value": 2}}, {"id": "read1", "props": {"value": 3}}], digest)):
                result = self.run_page(target, "update", "--spec", "-", "--expected-sha256", pin, payload=json.dumps({"changes": changes}))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(target.read_bytes(), raw)

    def test_concurrent_save_is_preserved_after_temporary_file_flush(self):
        with tempfile.TemporaryDirectory() as folder:
            target, original = self.page(Path(folder))
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            concurrent = copy.deepcopy(original)
            concurrent["userConcurrentField"] = True
            def save_from_other_author(_fd):
                target.write_text(json.dumps(concurrent), encoding="utf-8")
            argv = ["page_builder.py", "update", "--page", str(target), "--spec", "-", "--expected-sha256", digest]
            import io
            with patch.object(sys, "argv", argv), patch.object(sys, "stdin", io.StringIO('{"changes":[{"id":"read1","props":{"value":2}}]}')), patch.object(page_builder.os, "fsync", side_effect=save_from_other_author):
                with self.assertRaisesRegex(ValueError, "changed before atomic save"):
                    page_builder.main()
            self.assertEqual(json.loads(target.read_text()), concurrent)
            self.assertFalse(list(target.parent.glob(".hmi-page-*.tmp")))

    def test_compact_context_omits_document_bodies_and_unrequested_defaults(self):
        full = authoring_context.build(["modify-control"], ["edit"])
        small = authoring_context.build(["modify-control"], ["edit"], detail="compact", properties=["decimalPlaces"])
        self.assertTrue(small["success"])
        self.assertEqual([d["path"] for d in small["documents"]], [d["path"] for d in full["documents"]])
        self.assertTrue(all("content" not in d for d in small["documents"]))
        control = small["controls"]["data"]["results"][0]
        self.assertNotIn("defaults", control)
        self.assertTrue(control["fields"])
        self.assertTrue(all(f["pathComponents"][-1] == "decimalPlaces" for f in control["fields"]))
        self.assertLess(len(json.dumps(small)), len(json.dumps(full)))

    def test_compact_controls_full_query_is_one_batch_and_preserves_typed_defaults(self):
        kinds = ["pro_h", "pro_v", "circular-progress-indicator"]
        compact = authoring_context.build(["add-control"], kinds, detail="compact", properties=["value"])
        data = compact["controls"]["data"]
        expected = "python scripts/catalog.py controls show-many " + " ".join(kinds)
        self.assertEqual(data["fullQueryBatch"], expected)
        self.assertEqual([item["requestedType"] for item in data["results"]], kinds)
        self.assertTrue(all(item["fields"] and "defaults" not in item for item in data["results"]))
        # Execute the recommended command once, not three per-control queries.
        actual = subprocess.run([sys.executable, "-X", "utf8", "-B",
            str(SKILL / "scripts/catalog.py"), "controls", "show-many", *kinds],
            capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        records = json.loads(actual.stdout)["results"]
        self.assertEqual([item["requestedType"] for item in records], kinds)
        for record in records:
            props = record["defaults"]["defaultProperties"]
            self.assertIsInstance(props["value"], (int, float))
            self.assertIsInstance(props["readDevice"]["enabled"], bool)

    def test_new_page_size_aliases_reject_without_files_and_update_preserves_old_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "gauge_lab.tui"
            for aliases in ({"width": 1280}, {"height": 800}, {"width": 1280, "height": 800}):
                spec = {"page": {"ui_code": "gauge_lab", **aliases}, "widgets": []}
                failed = self.run_page(target, "create", "--spec", "-", payload=json.dumps(spec))
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("page.pageWidth/page.pageHeight", json.loads(failed.stdout)["error"])
                self.assertFalse(target.exists())
                self.assertFalse(target.with_suffix(".lua").exists())
            valid = {"page": {"ui_code": "gauge_lab", "pageWidth": 1280, "pageHeight": 800,
                              "future": {"width": 7, "enabled": True}}, "widgets": []}
            created = self.run_page(target, "create", "--spec", "-", payload=json.dumps(valid))
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            page = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual((page["pageWidth"], page["pageHeight"]), (1280, 800))
            self.assertEqual(page["future"], valid["page"]["future"])
            page.update(width=999, height=111)  # Existing opaque metadata is not deleted.
            target.write_text(json.dumps(page), encoding="utf-8")
            lua_before = target.with_suffix(".lua").read_bytes()
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            updated = self.run_page(target, "update", "--expected-sha256", digest,
                                    "--spec", "-", payload=json.dumps({"page": {"backgroundColor": "#F1F5F9"}}))
            self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)
            after = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual((after["width"], after["height"]), (999, 111))
            self.assertEqual(after["future"], page["future"])
            self.assertEqual(target.with_suffix(".lua").read_bytes(), lua_before)

    def test_camelcase_page_code_error_is_actionable_and_creates_no_page_or_lua(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "progress_lab.tui"
            spec = {"page": {"uiCode": "progress_lab"}, "widgets": []}
            failed = self.run_page(target, "create", "--spec", "-", payload=json.dumps(spec))
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("page.ui_code", json.loads(failed.stdout)["error"])
            self.assertFalse(target.exists())
            self.assertFalse(target.with_suffix(".lua").exists())
            spec["page"] = {"ui_code": "progress_lab", "futureCustomField": {"preserve": True}}
            passed = self.run_page(target, "create", "--spec", "-", payload=json.dumps(spec))
            self.assertEqual(passed.returncode, 0, passed.stdout)
            saved = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(saved["ui_code"], "progress_lab")
            self.assertEqual(saved["futureCustomField"], {"preserve": True})
            self.assertTrue(target.with_suffix(".lua").exists())

    def test_gallery_query_requires_live_native_tool_without_snapshot_fallback(self):
        import picture_lookup
        with patch.object(picture_lookup, "native_helper_path", return_value=None):
            with self.assertRaisesRegex(ValueError, "snapshot fallback"):
                picture_lookup.Lookup().search("pump")

    def test_live_database_proxy_keeps_explicit_database_target(self):
        from picture_lookup import Lookup
        with patch.object(Lookup, "_canonical_native", return_value=[]) as call:
            result = picture_db.query(Path("selected.db"), [{"shortFileName": "original.svg"}])
        call.assert_called_once_with([{"shortFileName": "original.svg"}])
        self.assertEqual(result["results"], [])


    def test_timing_profile_uses_metadata_and_does_not_double_count_overlapping_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "opencode.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("CREATE TABLE message(id TEXT,session_id TEXT,time_created INT,data TEXT); CREATE TABLE part(session_id TEXT,time_created INT,data TEXT);")
                db.execute("INSERT INTO message VALUES(?,?,?,?)", ("u1", "s1", 1000, json.dumps({"role":"user", "text":"PRIVATE_NOT_EXPORTED"})))
                db.execute("INSERT INTO message VALUES(?,?,?,?)", ("a1", "s1", 1100, json.dumps({"role":"assistant", "finish":"stop", "time":{"completed":2000}, "tokens":{"input":70000}, "text":"PRIVATE_NOT_EXPORTED"})))
                for start, end in ((1200, 1400), (1300, 1500)):
                    db.execute("INSERT INTO part VALUES(?,?,?)", ("s1", start, json.dumps({"type":"tool","tool":"edit","state":{"status":"completed","time":{"start":start,"end":end},"input":{"secret":"PRIVATE_NOT_EXPORTED"}}})))
                db.commit()
            result = session_profile.profile(path, "s1", "u1")
            self.assertEqual(result["observedElapsedMs"], 1000)
            self.assertEqual(result["toolAndPermissionWallMs"], 300)
            self.assertEqual(result["modelSchedulingAndAppRemainderMs"], 700)
            self.assertIsNone(result["firstTokenMs"])
            self.assertNotIn("PRIVATE_NOT_EXPORTED", json.dumps(result))
            with self.assertRaises(ValueError):
                session_profile.profile(path, "other", "u1")
            for data in ({"role":"assistant", "finish":"stop", "time":{"completed":3000}, "summary":True},
                         {"role":"assistant", "finish":"stop", "time":{"completed":3000}, "error":{"name":"APIError"}}):
                with closing(sqlite3.connect(path)) as db:
                    db.execute("DELETE FROM message WHERE id='a2'")
                    db.execute("INSERT INTO message VALUES(?,?,?,?)", ("a2", "s1", 2100, json.dumps(data)))
                    db.commit()
                self.assertFalse(session_profile.profile(path, "s1", "u1")["terminalMessageSeen"])

if __name__ == "__main__":
    unittest.main()
