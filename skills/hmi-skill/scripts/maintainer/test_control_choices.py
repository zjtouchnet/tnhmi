"""Exercise intent selection, live group resolution and native switch routing."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import authoring_context as ac
import control_choices as c


class ChoiceTest(unittest.TestCase):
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
