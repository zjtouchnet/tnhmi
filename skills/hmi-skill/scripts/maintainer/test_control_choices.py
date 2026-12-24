"""Exercise intent selection, live group resolution and native switch routing."""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import authoring_context as ac
import control_choices as c
import example_brief as brief


class ChoiceTest(unittest.TestCase):
    def test_pattern_discovery_without_page_layout(self):
        for ids in ([], ["no_such_id"]):
            index = brief.select("process-trends-dark", "detail", ids=ids, pattern=True)
            self.assertEqual(index["widgets"], [])
            self.assertLessEqual(len(json.dumps(index, ensure_ascii=False).encode()), 2048)
            selected = index["selectors"]["line-chart"]
            chart = brief.select("process-trends-dark", "detail", ids=[selected], pattern=True)
            self.assertEqual(chart["widgets"][0]["bcg.commandKey"], "line-chart")
            self.assertNotIn("rect", chart["widgets"][0])
        with self.assertRaises(ValueError):
            brief.select("../starter", "home", pattern=True)

    def test_example_selection_is_bounded(self):
        knob = brief.select("svg-selector", "physical_4", ids=["selector"])["widgets"][0]
        self.assertEqual(knob["frames"], 4)
        self.assertEqual(knob["readDevice"]["segment"], "LW")
        nav = brief.select("svg-selector", "physical_4", ids=["go_flat_3"])["widgets"][0]
        self.assertEqual((nav["target.type"], nav["target.ref"]), ("page", "flat_3"))
        pies = brief.select("energy-share", "share", kinds=["pie-chart", "pie3d-chart"])
        self.assertEqual({w["id"] for w in pies["widgets"]}, {"flat", "depth"})
        self.assertTrue(all(w["fields"] == ["x", "y"] for w in pies["widgets"]))
        for path in brief.EXAMPLES.glob("*/pages/*.tui"):
            ids = []
            while True:
                part = brief.select(path.parents[1].name, path.stem, offset=len(ids))
                self.assertLess(len(json.dumps(part, ensure_ascii=False).encode("utf8")), 4200)
                ids.extend(w["id"] for w in part["widgets"])
                if "nextOffset" not in part:
                    break
                self.assertTrue(part["widgets"])
                self.assertEqual(part["nextOffset"], len(ids))
            self.assertEqual(ids, [w["widgetId"] for w in json.loads(path.read_bytes())["widgets"]])
        with self.assertRaises(ValueError):
            brief.select("../starter", "home")

    def test_designer_lookup_shortnames(self):
        import re
        root = Path(__file__).resolve().parents[2]
        pages = root / "references/pages"
        choices = (pages / "control-choices.md").read_text(encoding="utf-8")
        selected = dict(re.findall(r"^\| (\w+) \| [^|]+\| `([^`]+\.svg)`", choices, re.M))
        catalog = {row["id"]: row["file"] for row in c.catalog()}
        self.assertTrue({"R1", "Q1", "V4", "X3", "Z3"} <= selected.keys())
        self.assertEqual(selected, {key: catalog[key] for key in selected})
        examples = root / "assets/examples/svg-selector/pages"
        self.assertEqual(set(re.findall(r"`(\w+\.tui)`", choices)),
                         {p.name for p in examples.glob("*.tui")})
        vessels = json.loads((root / "assets/ui-style/vessel-choices.json").read_bytes())
        guide = (pages / "picture-data-binding.md").read_text(encoding="utf-8")
        for text in (choices, guide):
            self.assertNotIn("assets/ui-style/", text)
        for name, short_name in vessels.items():
            self.assertIn(f"| {name} | `{short_name}` |", guide)

    def test_switch_skips_artwork(self):
        names = ["切换开关", "平面二档开关", "滑块", "Switch", "胶囊开关", "切换风格", "滑动开关"]
        data = ac.build(["add-control"], picture_queries=names)
        self.assertTrue(data["success"])
        self.assertNotIn("pictures", data)
        self.assertIn("controls", data)
        for i in range(len(names)):
            self.assertEqual(data["controlSelections"][str(i)]["choice"]["widgetType"], "switch-gauge")

    def test_specification(self):
        for query, expected in [("四位拨码开关", ["X3", "Z3"]), ("实体四档旋钮", ["Q1", "Q2"]),
                                ("三位拨码开关", []), ("四档切换开关", []), ("指示灯", ["V4"]),
                                ("深护圈圆键", ["P5", "P6"]), ("实体钥匙释放蘑菇头", ["S6", "S2"])]:
            self.assertEqual([row["id"] for row in c.select(query)], expected, query)
        choice = c.select("平面三档开关")[0]
        self.assertEqual((choice["composition"], choice["positions"], choice["frames"]), ("互斥单选", 3, 2))
        self.assertEqual(c.select("4-bit DIP switch")[0]["frames"], 16)
        self.assertEqual(c.select("实体滑动开关")[0]["family"], "机械滑动开关")
        self.assertIsNone(c.select("离心泵"))

    def test_display(self):
        self.assertEqual(len({r["id"] for r in c.catalog()}), len(c.catalog()))
        for query in ("状态灯", "门磁", "限位开关", "三色灯", "急停按钮", "接近开关"):
            self.assertEqual({r["role"] for r in c.select(query)}, {"只读反馈"})

    @unittest.skipUnless(os.getenv("TN_HMI_PICTURE_QUERY_PATH") and os.getenv("TN_HMI_PICTURE_DATABASE"),
                         "native system gallery required")
    def test_gallery(self):
        from picture_lookup import Lookup
        lookup = Lookup()
        rows = c.catalog()
        for i in range(0, len(rows), 8):
            batch = rows[i:i + 8]
            items = lookup.show_many([r["file"] for r in batch])
            for row, item in zip(batch, items, strict=True):
                self.assertTrue(c.validate(row, item), row["id"])
        data = ac.build(["choose-or-replace-picture"], picture_queries=[
            "切换开关", "四位拨码", "离心泵", "实体四档开关", "平面三档开关", "指示灯", "三位拨码开关"])
        self.assertEqual(data["unresolvedPictureRequests"], ["6"])
        self.assertEqual(data["controlSelections"]["5"]["choice"]["id"], "V4")
        self.assertEqual([r["id"] for r in data["pictures"]["data"]["results"]], list("123456"))
