"""Regression tests for full, guarded control-catalog output."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[2]
CATALOG = SKILL / "scripts" / "catalog.py"


def run_show_many(output_path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(CATALOG),
            "controls",
            "show-many",
            "label",
            "pipe",
            "--output",
            str(output_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def run_settings_search(query: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(CATALOG), "settings", "search", query],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class CatalogOutputTests(unittest.TestCase):
    def test_specific_multiline_search_does_not_expand_nested_generic_text(self):
        for query in ("多行文本框", "多行输入框", "多行编辑框", "多行文本",
                      "multiline text input", "MULTI-LINE TEXT BOX"):
            with self.subTest(query=query):
                result = subprocess.run(
                    [sys.executable, "-B", str(CATALOG), "controls", "search", query],
                    capture_output=True, text=True, encoding="utf-8", check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual({entry["requestedType"] for entry in payload["results"]}, {"mult_edit"})
                self.assertNotIn("label", payload["interpretedTerms"])
                self.assertNotIn("edit", payload["interpretedTerms"])

    def test_multiline_search_preserves_separate_requested_control_phrases(self):
        for query, expected in (("多行文本框和按钮", {"mult_edit", "button"}),
                                ("多行文本框和文本", {"mult_edit", "label", "edit"}),
                                ("文本", {"label", "edit"})):
            with self.subTest(query=query):
                result = subprocess.run(
                    [sys.executable, "-B", str(CATALOG), "controls", "search", query],
                    capture_output=True, text=True, encoding="utf-8", check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertTrue(expected <= {entry["requestedType"] for entry in payload["results"]})

    def test_property_miss_routes_to_semantics_without_inventing_a_default(self):
        for query in ("lazyLoadPages", "unknownPharmaProperty"):
            with self.subTest(query=query):
                result = subprocess.run(
                    [sys.executable, "-B", str(CATALOG), "controls", "show", "tab", "--property", query],
                    capture_output=True, text=True, encoding="utf-8", check=False)
                payload = json.loads(result.stdout)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(payload["success"])
                self.assertEqual(payload["fields"], [])
                self.assertEqual(payload["lookupStatus"], "not-in-default-snapshot")
                self.assertEqual(payload["supportConclusion"], "undetermined")
                self.assertEqual(payload["nextRead"], "references/pages/property-page-containers.md")
                self.assertTrue((SKILL / payload["nextRead"]).is_file())
                self.assertNotIn("defaults", payload)
        matched = subprocess.run(
            [sys.executable, "-B", str(CATALOG), "controls", "show", "tab", "--property", "showTabBar"],
            capture_output=True, text=True, encoding="utf-8", check=False)
        payload = json.loads(matched.stdout)
        self.assertEqual(matched.returncode, 0)
        self.assertEqual(len(payload["fields"]), 1)
        self.assertIs(payload["fields"][0]["default"], True)
        self.assertNotIn("lookupStatus", payload)

    def test_unknown_control_error_is_specific_and_does_not_write_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'must-not-exist.json'
            result = subprocess.run([sys.executable, '-B', str(CATALOG), 'controls', 'show-many',
                                     'label', 'table', '--output', str(output)],
                                    capture_output=True, text=True, encoding='utf-8', check=False)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            summary = json.loads(result.stdout)
            self.assertEqual(summary['queryErrors'][0]['requestedType'], 'table')
            self.assertEqual(summary['queryErrors'][0]['suggestedControlType'], 'grid')

    def test_chinese_settings_aliases_match_only_their_canonical_entries(self):
        expected = {
            "数据存储": {"data_storage_enabled", "data_storage_commit_seconds"},
            "存储目录": {"data_save_directory"},
            "保留策略": {"data_retention_days"},
        }
        for query, expected_names in expected.items():
            with self.subTest(query=query):
                result = run_settings_search(query)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                payload = json.loads(result.stdout)
                self.assertTrue(payload["success"])
                self.assertEqual(payload["query"], query)
                self.assertEqual(
                    {entry["setName"] for entry in payload["results"]},
                    expected_names,
                )

        broad_query = run_settings_search("数据")
        self.assertEqual(broad_query.returncode, 1, broad_query.stderr + broad_query.stdout)
        payload = json.loads(broad_query.stdout)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["count"], 0)

    def test_output_is_full_utf8_json_and_stdout_is_short_path_hash(self):
        with tempfile.TemporaryDirectory(prefix="hmi catalog output ") as directory:
            output = Path(directory) / "full-controls.json"
            result = run_show_many(output)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["count"], 2)
            self.assertEqual(summary["output"], str(output.resolve()))
            self.assertNotIn("results", summary)

            raw = output.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(summary["sha256"], hashlib.sha256(raw).hexdigest())
            document = json.loads(raw.decode("utf-8"))
            self.assertTrue(document["success"])
            self.assertEqual(len(document["results"]), 2)
            for entry in document["results"]:
                self.assertEqual(entry["exitCode"], 0)
                self.assertIsInstance(entry["fields"], dict)
                self.assertGreater(len(entry["fields"]["fields"]), 0)

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory(prefix="hmi catalog output ") as directory:
            output = Path(directory) / "full-controls.json"
            original = b"owned prior file\n"
            output.write_bytes(original)
            result = run_show_many(output)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already exists", result.stdout + result.stderr)
            self.assertEqual(output.read_bytes(), original)

    def test_output_inside_read_only_skill_is_refused(self):
        output = SKILL / "must-not-be-created-by-catalog-test.json"
        self.assertFalse(output.exists())
        result = run_show_many(output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("outside the read-only HMI skill", result.stdout + result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
