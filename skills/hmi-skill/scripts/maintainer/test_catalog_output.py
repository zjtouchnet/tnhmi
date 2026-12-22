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


def run_query(*arguments):
    return subprocess.run([sys.executable, "-I", "-B", str(CATALOG), *arguments],
                          capture_output=True, check=False)


def leaves(value, path=()):
    if isinstance(value, dict) and value:
        for key, child in value.items():
            yield from leaves(child, (*path, key))
    elif isinstance(value, list) and value:
        for key, child in enumerate(value):
            yield from leaves(child, (*path, key))
    else:
        yield path, value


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
    def test_visual_examples_are_discoverable(self):
        for query, kind, path in (
            ("平面饼图", "pie-chart", "energy-share/pages/share.tui"),
            ("三维饼图", "pie3d-chart", "energy-share/pages/share.tui"),
            ("曲线", "line-chart", "process-trends-dark/pages/detail.tui"),
            ("SVG 曲线", "picture", "process-trends-dark/pages/summary.tui"),
            ("表盘", "picture", "svg-gauge-panel/README.md"),
            ("切换开关", "switch-gauge", "svg-selector/pages/flat_2.tui"),
            ("平面三档开关", "button", "svg-selector/pages/flat_3.tui"),
            ("实体四档旋钮", "picture", "svg-selector/pages/physical_4.tui"),
        ):
            with self.subTest(query=query):
                match = json.loads(run_query("controls", "search", query).stdout)["results"][0]
                self.assertEqual(match["requestedType"], kind)
                self.assertIn(path, match["authoringHint"])
                self.assertTrue((SKILL / "assets/examples" / path).is_file())
        for query in ("四位拨码开关", "指示灯"):
            matches = json.loads(run_query("controls", "search", query).stdout)["results"]
            self.assertTrue(matches)
            for match in matches:
                self.assertNotIn("svg-selector/pages/", match["authoringHint"])
                if query == "指示灯":
                    self.assertIn("只读反馈", match["authoringHint"])

    def test_readout_selection(self):
        for query, expected in (("SVG仪表盘", "picture"), ("气路压力表", "picture"),
                                ("液位容器", "picture"), ("搅拌罐", "picture"), ("料斗", "picture"),
                                ("压力", "lcd"), ("数值显示", "lcd"), ("运行状态", "bit_lamp"),
                                ("高温状态", "bit_lamp"), ("数值输入", "edit"),
                                ("BCG数码管", "numeric-indicator")):
            with self.subTest(query=query):
                payload = json.loads(run_query("controls", "search", query).stdout)
                self.assertEqual(payload["results"][0]["widgetType"], expected)

    def test_examples_use_text_lcd_and_paired_svg_read_bindings(self):
        examples = SKILL / "assets/examples"
        for path in examples.rglob("*.tui"):
            for widget in json.loads(path.read_bytes())["widgets"]:
                self.assertNotEqual(widget["widgetType"], "numeric-indicator", path)
                if widget["widgetType"] == "lcd":
                    self.assertEqual(widget["props"].get("displayStyle"), "text", path)
        page = json.loads((examples / "svg-gauge-panel/pages/overview.tui").read_bytes())
        controls = {w["widgetId"]: w for w in page["widgets"]}
        for key, address in (("pressure", "0"), ("load", "2"), ("speed", "4")):
            gauge, lcd = controls[key + "_gauge"], controls[key + "_value"]
            self.assertEqual((gauge["widgetType"], lcd["widgetType"]), ("picture", "lcd"))
            binding = gauge["props"]["readDevice"]
            self.assertEqual(binding, lcd["props"]["readDevice"])
            self.assertTrue(binding["enabled"])
            self.assertEqual((binding["deviceId"], binding["segment"], binding["address"]),
                             ("0", "LW", address))
            self.assertTrue(gauge["props"]["imageSource"].endswith(".svg"))

    def test_control_compact_by_default_and_exact_property_lookup(self):
        command = ("controls", "show", "color_button")
        compact = json.loads(run_query(*command).stdout)
        full = json.loads(run_query(*command, "--full", "--max-bytes", "0").stdout)
        self.assertEqual(compact["defaults"], full["defaults"])
        self.assertIsNone(compact["fields"])
        self.assertGreater(len(full["fields"]["fields"]), 0)
        result = json.loads(run_query(*command, "--property", "target.type").stdout)
        self.assertEqual(result["fields"][0]["pathComponents"], ["props", "target.type"])

    def test_device_section_and_exact_setting_keep_authoritative_values(self):
        command = ("devices", "show", "modbus_tcp")
        raw = json.loads(run_query(*command, "--raw", "--max-bytes", "0").stdout)
        selected = json.loads(run_query(*command, "--section", "PARAMS").stdout)
        self.assertTrue(selected["success"])
        self.assertEqual(selected["section"], "params")
        self.assertEqual(selected["rows"], raw["rawSections"]["params"])
        search = json.loads(run_query("settings", "search", "hmi_model").stdout)
        exact = json.loads(run_query("settings", "show", "hmi_model").stdout)
        self.assertEqual(search["results"][0], exact["setting"])
        self.assertTrue(exact["setting"]["options"])

    def test_actions_compact_and_exact_parameter_lookup(self):
        command = ("actions", "show", "control.update")
        compact = json.loads(run_query(*command).stdout)["results"][0]
        full = json.loads(run_query(*command, "--full", "--max-bytes", "0").stdout)["results"][0]
        self.assertEqual(compact["actionDefinition"], full["actionDefinition"])
        self.assertNotIn("parameterTypeContracts", compact)
        selected = json.loads(run_query(*command, "--parameter", "property").stdout)["results"][0]
        (parameter,) = selected["actionDefinition"]["parameters"]
        self.assertEqual(parameter["key"], "property")
        self.assertEqual(selected["parameterTypeContracts"],
                         {parameter["type"]: full["parameterTypeContracts"][parameter["type"]]})
        self.assertIn("control.update.property", selected["actionKeyRules"])
        failure = run_query(*command, "--parameter", "missing")
        self.assertEqual(failure.returncode, 1)
        self.assertFalse(json.loads(failure.stdout)["success"])

    def test_full_action_stdout_resumes_within_utf8_budget_without_data_loss(self):
        command = ("actions", "show-many", "recipe.manage", "variable.write", "records.export_csv",
                   "control.update", "--full")
        budget = 1024
        original = json.loads(run_query(*command, "--max-bytes", "0").stdout)
        received = {}
        cursor = None
        for _ in range(100):
            args = ("--cursor", cursor) if cursor is not None else ()
            result = run_query(*command, "--max-bytes", str(budget), *args)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertLessEqual(len(result.stdout), budget)
            page = json.loads(result.stdout)
            self.assertTrue(page["paged"])
            for part in page["parts"]:
                path = tuple(part["path"])
                if "text" in part:
                    text = received.get(path, "")
                    self.assertEqual(len(text), part["offset"])
                    received[path] = text + part["text"]
                else:
                    for leaf, value in leaves(part["value"], path):
                        self.assertNotIn(leaf, received)
                        received[leaf] = value
            if cursor is None:
                stale = run_query("controls", "show", "label", "--max-bytes", str(budget),
                                  "--cursor", page["nextCursor"])
                self.assertEqual(stale.returncode, 1)
                self.assertIn("cursor", json.loads(stale.stdout)["error"].casefold())
            cursor = page["nextCursor"]
            if cursor is None:
                break
        self.assertIsNone(cursor)
        self.assertEqual(received, dict(leaves(original)))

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
        result = subprocess.run(
            [sys.executable, "-B", str(CATALOG), "controls", "show", "tab", "--property", "unknownPharmaProperty"],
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

    def test_tab_lazy_load_is_discoverable_with_native_boolean_default(self):
        matched = subprocess.run(
            [sys.executable, "-B", str(CATALOG), "controls", "show", "tab", "--property", "lazyLoadPages"],
            capture_output=True, text=True, encoding="utf-8", check=False)
        payload = json.loads(matched.stdout)
        self.assertEqual(matched.returncode, 0)
        self.assertEqual(len(payload["fields"]), 1)
        self.assertEqual(payload["fields"][0]["pathComponents"], ["props", "lazyLoadPages"])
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
