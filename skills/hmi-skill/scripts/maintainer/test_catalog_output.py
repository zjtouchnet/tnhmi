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
    def test_compact_control_batch_preserves_native_sources(self):
        types = ["label", "button", "lcd", "line-chart", "picture", "bit_lamp", "switch-gauge"]
        result = run_query("controls", "show-many", *types, "--brief")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(len(result.stdout), 2600)
        rows = json.loads(result.stdout)["results"]
        self.assertEqual([x["requestedType"] for x in rows], types)
        for row in rows:
            native = json.loads((SKILL / row["defaultsFile"]).read_bytes())
            self.assertEqual(row["widgetType"], native["widgetType"])
            self.assertEqual(row["defaultSize"], native["defaultSize"])
            self.assertNotIn("defaults", row)
        invalid = run_query("controls", "show-many", "label", "not-a-type", "--brief")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertFalse(json.loads(invalid.stdout)["results"][1]["success"])
        self.assertNotEqual(run_query("controls", "show-many", "lcd", "--brief", "--full").returncode, 0)


    def test_graphics_by_business_question(self):
        for query, kind, page in (
            ("机台产量对比", "column-chart", "output"),
            ("计划和实际", "column-chart", "output"),
            ("三维柱状图", "column3d-chart", "output"),
            ("各机台合格返工报废", "column-chart", "quality"),
            ("水泵能耗排名", "bar-chart", "quality"),
            ("负荷变化", "area-chart", "power"),
            ("设备状态时长占比", "doughnut-chart", "power"),
            ("泵阀联动", "pipe", "water"),
            ("循环泵管道", "pipe", "pumpwatch"),
            ("卧式循环泵", "picture", "pumpwatch"),
            ("循环水泵", "picture", "pumpwatch"),
            ("循环泵负载 水平进度条", "pro_h", "indicators"),
            ("球阀", "picture", "water"),
            ("输送带", "picture", "drive"),
            ("设备一天内何时停过", "state_timeline", "states"),
            ("故障经过", "event_timeline", "states"),
            ("工序排程", "gant", "schedule"),
            ("工单完成率", "prograss", "schedule"),
            ("确认报警", "event_view", "alarms"),
            ("event_view", "event_view", "alarms"),
            ("现场报警", "event_view", "fieldalarm"),
            ("报警横幅", "event_view", "fieldalarm"),
            ("报警消音", "event_view", "fieldalarm"),
            ("现场屏上的各类报警信息", "event_view", "fieldalarm"),
            ("报警显示在设备上", "event_view", "fieldalarm"),
            ("补水箱液位低报警", "event_view", "fieldalarm"),
            ("报警历史记录", "event_view", "alarms"),
            ("泵故障高亮", "event_view", "fieldalarm"),
            ("尺寸分布", "histogram-chart", "distribution"),
            ("哪台机台波动更大", "boxplot-chart", "distribution"),
            ("工序损耗", "funnel-chart", "yieldview"),
            ("功率效率和产量", "bubble-chart", "yieldview"),
            ("回看最近的压力", "historical-line-chart", "history"),
        ):
            with self.subTest(query=query):
                hit = json.loads(run_query("controls", "search", query).stdout)["results"][0]
                self.assertEqual(hit["requestedType"], kind)
                self.assertIn("/pages/" + page + ".tui", hit["authoringHint"])
                ref = hit["exampleRef"]
                self.assertEqual(ref["example"], "control-pages")
                self.assertEqual(ref["page"], page)
                self.assertIn(ref["id"], hit["authoringHint"])

    def test_control_pages_are_independent(self):
        root = SKILL / "assets/examples/control-pages"
        self.assertFalse(list(root.rglob("*.tnp")))
        self.assertFalse((root / "device").exists())
        pages = list((root / "pages").glob("*.tui"))
        self.assertTrue({"feedback", "indicators", "steps", "handover", "water", "drive",
                         "output", "quality", "power", "states", "schedule", "alarms",
                         "distribution", "yieldview", "history"} <= {page.stem for page in pages})
        for page in pages:
            self.assertTrue(page.with_suffix(".lua").is_file())
            for widget in json.loads(page.read_bytes())["widgets"]:
                props = widget["props"]
                self.assertFalse(props.get("target.type") == "page" and props.get("target.ref"), page)

    def test_pattern_and_independent_layout_review(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        try:
            import example_brief
            import example_layout
        finally:
            sys.path.pop(0)
        brief = example_brief.select("control-pages", "pumpwatch", ids=["pw_tee"], pattern=True)
        tee, = brief["widgets"]
        self.assertIn("pipe.type", tee)
        self.assertNotIn("rect", tee)
        self.assertNotIn("pipe.connections", tee)
        doc = json.loads((SKILL / "assets/examples/control-pages/pages/fieldalarm.tui").read_bytes())
        # Renaming, translating and scaling all widgets leaves the underlying drawing intact.
        path = Path("new-page.tui")
        for i, widget in enumerate(doc["widgets"]):
            widget.update(widgetId=str(i), x=widget["x"]*2+50, y=widget["y"]*2+20,
                          width=widget["width"]*2, height=widget["height"]*2)
        self.assertEqual(example_layout.review([(path, doc)])[0]["ratio"], 1.0)
        doc["widgets"] = [w for w in doc["widgets"] if w["widgetType"] in ("pipe", "picture")]
        self.assertEqual(example_layout.review([(path, doc)])[0]["scope"], "process")
        for i, widget in enumerate(doc["widgets"]):
            widget.update(x=(i%5)*150, y=(i//5)*120, width=100, height=80)
        self.assertFalse(example_layout.review([(path, doc)]))
        self.assertFalse(example_layout.review([(path, {"widgets": doc["widgets"][:2]})]))
        minimal = [(path, {"widgets": [{"widgetType": "label"}] * 10})]
        self.assertFalse(example_layout.review(minimal))
        self.assertFalse(example_layout.join_review(minimal))
        self.assertFalse(example_layout.port_review(minimal))

    def test_pipe_connections_cannot_bridge_a_valve(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        try:
            import example_layout
        finally:
            sys.path.pop(0)
        path = SKILL / "assets/examples/control-pages/pages/fieldalarm.tui"
        doc = json.loads(path.read_bytes())
        items = {w["widgetId"]: w for w in doc["widgets"]}
        a, b = items["pw_supply_a"], items["pw_supply_b"]
        self.assertFalse(example_layout.join_review([(path, doc)]))
        for part, ep, peer, target in ((a, "end", b, "start"), (b, "start", a, "end")):
            part["props"]["pipe.connections"][ep] = dict(peer_id=peer["widgetId"], peer_endpoint=target)
        self.assertEqual(example_layout.join_review([(path, doc)])[0]["gapPx"], 75)
        b["x"] = a["x"] + a["width"]
        self.assertFalse(example_layout.join_review([(path, doc)]))

    def test_port_review_uses_local_geometry_not_page_positions(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        try:
            import example_brief
            import example_layout
            brief = example_brief.select("control-pages", "pumpwatch", ids=["pw_pump"], pattern=True)
        finally:
            sys.path.pop(0)
        pump, = brief["widgets"]
        self.assertEqual(pump["localGeometry"]["size"], [401, 205])
        self.assertNotIn("rect", pump)
        for name in ("pumpwatch.tui", "fieldalarm.tui"):
            path = SKILL / "assets/examples/control-pages/pages" / name
            doc = json.loads(path.read_bytes())
            self.assertFalse(example_layout.port_review([(path, doc)]))
            part = next(w for w in doc["widgets"] if w["widgetId"] == "pw_pump")
            part["x"] += 95
            gaps = example_layout.port_review([(path, doc)])
            self.assertEqual({(g["widget"], g["side"]) for g in gaps},
                             {("pw_pump", "top"), ("pw_pump", "right")})

    def test_pump_name_keeps_clear_of_equipment_and_piping(self):
        for stem in ("fieldalarm", "pumpwatch"):
            path = SKILL / "assets/examples/control-pages/pages" / (stem + ".tui")
            widgets = json.loads(path.read_bytes())["widgets"]
            label = next(w for w in widgets if w["widgetId"] == "pw_motor_name")
            for item in widgets:
                if item["widgetType"] not in ("picture", "pipe"):
                    continue
                gap = max(b[axis] - a[axis] - a[size]
                          for a, b in ((label, item), (item, label))
                          for axis, size in (("x", "width"), ("y", "height")))
                self.assertGreaterEqual(gap, 8, (stem, item["widgetId"]))

    def test_field_alarm_links_are_resolvable(self):
        root = SKILL / "assets/examples/control-pages"
        page = json.loads((root / "pages/fieldalarm.tui").read_bytes())
        rules = json.loads((root / "fieldalarm.events.json").read_bytes())
        strips = [w for w in page["widgets"] if w["widgetType"] == "event_view"
                  and w["props"].get("eventViewScene") is True]
        self.assertEqual([w["widgetId"] for w in strips], ["banner"])
        codes = {r["subEventTypeId"] for r in rules["events"] if r["enabled"]}
        self.assertEqual(codes, {r["subEventTypeId"] for r in rules["customSubEventTypes"]})
        self.assertEqual(codes, {code.split("@")[0] for w in page["widgets"]
                                 for code in w["props"].get("alarmLinkCodes", "").split(",") if code})

    def test_standalone_silence_still_offers_button(self):
        hit = json.loads(run_query("controls", "search", "消音").stdout)["results"][0]
        self.assertEqual(hit["requestedType"], "button")
        self.assertIn("fieldalarm", hit["authoringHint"])

    def test_scene_summary_preserves_disabled_confirmation(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        try:
            import example_brief
            brief = example_brief.select("control-pages", "fieldalarm", ids=["banner"])
        finally:
            sys.path.pop(0)
        strip, = brief["widgets"]
        self.assertTrue(strip["eventViewScene"])
        self.assertTrue(strip["eventViewAllowAcknowledge"])
        self.assertIs(strip["eventViewConfirmBeforeAcknowledge"], False)
        self.assertIn("消音", strip["nativeActions"])

    def test_example_hints_resolve_to_real_widgets(self):
        sys.path.insert(0, str(SKILL / 'scripts'))
        try:
            import visual_examples
        finally:
            sys.path.pop(0)
        for kind, location, *_ in visual_examples.ROUTES:
            example, page, target = location.split("/")
            path = SKILL / "assets/examples" / example / "pages" / (page + ".tui")
            with self.subTest(location=location):
                self.assertTrue(path.with_suffix(".lua").is_file())
                widgets = json.loads(path.read_bytes())["widgets"]
                w = next(item for item in widgets if item["widgetId"] == target)
                self.assertEqual(w["props"].get("bcg.commandKey") or w["widgetType"], kind)

    def test_control_usage_covers_catalog_and_resolves_ids(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        try:
            import example_brief
            import visual_examples
        finally:
            sys.path.pop(0)
        catalog = json.loads((SKILL / "catalogs/controls/authoritative-index.json").read_bytes())
        kinds, _ = visual_examples.usage_index()
        self.assertEqual(set(kinds), {item["requestedType"] for item in catalog["controls"]})
        for kind, (location, note) in kinds.items():
            self.assertTrue(note)
            if location == "字段":
                continue
            ref = visual_examples.reference(kind)["exampleRef"]
            brief = example_brief.select(ref["example"], ref["page"], ids=[ref["id"]])
            self.assertEqual(brief["total"], 1)
            self.assertEqual(brief["sourceKeys"]["id"], "widgetId")
            self.assertEqual(brief["sourceKeys"]["type"], "widgetType")
            widget = brief["widgets"][0]
            self.assertEqual(widget.get("bcg.commandKey") or widget["type"], kind)
        for query, target in (("巡检备注", "notes"), ("温度计", "temperature"),
                              ("复核进度", "waiting"), ("设备二维码", "assetCode"),
                              ("环形进度条", "completion"), ("下拉选择", "gear_select"),
                              ("泵负载 水平进度条", "progress"), ("滑块", "output_slider"),
                              ("垂直进度条", "fill"), ("信号塔", "tower"),
                              ("泵负载", "load"), ("压力表", "pressure_gauge"),
                              ("运行指示灯", "pumpLamp"), ("平面三档开关", "pick0")):
            hit = json.loads(run_query("controls", "search", query).stdout)["results"][0]
            self.assertEqual(hit["exampleRef"]["id"], target, query)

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
