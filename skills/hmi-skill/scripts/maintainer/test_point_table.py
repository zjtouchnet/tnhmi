"""Offline source-table and device planner regression. No connections or live edits."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from acquisition_plan import save_book
import hmi_tasks as io
from object_device import _plan_files
from point_table import run, Snapshot


class TablesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root/"plant"
        shutil.copytree(SCRIPTS.parent/"assets/starter", self.project)
        self.snap = Snapshot(self.project)
        self.header = ["设备ID", "点名", "地址段", "偏移量", "数据类型", "单位"]
        self.book = self.root/"in.xlsx"
        self.out = self.root/"plan"

    def test_cross_sheet_and_csv_conflicts_are_symmetric(self):
        save_book({"first": [["预览"], self.header, [0, "A", "LW", 4, "REAL32", "kPa"],
                             [0, "B", "LW", 10, "UINT16", "V"], [0, "C", "LW", 12, "UINT16", ""]],
                   "second": [self.header, [0, "D", "LW", 5, "INT16", "V"],
                              [0, "E", "LW", 0, "UINT16", "V"], [0, "正常", "LB", 4, "BOOL", ""]]},
                  self.book)
        other = self.root/"more.csv"
        other.write_text("DeviceId,Point Name,Segment,Offset,Data Type\n0,b,LW,14,REAL32\n", "gb18030")
        info = run(self.project, self.snap.revision, [self.book, other], self.out)
        self.assertEqual(info["rows"], {"review": 6, "add": 1})
        self.assertEqual(info["reasons"], dict(tableAddress=2, tableName=2, existingAddress=1, missingUnit=1))
        detail = io.read_json(self.out/"review.json")
        self.assertEqual(detail["records"][0]["row"], 3)
        ops = io.read_json(self.out/"operations.json")
        point, = ops["operations"][0]["points"]
        self.assertEqual(point["name"], "正常")
        self.assertFalse(point["sampling"]["enabled"])
        self.assertEqual(point["accessMode"], "read")
        self.snap.verify(self.snap.hashes)
        with self.assertRaises(ValueError):
            run(self.project, self.snap.revision, [self.book], self.out)

    def test_dont_guess_offsets_or_enable_writes(self):
        save_book({"address": [[*self.header[:3], "Address", *self.header[4:]],
                               [0, "X", "LW", 40001, "UINT16", "V"]],
                   "flags": [self.header + ["读写"], [0, "Y", "LW", 12, "REAL32", "Pa", "读写"],
                             [0, "Z", "LW", 65535, "REAL32", "Pa", "只读"]],
                   "duplicate": [self.header + ["Name"], [0, "Q", "LB", 4, "BOOL", "", "other"]]},
                  self.book)
        report = run(self.project, self.snap.revision, [self.book], self.out)
        self.assertEqual(report["sheets"]["reviewHeader"], 1)
        self.assertEqual(report["rows"], {"review": 3})
        self.assertIn("needExplicitOffset", report["reasons"])
        self.assertIn("reviewAccess", report["reasons"])
        self.assertFalse((self.out/"operations.json").exists())

    def test_formula_cache_and_hidden_rows_are_not_literal_points(self):
        save_book({"tab": [self.header, [0, "A", "LW", 20, "UINT16", "m"],
                           [0, "B", "LW", 22, "UINT16", "m"], [0, "C", "LW", 24, "UINT16", "m"]]},
                  self.book)
        p = self.root/"formulas.xlsx"
        with ZipFile(self.book) as z, ZipFile(p, "x") as out:
            for n in z.namelist():
                data = z.read(n).replace(b'<row r="2">', b'<row r="2" hidden="1">')
                data = data.replace(b'<c r="D3" t="inlineStr">', b'<c r="D3"><f>11*2</f><v>22</v>')
                out.writestr(n, data)
        info = run(self.project, self.snap.revision, [p], self.out)
        self.assertEqual(info["reasons"], {"hidden": 1, "nonLiteralCell": 1, "needExplicitOffset": 1,
                                           "segmentTypeOrSpan": 1})
        self.assertEqual(info["rows"], {"review": 2, "add": 1})

    def test_prepared_summary_proves_per_sheet_counts_and_overlap_without_saving(self):
        save_book({"tab1": [self.header, [0,"a","LW",20,"REAL32","m"], [0,"ok","LB",8,"BOOL",""]],
                   "tab2": [self.header, [0,"b","LW",21,"UINT16","m"]]}, self.book)
        info = run(self.project, self.snap.revision, [self.book], self.out, prepare=True)
        self.assertEqual([x["overlapOffset"] for x in info["reviewExamples"]], [21, 21])
        self.assertEqual(info["bySheet"][0]["add"], 1)
        self.assertEqual(info["bySheet"][1]["review"], 1)
        self.assertEqual(info["workflow"]["added"], 1)
        self.assertFalse(info["workflow"]["written"])
        self.assertTrue((self.out/"work/workflow.json").exists())
        self.snap.verify(self.snap.hashes)

    def test_revision_and_scope(self):
        with self.assertRaisesRegex(ValueError, "revision"):
            run(self.project, "stale", [self.book], self.out)
        with self.assertRaises(ValueError):
            run(self.project, self.snap.revision, [self.book], self.project/"out")
        self.assertFalse(self.out.exists())

    def batch(self, *rows):
        return _plan_files(self.snap, [dict(id="batch", op="points.add", deviceId="0", points=list(rows))])

    def test_mixed_ids_and_changed_spans(self):
        def point(name, address, **extra):
            return dict(name=name, segment="LW", address=str(address), dataType="UINT32", **extra)
        a = point("A", 2)
        b = point("B", 4, pointId="9999")
        c = point("C", 6)
        result, = self.batch(a, b, c)
        ids = [p["pointId"] for p in json.loads(result["content"])["points"]]
        self.assertEqual(ids[-3:], ["1002", "9999", "10000"])
        for code, rows in [("address_overlap", [a, point("X", 3)]),
                           ("duplicate_point_id", [a, point("X", 8, pointId="1002")]),
                           ("duplicate_point_name", [a, point("a", 8)]),
                           ("address_overlap", [point("X", 0)])]:
            with self.assertRaises(io.TaskError) as error:
                self.batch(*rows)
            self.assertEqual(error.exception.code, code)

    def test_bitfield_aliases(self):
        def bit(name, address, start):
            return dict(name=name, segment="LW", address=str(address), dataType="UINT32",
                        fields=dict(bit_start=start), length=3)
        self.batch(bit("A", 4, 1), bit("B", 4, 4))
        for other in (bit("C", 4, 3), bit("D", 5, 9)):
            with self.assertRaises(io.TaskError) as error:
                self.batch(bit("A", 4, 1), other)
            self.assertEqual(error.exception.code, "address_overlap")


if __name__ == "__main__":
    unittest.main()
