"""Offline inventory regression. No Designer, model, user project or device is opened."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import scene_sources


class SceneSourcesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="scene-sources-")
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.parser = argparse.ArgumentParser()
        scene_sources.add_arguments(self.parser)

    def query(self, *args):
        return scene_sources.run(self.parser.parse_args(list(map(str, args))))

    def source(self, name, data, encoding="utf-8"):
        path = self.directory / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding=encoding)
        return path

    def test_images_conflict_calibration_and_unscaled_observation(self):
        table = self.source("展区.csv", "编号,名称,区域,型号,产品,工序,备注列\nA,展台,东,原型,瓷瓶,上釉,实物\n", "gb18030")
        images = self.source("obs.json", {"images": [
            {"image": "plan.png", "calibration": {"origin": [10, 5], "scale": [.1, -.5], "offset": [1, 3]},
             "objects": [{"id": "A", "pixel": [30, 9], "confidence": .85, "model": "候选"}]},
            {"image": "detail.jpg", "objects": [{"name": "展台", "area": "东", "color": "blue"},
                                                  {"name": "走廊", "pixel": [21, 7], "box": [1, 2, 30, 8]}]}]})
        result = self.query(images, table, "--detail")
        self.assertEqual((result["total"], result["reviewCount"]), (2, 2))
        desk, corridor = result["objects"]
        self.assertEqual(desk["position"], [3, 0, 1])
        self.assertEqual(desk["model"], "原型")
        self.assertEqual(desk["conflicts"], {"model": ["原型", "候选"]})
        self.assertEqual((desk["color"], desk["product"], desk["process"]), ("blue", "瓷瓶", "上釉"))
        self.assertEqual(desk["evidence"][-1]["extra"], {"备注列": "实物"})
        self.assertEqual(desk["evidence"][0]["confidence"], .85)
        self.assertNotIn("position", corridor)
        self.assertNotIn("product", corridor)
        self.assertIn("visualOnly", corridor["review"])

    def test_excel_sparse_columns_and_multiple_sheets(self):
        path = self.directory / "workbook.xlsx"
        with ZipFile(path, "w") as z:
            z.writestr("xl/workbook.xml", '<workbook xmlns:r="urn:r"><sheets><sheet name="A" r:id="r1"/>'
                       '<sheet name="B" r:id="r2"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" Type="urn:/worksheet" '
                       'Target="/xl/worksheets/one.xml"/><Relationship Id="r2" Type="urn:/worksheet" '
                       'Target="worksheets/two.xml"/></Relationships>')
            z.writestr("xl/sharedStrings.xml", "<sst><si><t>房间名称</t></si><si><r><t>阅</t></r><r><t>览室</t></r></si></sst>")
            for sheet, name in (("one", "A101"), ("two", "B101")):
                z.writestr(f"xl/worksheets/{sheet}.xml", '<worksheet><sheetData><row r="2">'
                           '<c r="A2" t="inlineStr"><is><t>房号</t></is></c><c r="F2" t="s"><v>0</v></c></row>'
                           f'<row r="4"><c r="A4" t="inlineStr"><is><t>{name}</t></is></c>'
                           '<c r="F4" t="s"><v>1</v></c></row></sheetData></worksheet>')
        objects = self.query(path, "--detail")["objects"]
        self.assertEqual([(o["id"], o["name"], o["evidence"][0]["sheet"], o["evidence"][0]["row"])
                          for o in objects], [("A101", "阅览室", "A", 4), ("B101", "阅览室", "B", 4)])

    def test_stable_ids_manual_override_and_missing_rows(self):
        table = self.source("items.csv", "id,name,quantity,x,z\n001,box,2,1,3\n002,door,1,,\n")
        full = self.directory / "v1.json"
        first = self.query(table, "--out", full, "--limit", 1)
        self.assertEqual((first["total"], first["nextOffset"]), (3, 1))
        self.assertNotIn("evidence", first["objects"][0])
        page = self.query("--previous", full, "--offset", 1)
        self.assertEqual(page["objects"][0]["ordinal"], 2)
        self.assertNotIn("position", page["objects"][0])
        self.assertIsNone(page["nextOffset"])
        prior = json.loads(full.read_bytes())
        original = prior["objects"][0]
        original["position"] = [-1, 2, 5]
        del original["name"]
        self.source(full.name, prior)
        updated = self.source("items.csv", "id,name,quantity,x,z\n003,new,1,,\n001,crate,3,4,5\n")
        second = self.query(updated, "--previous", full, "--out", self.directory / "v2.json")
        new, a, b, c, old = second["objects"]
        self.assertEqual((a["id"], a["objectId"]), ("001", original["objectId"]))
        self.assertEqual(a["position"], [-1, 2, 5])
        self.assertNotIn("name", a)
        self.assertEqual(a["manualFields"], ["name", "position"])
        self.assertEqual((b["name"], b["objectId"]), ("crate", page["objects"][0]["objectId"]))
        self.assertEqual(c["ordinal"], 3)
        self.assertIn("unseen", old["review"])
        self.assertEqual(new["id"], "003")

    def test_ambiguous_rows_do_not_collapse(self):
        table = self.source("dup.csv", "编号,名称,区域\nA,灯,东\nA,灯,东\nB,灯,东\nC,灯,南\nC,灯,北\n")
        visual = self.source("light.json", {"objects": [{"name": "灯", "area": "东"}]})
        result = self.query(table, visual)
        self.assertEqual(len({o["objectId"] for o in result["objects"]}), 6)
        self.assertIn("duplicateIdentity", result["objects"][0]["review"])
        self.assertIn("multipleAreas", result["objects"][3]["review"])
        self.assertIn("ambiguousName", result["objects"][-1]["review"])

    def test_adding_an_explicit_code_keeps_owner_and_product_relation(self):
        initial = self.source("observations.json", {"images": [
            {"image": "layout.png", "area": "西", "objects": [{"name": "工作台"}]}]})
        v1, v2 = self.directory / "first.json", self.directory / "second.json"
        original = self.query(initial, "--out", v1)["objects"][0]
        table = self.source("items.csv", "设备编号,设备名称,区域,产品名称,工序\nW1,工作台,西,餐盘,检验\n")
        second = self.query(table, "--previous", v1, "--out", v2)
        self.assertEqual(second["total"], 1)
        item = second["objects"][0]
        self.assertEqual(item["objectId"], original["objectId"])
        self.assertEqual((item["product"], item["process"]), ("餐盘", "检验"))
        updated = self.source("items.csv", "设备编号,设备名称,区域\nW1,检验台,东\n")
        third = self.query(updated, "--previous", v2)
        self.assertEqual(third["total"], 1)
        self.assertEqual(third["objects"][0]["objectId"], original["objectId"])
        reused = self.query(initial, updated, "--previous", v2)
        self.assertEqual(reused["total"], 2)
        replacement, coded = reused["objects"]
        self.assertEqual(coded["objectId"], original["objectId"])
        self.assertNotEqual(replacement["objectId"], coded["objectId"])

    def test_quantity_limits(self):
        inventory = self.source("many.csv", "name,quantity\n" + "".join(f"item{i},512\n" for i in range(20)))
        with self.assertRaisesRegex(ValueError, "Too many expanded"):
            self.query(inventory)
        large = self.source("many.csv", "name,quantity,extra\nbox,512," + "x"*65536)
        with self.assertRaisesRegex(ValueError, "Expanded inventory too large"):
            self.query(large)

    def test_rotated_images_and_independent_check_points(self):
        anchors = [{"pixel": [0, 0], "xz": [10, 20]}, {"pixel": [100, 0], "xz": [10, 30]},
                   {"pixel": [0, 100], "xz": [0, 20]}, {"pixel": [100, 100], "xz": [.05, 30]}]
        images = self.source("views.json", {"images": [
            {"image": "north.png", "calibration": {"origin": [0, 0], "scale": [.1, .1]},
             "objects": [{"id": "A", "pixel": [70, 220]}]},
            {"image": "rotated.png", "calibration": {"anchors": anchors},
             "objects": [{"id": "A", "pixel": [20, 30]}]},
            {"image": "rotated-detail.png", "calibration": {"anchors": anchors[:2]},
             "objects": [{"id": "A", "pixel": [20, 30]}]}]})
        item, = self.query(images, "--detail")["objects"]
        self.assertEqual(item["position"], [7, 0, 22])
        self.assertEqual(item["conflicts"], {})
        self.assertEqual(len(item["evidence"]), 3)
        self.assertEqual(item["evidence"][1]["calibration"]["residuals"], [0, .05])
        self.assertEqual(item["evidence"][2]["calibration"]["residuals"], [])
        self.assertNotIn("calibrationResidual", item["review"])

    def test_bad_landmark_does_not_replace_reliable_position(self):
        anchors = [{"pixel": [10, 10], "xz": [0, 0]}, {"pixel": [20, 20], "xz": [0, 10]},
                   {"pixel": [0, 20], "xz": [-10, 0]}, {"pixel": [20, 10], "xz": [5, 6]}]
        images = self.source("views.json", {"images": [
            {"image": "plan.png", "calibration": {"anchors": anchors, "tolerance": .2},
             "objects": [{"id": "A", "pixel": [10, 10]}, {"id": "B", "pixel": [20, 20]}]}]})
        table = self.source("items.csv", "id,x,z\nA,15,6\n")
        a, b = self.query(images, table, "--detail")["objects"]
        self.assertEqual(a["position"], [15, 0, 6])
        self.assertNotIn("position", b)
        for item in (a, b):
            self.assertIn("calibrationResidual", item["review"])
            self.assertEqual(item["evidence"][0]["calibration"]["residuals"], [0, 1])
        for bad in (anchors[:1], [anchors[0], anchors[0]], [anchors[0], {"pixel": [1, 2], "xz": [0, 0]}]):
            with self.subTest(anchors=bad), self.assertRaises(ValueError):
                self.query(self.source("bad.json", {"calibration": {"anchors": bad}, "objects": [{"id": "A"}]}))

    def test_identical_room_and_code_across_floors(self):
        table = self.source("rooms.csv", "楼层,区域,编号,名称\n1F,东区,1,展柜\n2F,东区,1,展柜\n")
        images = self.source("view.json", {"images": [
            {"image": "upper.png", "floor": "2F", "area": "东区", "objects": [{"id": "1", "color": "红"}]}]})
        lower, upper = self.query(table, images)["objects"]
        self.assertNotEqual(lower["objectId"], upper["objectId"])
        self.assertEqual((lower["area"], upper["area"]), ("1F / 东区", "2F / 东区"))
        self.assertNotIn("color", lower)
        self.assertEqual(upper["color"], "红")

    def test_hundred_rows_reordered_and_paged(self):
        rows = [f"{i:03},展柜{i},1F\n" for i in range(100)]
        first = self.source("items.csv", "编号,名称,楼层\n" + "".join(rows))
        saved = self.directory / "hundred.json"
        self.query(first, "--out", saved)
        pages = [self.query("--previous", saved, "--offset", n, "--limit", 17) for n in range(0, 100, 17)]
        self.assertEqual([p["nextOffset"] for p in pages], [17, 34, 51, 68, 85, None])
        ids = {item["id"]: item["objectId"] for page in pages for item in page["objects"]}
        self.assertEqual(len(set(ids.values())), 100)
        second = self.source("items.csv", "编号,名称,楼层\n" + "".join(reversed(rows)))
        result = self.query(second, "--previous", saved, "--limit", 100)
        self.assertEqual(result["reviewCount"], 0)
        self.assertEqual({item["id"]: item["objectId"] for item in result["objects"]}, ids)

    def test_invalid_input_and_output_guards(self):
        for item in ({"quantity": 513}, {"quantity": -1}, {"position": [0, float("nan"), 0]},
                     {"box": [0, 0, 0, 2]}, {"pixel": [0]}, {"confidence": 1.1}):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.query(self.source("bad.json", {"objects": [dict(item, id="a")]}))
        existing = self.source("keep.json", '{"objects":[{"name":"A"}]}')
        before = existing.read_bytes()
        with self.assertRaises(FileExistsError):
            self.query(existing, "--out", existing)
        self.assertEqual(before, existing.read_bytes())
        self.source("project.tnp", "")
        with self.assertRaises(ValueError):
            self.query(existing, "--out", self.directory / "stop.json")
        self.assertFalse((self.directory / "stop.json").exists())

    def test_hmi_entrypoint(self):
        table = self.source("inventory.csv", "产品名称,数量\n茶杯,3\n", "utf-8-sig")
        command = [sys.executable, "-B", str(SCRIPTS / "hmi.py"), "scene-sources", str(table)]
        result = subprocess.run(command, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(json.loads(result.stdout)["total"], 3)


if __name__ == "__main__":
    unittest.main()
