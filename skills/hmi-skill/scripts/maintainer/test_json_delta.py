"""Standard-library regression tests for scripts/json_delta.py."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "json_delta.py"
SPEC = importlib.util.spec_from_file_location("hmi_json_delta", SCRIPT_PATH)
JSON_DELTA = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(JSON_DELTA)


class JsonDeltaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "project.tnp"
        self.document = {
            "schemaVersion": 1,
            "projectId": "project-fixed",
            "settings": {
                "site": {
                    "oldToggle": "0",
                    "keepUnknown": {"nested": [1, {"x": False}]},
                },
            },
            "events": {"events": [{"message": "level over 31", "unknownField": {"x": 7}}]},
            "literal.key": {"a.b": ["zero", "one"]},
            "widgetIds": ["widget-fixed"],
            "unknownRoot": {"array": [{"unrecognized": "preserved"}]},
        }
        self.write_document()

    def write_document(self):
        self.target.write_text(json.dumps(self.document, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")

    def expected_hash(self) -> str:
        return hashlib.sha256(self.target.read_bytes()).hexdigest()

    def load_target(self):
        return json.loads(self.target.read_text(encoding="utf-8"))

    def replace(self, path, old_value, new_value):
        return {"op": "replace", "pathComponents": path,
                "oldValue": old_value, "newValue": new_value}

    def add(self, path, new_value):
        return {"op": "add", "pathComponents": path,
                "oldValue": {"$absent": True}, "newValue": new_value}

    def test_replace_add_preserve_unknown_fields(self):
        result = JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
            self.replace(["events", "events", 0, "message"],
                         "level over 31", "level over 36"),
            self.add(["settings", "site", "enable_ice"], "0"),
        ])
        updated = self.load_target()
        self.assertEqual(result["changesApplied"], 2)
        self.assertEqual(updated["events"]["events"][0]["message"], "level over 36")
        self.assertEqual(updated["settings"]["site"]["enable_ice"], "0")
        self.assertEqual(updated["settings"]["site"]["keepUnknown"],
                         self.document["settings"]["site"]["keepUnknown"])
        self.assertEqual(updated["events"]["events"][0]["unknownField"], {"x": 7})
        self.assertEqual(updated["unknownRoot"], self.document["unknownRoot"])

    def test_command_line_requires_hash_and_applies_external_plan(self):
        plan = self.root / "delta.json"
        plan.write_text(json.dumps({"changes": [
            self.replace(["events", "events", 0, "message"],
                         "level over 31", "level over 36"),
        ]}), encoding="utf-8")
        command = [
            sys.executable,
            str(SCRIPT_PATH),
            str(self.target),
            "--expected-sha256", self.expected_hash(),
            "--changes-file", str(plan),
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["changesApplied"], 1)
        self.assertEqual(self.load_target()["events"]["events"][0]["message"], "level over 36")

        missing_hash = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(self.target), "--changes-file", str(plan)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(missing_hash.returncode, 2)
        self.assertIn("--expected-sha256", missing_hash.stderr)

    def test_dotted_keys_are_literal_and_array_indexes_are_integers(self):
        JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
            self.replace(["literal.key", "a.b", 1], "one", "updated"),
        ])
        updated = self.load_target()
        self.assertEqual(updated["literal.key"]["a.b"], ["zero", "updated"])
        self.assertEqual(updated["literal.key"], self.document["literal.key"] | {"a.b": ["zero", "updated"]})

    def test_string_and_boolean_array_indexes_are_rejected_without_writing(self):
        original = self.target.read_bytes()
        for index in ("1", True):
            with self.subTest(index=index), self.assertRaises(JSON_DELTA.DeltaError):
                JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
                    self.replace(["literal.key", "a.b", index], "one", "updated"),
                ])
            self.assertEqual(self.target.read_bytes(), original)

    def test_hash_mismatch_is_rejected_without_writing(self):
        original = self.target.read_bytes()
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "SHA-256 changed since it was read"):
            JSON_DELTA.apply_delta(self.target, "0" * 64, [
                self.replace(["settings", "site", "oldToggle"], "0", "1"),
            ])
        self.assertEqual(self.target.read_bytes(), original)

    def test_second_hash_check_prevents_replace_after_concurrent_change(self):
        original = self.target.read_bytes()
        with patch.object(JSON_DELTA, "_sha256_file", return_value="f" * 64):
            with self.assertRaisesRegex(JSON_DELTA.DeltaError, "changed before atomic save"):
                JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
                    self.replace(["settings", "site", "oldToggle"], "0", "1"),
                ])
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(list(self.root.glob(f".{self.target.name}.json-delta-*.tmp")), [])

    def test_stale_old_value_and_conflicting_paths_are_rejected_atomically(self):
        original = self.target.read_bytes()
        stale = self.replace(["settings", "site", "oldToggle"], "1", "2")
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "oldValue precondition"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
                self.replace(["events", "events", 0, "message"],
                             "level over 31", "changed"),
                stale,
            ])
        self.assertEqual(self.target.read_bytes(), original)

        same_path = [
            self.replace(["settings", "site", "oldToggle"], "0", "1"),
            self.replace(["settings", "site", "oldToggle"], "0", "2"),
        ]
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "conflicts"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), same_path)
        self.assertEqual(self.target.read_bytes(), original)

        parent_child_paths = [
            self.replace(["settings", "site", "oldToggle"], "0", "1"),
            self.replace(["settings", "site", "oldToggle", "child"], "x", "y"),
        ]
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "conflicts"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), parent_child_paths)
        self.assertEqual(self.target.read_bytes(), original)

    def test_add_refuses_an_existing_key_even_with_absent_precondition(self):
        original = self.target.read_bytes()
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "add target already exists"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
                self.add(["settings", "site", "oldToggle"], "1"),
            ])
        self.assertEqual(self.target.read_bytes(), original)

        malformed_absence = self.add(["settings", "site", "new_flag"], "0")
        malformed_absence["oldValue"] = {"$absent": 1}
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "requires oldValue"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [malformed_absence])
        self.assertEqual(self.target.read_bytes(), original)

    def test_old_value_comparison_is_type_strict(self):
        self.document["settings"]["site"]["numeric"] = 1
        self.write_document()
        original = self.target.read_bytes()
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "oldValue precondition"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [
                self.replace(["settings", "site", "numeric"], True, 2),
            ])
        self.assertEqual(self.target.read_bytes(), original)

    def test_identifier_delete_subtree_and_array_add_are_refused(self):
        original = self.target.read_bytes()
        unsafe_changes = (
            self.replace(["projectId"], "project-fixed", "other"),
            self.replace(["widgetIds", 0], "widget-fixed", "widget-other"),
            self.replace(["ui_code"], "home", "manual"),
            {"op": "delete", "pathComponents": ["settings", "site", "oldToggle"],
             "oldValue": "0", "newValue": None},
            self.replace(["settings", "site", "oldToggle"], "0", {"nested": True}),
            self.add(["literal.key", "a.b", 1], "inserted"),
        )
        for change in unsafe_changes:
            with self.subTest(change=change), self.assertRaises(JSON_DELTA.DeltaError):
                JSON_DELTA.apply_delta(self.target, self.expected_hash(), [change])
            self.assertEqual(self.target.read_bytes(), original)

    def test_non_native_or_skill_internal_target_is_refused(self):
        other = self.root / "project.xui"
        other.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "native .tnp"):
            JSON_DELTA.apply_delta(other, self.expected_hash(), [self.add(["key"], "value")])

        skill_root = self.root / "skill"
        skill_root.mkdir()
        skill_target = skill_root / "project.json"
        skill_target.write_text("{}", encoding="utf-8")
        with patch.object(JSON_DELTA, "SKILL_ROOT", skill_root):
            with self.assertRaisesRegex(JSON_DELTA.DeltaError, "outside the HMI skill"):
                JSON_DELTA.apply_delta(skill_target, self.expected_hash(), [self.add(["key"], "value")])

    def test_lua_uses_one_original_snapshot_and_preserves_encoding(self):
        self.target = self.root / "home.lua"
        self.target.with_suffix(".tui").write_bytes(b'{"ui_code":"home"}')
        original = "-- 中文\r\nlocal a = 1\r\nlocal b = 2\r\n"
        self.target.write_bytes(original.encode("utf-8-sig"))
        before = self.expected_hash()
        changes = [{"op": "replaceText", "oldText": "local a = 1\n", "newText": "local b = 2\n"},
                   {"op": "replaceText", "oldText": "local b = 2", "newText": "local a = 3"}]
        result = JSON_DELTA.apply_delta(self.target, before, changes)
        self.assertEqual(self.target.read_bytes(), "-- 中文\r\nlocal b = 2\r\nlocal a = 3\r\n".encode("utf-8-sig"))
        self.assertEqual(result["sha256After"], self.expected_hash())
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "changed since"):
            JSON_DELTA.apply_delta(self.target, before, changes)

    def test_lua_refuses_non_unique_overlapping_or_unpaired_targets(self):
        self.target = self.root / "home.lua"
        original = b"local a = 1\nlocal b = 2\n"
        self.target.write_bytes(original)
        def edit(old):
            return {"op": "replaceText", "oldText": old, "newText": "value"}
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "paired page"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [edit("a")])
        self.target.with_suffix(".tui").write_bytes(b'{"ui_code":"home"}')
        for changes in ([edit("local")], [edit("no such text")], [edit("local a"), edit("a = 1")],
                        [edit("")], [edit("local a"), edit("local a")], [self.add(["a"], 5)]):
            with self.subTest(changes=changes), self.assertRaises(JSON_DELTA.DeltaError):
                JSON_DELTA.apply_delta(self.target, self.expected_hash(), changes)
            self.assertEqual(self.target.read_bytes(), original)
        self.target.write_bytes(b"print(1)\r\nprint(2)\n")
        with self.assertRaisesRegex(JSON_DELTA.DeltaError, "mixed"):
            JSON_DELTA.apply_delta(self.target, self.expected_hash(), [edit("print(1)")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
