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

    def test_read_only_review_pages_do_not_prepare_missing_models(self):
        table = self.source("plant.csv", "id,kind,x,z\n" + "\n".join(
            f"P{i},pump,{i},1" for i in range(47)))
        owners = self.query(table, "--blender-batch", 1)["blenderPlan"]["request"]["patch"]["objects"]
        current = [dict(row, id=key, label="manual", yaw=445) for key, row in list(owners.items())[:23]]
        snapshot = self.source("current.json", current)
        args = [table, "--blender-batch", 1, "--resume-scene", snapshot, "--review-page"]
        missing, changes = [], []
        for page in (1, 2, 3):
            result = self.query(*args, page)["blenderPlan"]
            self.assertEqual(result["status"], "missing")
            self.assertNotIn("request", result)
            summary = result["resume"]
            self.assertEqual((summary["differenceCount"], summary["missing"]), (23, 24))
            missing.extend(summary["missingSample"])
            changes.extend(summary["differences"])
        self.assertCountEqual(missing, [v["deviceId"] for v in list(owners.values())[23:]])
        self.assertCountEqual([v["deviceId"] for v in changes], [v["deviceId"] for v in current])
        for change in changes:
            self.assertEqual(change["expected"], dict(label=change["deviceId"], yaw=0))
            self.assertEqual(change["actual"], dict(label="manual", yaw=445))
        for invalid in [args+[0], args+[5001], args+[1, "--out", self.directory/"unexpected.json"],
                        [table, "--review-page", 1]]:
            with self.assertRaisesRegex(ValueError, "Review requires"):
                self.query(*invalid)

    def test_placement_targets_only_matching_equipment_without_yaw_or_height(self):
        table = self.source("move.csv", "id,kind,x,z,yaw\nA,pump,8,5,30\nB,pump,4,1,20\nC,tank,2,3,0")
        owners = self.query(table, "--blender-batch", 1)["blenderPlan"]["request"]["patch"]["objects"]
        scene = [dict(row, id=key, position=[4, 9, 1], yaw=45) for key, row in owners.items()
                 if row["deviceId"] != "C"]
        flags = [table, "--blender-batch", 1, "--resume-scene", self.source("snap.json", scene)]
        result = self.query(*flags, "--move-tag", "B", "--move-tag", "A")["blenderPlan"]
        self.assertEqual(result, dict(status="placement", placement={
            next(item["id"] for item in scene if item["deviceId"] == "A"): dict(deviceId="A", x=8, z=5)}))
        self.assertEqual(self.query(*flags, "--move-tag", "B")["blenderPlan"]["status"], "aligned")
        for other in ["C", "missing", "A"]:
            with self.assertRaises(ValueError):
                self.query(*flags, "--move-tag", "A", "--move-tag", other)
        with self.assertRaises(ValueError):
            self.query(*flags, "--move-tag", "A", "--review-page", 1)

    def test_rotate_explicit_angles_independent_of_horizontal_translation(self):
        table = self.source("layout.csv", "id,kind,x,z,yaw\nA,pump,8,5,0\nB,pump,4,1,-90")
        owners = self.query(table, "--blender-batch", 1)["blenderPlan"]["request"]["patch"]["objects"]
        scene = [dict(row, id=key, position=[4, 9, 1], yaw=45) for key, row in owners.items()]
        ids = {row["deviceId"]: row["id"] for row in scene}
        flags = ["--blender-batch", 1, "--resume-scene", self.source("snap.json", scene)]
        actual = self.query(table, *flags, "--rotate-tag=A", "--rotate-tag=B", "--move-tag=A")
        self.assertEqual(actual["blenderPlan"]["placement"], {
            ids["A"]: dict(deviceId="A", x=8, z=5, yaw=0), ids["B"]: dict(deviceId="B", yaw=-90)})
        angles = self.source("angles.csv", "位号,偏航角\nA,-315\nB,0")
        self.assertEqual(self.query(angles, *flags, "--rotate-tag=A")["blenderPlan"]["status"], "aligned")
        self.assertEqual(self.query(angles, *flags, "--rotate-tag=B")["blenderPlan"]["placement"],
                         {ids["B"]: dict(deviceId="B", yaw=0)})
        for invalid in ["--move-tag=B", "--rotate-tag=C", "--rotate-tag=B", "--review-page=1"]:
            with self.assertRaises(ValueError):
                self.query(angles, *flags, "--rotate-tag=B", invalid)
        for i, angle in enumerate(["", "361", "NaN"]):
            bad = self.source(f"invalid{i}.csv", "id,yaw\nA,90\nB," + angle)
            with self.assertRaises(ValueError):
                self.query(bad, *flags, "--rotate-tag=A", "--rotate-tag=B")

    def test_resume_rebatches_only_missing_and_checks_all_areas(self):
        rows = [f"P{i},pump,{i},1" for i in range(205)]
        sheet = self.source("inventory.csv", "id,kind,x,z\n" + "\n".join(reversed(rows)))
        scene = [{"id": "pipe", "deviceId": ""}]
        flags = ["--blender-batch", 1, "--resume-scene"]

        def plan():
            return self.query(sheet, *flags, self.source("snapshot.json", scene))["blenderPlan"]

        for count, left in [(100, 205), (100, 105), (5, 5)]:
            batch = plan()
            self.assertEqual(batch["resume"]["missing"], left)
            self.assertEqual(batch["resume"]["kept"], 205-left)
            tags = {item["deviceId"] for item in scene}
            self.assertEqual(len(batch["resume"]["keptSample"]), min(20, 205-left))
            self.assertEqual(len(batch["resume"]["missingSample"]), min(20, left))
            self.assertTrue(tags.issuperset(batch["resume"]["keptSample"]))
            self.assertTrue(tags.isdisjoint(batch["resume"]["missingSample"]))
            self.assertEqual(batch["totalBatches"], (left+99)//100)
            request = batch["request"]
            items = request["patch"]["objects"]
            self.assertEqual(len(items), count)
            self.assertTrue(all(m["copyOf"] == request["owner"] for m in request["additionalModels"]))
            scene.extend(dict(id=k, **v) for k, v in items.items())
            rows.reverse()
            sheet = self.source("inventory.csv", "id,kind,x,z\n" + "\n".join(rows))
        scene[1].update(label="manual", position=[2, 3, 4], yaw=20)
        scene[2]["yaw"] = 360
        summary = plan()
        self.assertEqual(summary["status"], "present")
        self.assertNotIn("request", summary)
        self.assertEqual(summary["resume"]["differenceCount"], 1)
        self.assertEqual(summary["resume"]["differences"][0]["fields"], ["label", "position", "yaw"])
        scene.append(dict(scene[1], id="other"))
        with self.assertRaisesRegex(ValueError, "match uniquely"):
            plan()
        scene.pop()
        scene[1]["deviceId"] = "retagged"
        with self.assertRaisesRegex(ValueError, "match uniquely"):
            plan()
        scene[:] = [{"id": "other", "deviceId": "P100"}]
        with self.assertRaisesRegex(ValueError, "match uniquely"):
            plan()
        with self.assertRaisesRegex(ValueError, "batch 1"):
            self.query(sheet, "--blender-batch", 2, "--resume-scene", self.source("empty.json", []))

    def test_dxf_layer_index_and_confirmed_block_layer(self):
        def insert(layer, x, hidden=0):
            return (f"0\nINSERT\n2\nPUMP\n8\n{layer}\n60\n{hidden}\n10\n{x}\n20\n100\n66\n1\n"
                    "0\nATTRIB\n2\n资产号\n1\nP-001\n0\nSEQEND\n")
        head = ("0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n"
                "0\nSECTION\n2\nTABLES\n0\nLAYER\n2\n停用\n62\n-5\n0\nLAYER\n2\n冻结\n70\n1\n0\nENDSEC\n"
                "0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n2\nUNIT\n10\n0\n20\n0\n" + insert("0", 250) +
                "0\nENDBLK\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n")
        end = "0\nENDSEC\n0\nEOF\n"
        body = ("0\nINSERT\n2\nUNIT\n8\n投产\n10\n3000\n20\n500\n50\n90\n"
                "0\nTEXT\n8\n标注\n1\nDO_NOT_RETURN\n10\n1\n20\n5\n" +
                insert("旧版", 90) + insert("停用", 400) + insert("冻结", 900) + insert("隐藏", 180, 1))
        cad = self.source("layout.dxf", head + body + end)
        table = self.source("assets.csv", "id,kind\nP-001,pump\n")
        index = self.query(cad, "--list-dxf")
        self.assertEqual((index["unit"], index["hiddenCount"]), ("mm", 3))
        counts = {row["layer"]: row for row in index["layers"]}
        self.assertEqual(set(counts), {"投产", "旧版", "标注"})
        self.assertEqual(counts["投产"]["attributes"], {"资产号": 1})
        self.assertEqual(counts["标注"]["texts"], 1)
        for secret in ("P-001", "DO_NOT_RETURN", "blenderPlan"):
            self.assertNotIn(secret, str(index))
        flags = [table, cad, "--dxf-id", "资产号", "--blender-batch", 1]
        data = self.query(*flags, "--dxf-block-layer", "投产")
        self.assertEqual(data["dxfBlockAnchors"], dict(layer="投产", attribute="资产号", count=1))
        self.assertEqual(data["blenderPlan"]["status"], "ready")
        item, = data["objects"]
        self.assertEqual(item["position"], [2.9, 0, -.75])
        self.assertEqual(item["yaw"], 90)
        for layer in ("停用", "冻结", "隐藏", "不存在", "标注"):
            with self.subTest(layer=layer), self.assertRaises(ValueError):
                self.query(*flags, "--dxf-block-layer", layer)
        for extras in ([table], ["--blender-batch", 1], ["--out", self.directory/"bad.json"]):
            with self.assertRaises(ValueError):
                self.query("--list-dxf", cad, *extras)
        self.assertFalse((self.directory / "bad.json").exists())
        self.source("layout.dxf", head + body + insert("投产", 1) + end)
        with self.assertRaisesRegex(ValueError, "one DXF"):
            self.query(*flags, "--dxf-block-layer", "投产")

    def test_dxf_header_units_and_chinese_block_attributes(self):
        # Real headers contain group 2 again for dimension arrow blocks.
        template = ("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1018\n9\n$DWGCODEPAGE\n3\nANSI_936\n"
                    "9\n$DIMBLK\n2\nArrow\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n"
                    "0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n2\n泵房\n10\n100\n20\n200\n"
                    "0\nINSERT\n2\n水泵\n10\n2100\n20\n200\n66\n1\n0\nATTRIB\n2\n位号\n1\n泵01\n"
                    "0\nSEQEND\n0\nENDBLK\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n"
                    "0\nINSERT\n2\n泵房\n8\n设备\n10\n3000\n20\n4000\n50\n90\n0\nENDSEC\n0\nEOF\n")
        table = self.source("台账.csv", "id,kind\n泵01,pump\n")
        flags = ["--dxf-id", "位号", "--detail", "--blender-batch", 1]
        modern = template.replace("AC1018", "AC1021")
        escaped = (template.replace("泵房", r"\U+6CF5\U+623F", 1)
                   .replace("位号", r"\U+4F4D\U+53F7").replace("泵01", r"\U+6CF501"))
        for text, codec in [(template, "gbk"), (modern, "utf-8"), (escaped, "gbk"),
                            (modern, "utf-8-sig"), (template, "utf-8-sig")]:
            with self.subTest(codec=codec, text=text[:40]):
                drawing = self.source("装配.dxf", text, codec)
                result = self.query(table, drawing, *flags)
                self.assertEqual(result["blenderPlan"]["status"], "ready")
                obj, = result["objects"]
                self.assertEqual(obj["id"], "泵01")
                self.assertEqual(obj["position"], [3, 0, -6])
                self.assertEqual(obj["yaw"], 90)
                basis = next(e for e in obj["evidence"] if "block" in e)
                self.assertEqual((basis["block"], basis["layer"], basis["parents"][0]["block"]),
                                 ("水泵", "设备", "泵房"))
                with self.assertRaisesRegex(ValueError, "conflicting DXF units"):
                    self.query(drawing, *flags, "--dxf-unit", "m")
        for bad in [template.replace("AC1018", "AC1021"), template.replace("ANSI_936", "unknown")]:
            with self.assertRaises(ValueError):
                self.query(self.source("bad.dxf", bad, "gbk"), *flags)

    def test_explicit_dxf_text_anchors_with_different_justifications(self):
        sheet = self.source("line.csv", "id,kind,yaw\nP,pump,35\nT,tank,\nF,filter,\n")
        plan = ("0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n2\ncell\n10\n1000\n20\n0\n"
                "0\nTEXT\n8\n0\n1\nP\n10\n9000\n20\n8000\n72\n1\n73\n2\n11\n2000\n21\n0\n50\n80\n"
                "0\nENDBLK\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n"
                "0\nINSERT\n2\ncell\n8\n定位\n10\n4000\n20\n2000\n50\n90\n"
                "0\nMTEXT\n8\n定位\n1\nT\n10\n7000\n20\n4000\n71\n5\n11\n1\n21\n0\n"
                "0\nTEXT\n8\n定位\n1\nF\n10\n0\n20\n500\n11\n3500\n21\n3500\n50\n90\n"
                "0\nTEXT\n8\n说明\n1\nP\n10\n1\n20\n1\n"
                "0\nTEXT\n8\n定位\n67\n1\n1\nT\n10\n1\n20\n1\n0\nENDSEC\n0\nEOF\n")
        drawing = self.source("line.dxf", plan)
        with self.assertRaisesRegex(ValueError, "INSERT"):
            self.query(drawing, sheet, "--dxf-unit=mm")
        flags = ["--dxf-unit=mm", "--dxf-text-layer=定位", "--detail", "--blender-batch=1"]
        saved = self.directory / "inventory.json"
        data = self.query(drawing, sheet, *flags, "--out", saved)
        self.assertEqual(data["dxfTextAnchors"], {"count": 3, "layer": "定位"})
        self.assertEqual(self.query("--previous", saved)["dxfTextAnchors"], data["dxfTextAnchors"])
        objects = data["blenderPlan"]["request"]["patch"]["objects"].values()
        self.assertEqual({o["deviceId"]: (o["position"], o["yaw"]) for o in objects},
                         {"P": ([4, 0, -3], 35), "T": ([7, 0, -4], 0), "F": ([0, 0, -.5], 0)})
        for bad in (plan.replace("11\n2000\n", ""), plan.replace("72\n1", "72\n5"),
                    plan.replace("说明", "定位"), plan.replace("1\nF\n", "1\nQ\n"),
                    plan.replace("1\nT\n", "1\nT\\P1\n"), plan.replace("71\n5", "71\n5\n60\n1"),
                    plan.replace("8\n定位", "8\n定位\n230\n-1")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "DXF"):
                self.query(sheet, self.source("bad.dxf", bad), *flags)
        with self.assertRaisesRegex(ValueError, "DXF"):
            self.query(drawing, *flags)
        with self.assertRaisesRegex(ValueError, "DXF"):
            self.query(drawing, self.source("ambiguous.csv", "id,quantity\nT,1\nF,1\nP,2\n"), *flags)

    def test_surveyed_dxf_registration(self):
        def block(tag, y, x, angle=90):
            return (f"0\nINSERT\n2\nUnit\n10\n{345000000+x}\n20\n{2640000000+y}\n30\n12000\n"
                    f"50\n{angle}\n66\n1\n0\nATTRIB\n2\nTAG\n1\n{tag}\n0\nSEQEND\n")

        data = ("0\nSECTION\n2\nENTITIES\n" + block("T", -4000, 0) + block("F", 4000, 0) +
                block("C", 0, -4000) + block("P", 1000, 2000, 0) + "0\nENDSEC\n0\nEOF\n")
        plan = self.source("厂区.dxf", data)
        header = "id,kind,x,z,yaw\nT,tank,-4,0,\nF,filter,4,0,\nC,tank,.003,-4,\n"
        sheet = self.source("a.csv", header + "P,pump,,,-90\n")
        flags = ["--dxf-unit", "mm", "--blender-batch", 1, "--detail"]
        align = ["--dxf-anchor=T", "--dxf-anchor=F", "--dxf-anchor=C", "--dxf-tolerance=.02"]
        saved = self.directory / "saved.json"
        self.assertEqual(self.query(plan, sheet, *flags)["blenderPlan"]["status"], "review")
        result = self.query(plan, sheet, *flags, *align, "--out", saved)
        self.assertEqual(result["blenderPlan"]["status"], "ready")
        self.assertEqual(result["dxfAlignment"]["maxCheckError"], .003)
        again = self.query("--previous", saved, "--blender-batch", 1)
        self.assertEqual(again["dxfAlignment"], result["dxfAlignment"])
        self.assertEqual(again["blenderPlan"], result["blenderPlan"])
        by_id = {o["id"]: o for o in result["objects"]}
        self.assertEqual(by_id["P"]["position"], [1, 0, 2])
        self.assertEqual(by_id["P"]["yaw"] % 360, 270)
        self.assertEqual(by_id["C"]["position"], [.003, 0, -4])
        evidence = next(e for e in by_id["C"]["evidence"] if "block" in e)
        self.assertEqual(evidence["cadPosition"], [344996, 12, -2640000])
        self.assertEqual(evidence["alignedPosition"], [0, 0, -4])
        self.assertEqual(evidence["alignmentResidual"], .003)
        for bad in (align[:-1], align[:-1]+["--dxf-tolerance=nan"],
                    align[:2]+["--dxf-anchor=T", align[-1]], align[:2]+["--dxf-anchor=X", align[-1]]):
            with self.assertRaisesRegex(ValueError, "DXF"):
                self.query(sheet, plan, *flags, *bad)
        for bad in (header.replace("4,0,", "3,0,"), header.replace(".003,-4", ".003,4"),
                    header + "T,tank,-4,0,\n"):
            with self.assertRaisesRegex(ValueError, "DXF anchor"):
                self.query(self.source("bad.csv", bad), plan, *flags, *align)
        for bad in (data.replace(block("C", 0, -4000), block("C", 0, 0)),
                    data.replace("0\nENDSEC", block("C", 0, -4000) + "0\nENDSEC")):
            with self.assertRaisesRegex(ValueError, "DXF"):
                self.query(sheet, self.source("bad.dxf", bad), *flags, *align)
        other = self.source("drift.csv", header + "P,pump,1.05,2,\n")
        review = self.query(other, plan, *flags, *align)
        self.assertEqual(review["blenderPlan"]["status"], "review")
        self.assertNotIn("request", review["blenderPlan"])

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

    def test_industrial_batch_keeps_identity_units_and_placement(self):
        table = self.source("设备.csv", "位号,名称,工业模板,型号,侧轨长(m),辊面宽（毫米）,辊距(mm),X,Z,偏航角\n"
                            "A,一号,辊筒输送机,ABC,6,900,150,2,3,90\n"
                            "B,二号,conveyor,ABC,4,900,150,4,4,45\n"
                            "C,三号,输送机,ABC,6.0,900,150,7,0,0\n", "gb18030")
        saved = self.directory / "saved.json"
        inventory = self.query(table, "--out", saved)
        self.assertNotIn("blenderPlan", inventory)
        plan = self.query("--previous", saved, "--limit", 1, "--blender-batch", 1)["blenderPlan"]
        self.assertEqual((plan["batch"], plan["totalBatches"], plan["status"]), (1, 1, "ready"))
        first, second, third = [item["objectId"] for item in inventory["objects"]]
        request = plan["request"]
        self.assertEqual(request["owner"], first)
        self.assertEqual(request["code"], "tn_industrial('conveyor', dimensions={'length': 6.0, "
                                          "'pitch': 0.15, 'roller_width': 0.9})")
        self.assertEqual(request["additionalModels"], [
            dict(owner=second, code=request["code"].replace("6.0", "4.0")),
            dict(owner=third, copyOf=first)])
        self.assertEqual(request["patch"]["objects"][first],
                         dict(position=[2, 0, 3], yaw=90, deviceId="A", label="一号"))
        self.assertNotIn("revision", request)

    def test_resume_targets_only_explicit_ports_on_unique_retained_owners(self):
        table = self.source("dn.csv", "id,kind,x,z,inlet_dn,出口DN\n"
                            "A,pump,1,2,DN80,\nB,pump,3,4,80,65\nC,tank,5,5,,\nD,filter,7,7,,DN40")
        args = [table, "--blender-batch", 1]
        initial = self.query(*args)["blenderPlan"]
        self.assertNotIn("portTargets", initial)
        rows = {o["deviceId"]: dict(o, id=k) for k, o in initial["request"]["patch"]["objects"].items()}
        def resume(*tags):
            snapshot = self.source("scene.json", [rows[k] for k in tags])
            return self.query(*args, "--resume-scene", snapshot)["blenderPlan"]
        self.assertNotIn("portTargets", resume("C"))
        partial = resume("A", "C", "D")
        self.assertEqual(partial["portTargets"], {rows["A"]["id"]: {"inlet_dn": 80},
                                                  rows["D"]["id"]: {"outlet_dn": 40}})
        self.assertEqual(list(partial["request"]["patch"]["objects"]), [rows["B"]["id"]])
        full = resume(*rows)
        self.assertEqual(full["status"], "present")
        self.assertEqual(full["portTargets"][rows["B"]["id"]], {"inlet_dn": 80, "outlet_dn": 65})
        self.assertNotIn("request", full)

    def test_nominal_ports_split_models_and_reject_uncertain_rows(self):
        table = self.source("设备.csv", "位号,设备类型,X,Z,进口 DN,出口（DN）,电机筒长(mm)\n"
                            "P1,水泵,1,2,DN80,50,700\nP2,泵,3,2,80.0,DN 50,700\n"
                            "P3,pump,5,2,80,65,700\n", "gb18030")
        result = self.query(table, "--blender-batch", 1)["blenderPlan"]["request"]
        self.assertEqual(result["code"], "tn_industrial('pump', dimensions={'motor_length': 0.7}, "
                                         "inlet_dn=80, outlet_dn=50)")
        copy, different = result["additionalModels"]
        self.assertEqual(copy["copyOf"], result["owner"])
        self.assertEqual(different["code"], result["code"].replace("dn=50", "dn=65"))
        for col, val in [("进口DN", "14"), ("出口DN", "151"), ("入口DN", "DN50.3"),
                         ("inlet_dn", "80+1"), ("outlet_dn", "2),exec()"), ("DN", "80"),
                         ("进口DN(mm)", "80"), ("出口DN,outlet_dn", "80,65")]:
            row = self.source("row.csv", f"id,kind,x,z,{col}\nA,tank,0,1,{val}")
            plan = self.query(row, "--blender-batch", 1)["blenderPlan"]
            self.assertEqual(plan["status"], "review", col)
            self.assertNotIn("request", plan)
        row = self.source("other.csv", "id,kind,x,z,inlet_dn\nA,robot,0,1,50")
        self.assertEqual(self.query(row, "--blender-batch", 1)["blenderPlan"]["status"], "review")

    def test_industrial_batch_rejects_ambiguous_or_invalid_rows(self):
        for cells in ["A,pump,,,1", "A,other,0,0,1", "A,pump,1,2,42", "A,pump,1,2,exec()",
                      "A,pump,1,2,1\nA,pump,1,2,1"]:
            table = self.source("invalid.csv", "id,kind,x,z,motor_length(m)\n" + cells)
            plan = self.query(table, "--blender-batch", 1)["blenderPlan"]
            self.assertEqual(plan["status"], "review", cells)
            self.assertNotIn("request", plan)
        for col, val in [("辊径(mm)", "260"), ("辊距", "120"), ("辊面宽(mm)", "NaN"),
                         ("台面长(m)", "3"), ("未知(mm)", "500"), ("尺寸", "3x4x5")]:
            row = self.source("row.csv", f"id,kind,x,z,{col}\nA,输送机,0,1,{val}")
            self.assertEqual(self.query(row, "--blender-batch", 1)["blenderPlan"]["status"], "review")
        a = self.source("a.csv", "id,kind,x,z,筒高(m)\nT,tank,0,1,3")
        b = self.source("b.csv", "id,筒高(mm)\nT,4000")
        self.assertIn("Conflicting shell_height",
                      self.query(a, b, "--blender-batch", 1)["blenderPlan"]["issues"][0]["reason"])

    def test_industrial_batch_only_interpolates_known_template_and_numbers(self):
        table = self.source("parts.csv", "id,kind,name,x,z,备注\n" +
                            "".join(f"A{i},{kind},arbitrary(),{i},1,run()\n"
                                    for i, kind in enumerate(scene_sources.INDUSTRIAL)))
        plan = self.query(table, "--blender-batch", 1)["blenderPlan"]
        request = plan["request"]
        self.assertEqual([request["code"]] + [j["code"] for j in request["additionalModels"]],
                         [f"tn_industrial('{kind}')" for kind in scene_sources.INDUSTRIAL])
        skipped = self.source("missing.csv", "id,kind,x,z\n,robot,2,3\n")
        result = self.query(table, skipped, "--blender-batch", 1)
        self.assertEqual(result["blenderPlan"]["status"], "review")
        self.assertNotIn("request", result["blenderPlan"])

    def test_industrial_batch_limits_and_areas(self):
        rows = ["id,kind,area,x,z,电机筒长(mm)"]
        rows += [f"P{i},pump,East,{i},2,{500+i}" for i in range(17)]
        rows += [f"Q{i},pump,West,{i},3,800" for i in range(101)]
        table = self.source("pumps.csv", "\n".join(rows))
        for i, count in enumerate((16, 1, 100, 1), 1):
            plan = self.query(table, "--blender-batch", i)["blenderPlan"]
            request = plan["request"]
            self.assertEqual(plan["area"], "East" if i <= 2 else "West")
            self.assertEqual(plan["totalBatches"], 4)
            self.assertEqual(len(request["patch"]["objects"]), count)
            self.assertEqual(len(request.get("additionalModels", [])), count-1)
            if i == 3:
                self.assertTrue(all(job["copyOf"] == request["owner"] for job in request["additionalModels"]))
        with self.assertRaisesRegex(ValueError, "Only 4"):
            self.query(table, "--blender-batch", 5)

    def test_explicit_pipe_list_is_data_only(self):
        header = "管线编号,起点位号,终点位号,起点管口,终点管口,DN\n"
        path = self.source("pipes.csv", header+"feed-1,T01,P02,清水口,,DN80\n", "gbk")
        data = self.query(path, "--pipe-sheet", "CSV")
        self.assertEqual(data["pipeTable"]["lines"], [dict(row=2, line="feed-1", start="T01",
                         end="P02", outlet="清水口", dn=80)])
        self.assertNotIn("blenderPlan", data)
        for flags in [("--blender-batch", 1), ("--out", self.directory/"draft.json")]:
            with self.assertRaises(ValueError):
                self.query(path, "--pipe-sheet", "CSV", *flags)
        for text in [header, header+"L,T,T,,,40", header+"L,P,,,,80", header+"R,T,P,,,80\nR,A,B,,,60",
                     header+"L,T,P,,,80/50", header+"../L,T,P,,,40", header+"L,T,P,,,80,other",
                     "line_id,from_tag,to_tag,waypoint\nL,T,P,turn",
                     "line_id,from_tag,to_tag,DN,公称直径\nL,T,P,40,40"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.query(self.source("bad.csv", text), "--pipe-sheet", "CSV")

    def test_pipe_sheet_rejects_hidden_or_computed_endpoints(self):
        path = self.directory/"cell.xlsx"
        for hidden, formula in [("", ""), (' hidden="1"', ""), ("", "<f>1+1</f>")]:
            with ZipFile(path, "w") as z:
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="urn:r"><sheets><sheet name="管线" r:id="l"/>'
                           '<sheet name="设备" r:id="e"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="l" Type="a/worksheet" '
                           'Target="l.xml"/><Relationship Id="e" Type="a/worksheet" Target="e.xml"/></Relationships>')
                z.writestr("xl/e.xml", '<worksheet><sheetData><row r="1"><c r="A1"><v>id</v></c></row>'
                           '<row r="2"><c r="A2"><v>1</v></c></row></sheetData></worksheet>')
                z.writestr("xl/l.xml", '<worksheet><sheetData><row r="1"><c r="A1"><v>line_id</v></c>'
                           '<c r="C1"><v>from_tag</v></c><c r="E1"><v>to_tag</v></c></row>'
                           f'<row r="3"{hidden}><c r="A3"><v>L</v></c><c r="C3"><v>1</v></c>'
                           f'<c r="E3">{formula}<v>2</v></c></row></sheetData></worksheet>')
            if not hidden and not formula:
                self.assertEqual(self.query(path)["warningCount"], 0)
                self.assertEqual(self.query(path, "--pipe-sheet", "管线")["pipeTable"]["lines"][0]["row"], 3)
            else:
                with self.assertRaisesRegex(ValueError, "hidden, formatted"):
                    self.query(path, "--pipe-sheet", "管线")

    def test_select_equipment_sheet_without_importing_old_or_hidden_rows(self):
        path = self.directory / "plant.xlsx"

        def book(names, hidden_row=False):
            sheets, links = [], []
            with ZipFile(path, "w") as z:
                for i, name in enumerate(names):
                    hidden = ' state="veryHidden"' if i == 2 else ''
                    sheets.append(f'<sheet name="{name}" r:id="s{i}"{hidden}/>')
                    links.append(f'<Relationship Id="s{i}" Type="a/worksheet" Target="s{i}.xml"/>')
                    attr = ' hidden="1"' if i == 0 and hidden_row else ''
                    z.writestr(f'xl/s{i}.xml', '<worksheet><sheetData><row r="1"><c r="A1"><v>id</v></c>'
                               '<c r="B1"><v>kind</v></c><c r="C1"><v>x</v></c><c r="D1"><v>z</v></c></row>'
                               f'<row r="2"{attr}><c r="A2"><v>P{i}</v></c><c r="B2"><v>pump</v></c>'
                               f'<c r="C2"><v>{i}</v></c><c r="D2"><v>1</v></c></row></sheetData></worksheet>')
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="urn:r"><sheets>' + ''.join(sheets) +
                           '</sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<Relationships>' + ''.join(links) + '</Relationships>')

        names = ["设备 A", "旧版", "封存"]
        book(names)
        listing = self.query(path, "--list-sheets")
        self.assertEqual(listing, dict(success=True, workbook="plant.xlsx", sheets=names[:2], hiddenCount=1))
        self.assertEqual(self.query(path)["total"], 3)
        self.assertEqual(len(self.query(path, "--blender-batch", 1)["equipmentSheets"]), 3)
        options = ["--equipment-sheet", names[0], "--blender-batch", 1]
        picked = self.query(path, *options)
        self.assertEqual(picked["total"], 1)
        self.assertEqual(picked["objects"][0]["id"], "P0")
        self.assertEqual(picked["blenderPlan"]["status"], "ready")
        for flags in [["--equipment-sheet", "封存"], ["--equipment-sheet", "设备"],
                      ["--list-sheets", "--out", self.directory/"bad.json"],
                      ["--list-sheets", "--blender-batch", 1], ["--list-sheets", "--pipe-sheet", "旧版"],
                      ["--equipment-sheet", "设备 A", "--pipe-sheet", "旧版"],
                      [self.source("other.csv", "id\nT"), "--equipment-sheet", "设备 A"]]:
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                self.query(path, *flags)
        self.assertFalse((self.directory/"bad.json").exists())
        book(names, True)
        with self.assertRaisesRegex(ValueError, "hidden"):
            self.query(path, *options)
        book([names[0], names[0]])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.query(path, *options)

    def test_equipment_axis_units_match_dxf_without_rounding_real_discrepancies(self):
        cad = self.source("layout.dxf", "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\nORIGINS\n10\n1001\n20\n-2525\n"
                          "1\nP1\n0\nENDSEC\n0\nEOF\n")
        flags = [cad, "--dxf-text-layer", "ORIGINS", "--dxf-unit", "mm", "--blender-batch", 1]
        for header, point in [("X,Z", "1.001,2.525"), ("X坐标（毫米）,Z (mm)", "1001,2525"),
                              ("X(m),Z(厘米)", "1.001,252.5")]:
            table = self.source("cell.csv", f"id,kind,{header}\nP1,pump,{point}\n")
            data = self.query(table, *flags)
            self.assertEqual(data["blenderPlan"]["status"], "ready")
            self.assertEqual(data["objects"][0]["position"], [1.001, 0, 2.525])
        table = self.source("cell.csv", "id,kind,X(mm),Z(mm)\nP1,pump,1001.0001,2525\n")
        self.assertEqual(self.query(table, *flags)["blenderPlan"]["status"], "review")
        for header in ["X(mm),Z", "X(foo),Z(foo)", "X(mm),X(m),Z(mm)", "X(mm),Y(mm)"]:
            with self.subTest(header=header), self.assertRaises(ValueError):
                self.query(self.source("test.csv", f"id,kind,{header}\nP1,pump,1,2,3\n"), *flags)

    def test_equipment_coordinate_unit_column(self):
        table = self.source("row.csv", "位号,设备类型,X 坐标,Z,坐标单位,单位\nP1,pump,1001,2525,毫米,台\nP2,pump,3,4,m,台\n")
        data = self.query(table, "--detail", "--blender-batch", 1)
        self.assertEqual([o["position"] for o in data["objects"]], [[1.001, 0, 2.525], [3, 0, 4]])
        table = self.source("v.csv", 'id,kind,position,coordinate_unit\nP1,pump,"[1001,500,2525]",mm\n')
        self.assertEqual(self.query(table, "--detail")["objects"][0]["position"], [1.001, 0.5, 2.525])
        for columns, values in [("X,Z,坐标单位", "1,2,"), ("X(mm),Z(mm),coordinate_unit", "1,2,m"),
                                ("X,Z,坐标单位", "1,2,bad"), ("X,Z,坐标单位,coordinate_unit", "1,2,m,mm")]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.query(self.source("bad.csv", f"id,kind,{columns}\nP1,pump,{values}\n"), "--blender-batch", 1)

    def test_excel_numeric_styles_and_implicit_sheet_review(self):
        path = self.directory / "units.xlsx"
        def book(fmt="0", hidden="", formula="", parent="0"):
            with ZipFile(path, "w") as z:
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="urn:r"><sheets>'
                           '<sheet name="Plant" r:id="p"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<Relationships>'
                           '<Relationship Id="p" Type="urn:/worksheet" Target="cell.xml"/></Relationships>')
                z.writestr("xl/styles.xml", f'<styleSheet><cellStyleXfs><xf numFmtId="{parent}"/></cellStyleXfs>'
                           f'<cellXfs><xf numFmtId="0"/><xf numFmtId="{fmt}" xfId="0" borderId="2"/>'
                           '</cellXfs></styleSheet>')
                z.writestr("xl/cell.xml", '<worksheet><sheetData><row r="1"><c r="A1"><v>id</v></c>'
                           '<c r="B1"><v>kind</v></c><c r="C1"><v>X (mm)</v></c>'
                           '<c r="D1"><v>Y(米)</v></c><c r="E1"><v>Z坐标（毫米）</v></c></row>'
                           f'<row r="2"{hidden}><c r="A2" t="inlineStr"><is><t>P1</t></is></c>'
                           f'<c r="B2"><v>pump</v></c><c r="C2" s="1">{formula}<v>1001</v></c>'
                           '<c r="D2"><v>0.5</v></c><c r="E2" s="1"><v>-3100</v></c></row></sheetData></worksheet>')
        book()
        flags = ["--blender-batch", 1]
        for selected in [[], ["--equipment-sheet", "Plant"]]:
            data = self.query(path, *flags, *selected)
            self.assertEqual(data["blenderPlan"]["status"], "ready")
            self.assertEqual(data["objects"][0]["position"], [1.001, .5, -3.1])
        for option in [dict(fmt="14"), dict(fmt="164"), dict(parent="9"), dict(hidden=' hidden="1"'),
                       dict(formula="<f>1000+1</f>")]:
            book(**option)
            with self.subTest(option=option):
                with self.assertRaisesRegex(ValueError, "hidden, formatted"):
                    self.query(path, *flags, "--equipment-sheet", "Plant")
                with self.assertRaisesRegex(ValueError, "hidden, formatted"):
                    self.query(path, *flags)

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

    @staticmethod
    def ground():
        return {"method": "perspective", "anchors": [
            {"pixel": [100, 100], "xz": [0, 0]}, {"pixel": [1100, 100], "xz": [10, 0]},
            {"pixel": [850, 600], "xz": [10, 10]}, {"pixel": [350, 600], "xz": [0, 10]},
            {"pixel": [600, 300], "xz": [5, 2.5]}]}

    def camera(self, spec, *items):
        return self.source("obs.json", {"images": [
            {"image": "floor.jpg", "calibration": spec, "objects": items}]})

    def test_perspective_multiple_views_same_tag(self):
        a = {"image": "a", "calibration": self.ground(),
             "objects": [{"id": "P1", "pixel": [360, 300], "confidence": .8}]}
        b = {"image": "b", "calibration": self.ground(),
             "objects": [{"id": "P1", "pixel": [364, 300], "confidence": .9}]}
        table = self.source("units.csv", "id,name\nP1,pump")
        for views in ([a, b], [b, a]):
            camera = self.source("cam.json", {"images": views})
            item, = self.query(table, camera, "--detail")["objects"]
            self.assertEqual(item["review"], [])
            self.assertEqual(item["position"], [2.05, 0, 2.5])
            by_image = {r["image"]: r for r in item["evidence"] if "image" in r}
            self.assertTrue(by_image["b"]["selectedProjection"])
            self.assertFalse(by_image["a"]["selectedProjection"])
            self.assertEqual(by_image["a"]["projectedPosition"], [2, 0, 2.5])
        measured = self.source("coords.csv", "id,x,z\nP1,2.03,2.5")
        item, = self.query(measured, camera, "--detail")["objects"]
        self.assertEqual(item["position"], [2.03, 0, 2.5])
        self.assertNotIn("conflict", item["review"])
        b["objects"][0]["confidence"] = .8
        a["calibration"]["anchors"][-1]["xz"][0] += .01
        item, = self.query(self.source("ab.json", {"images": [a, b]}), "--detail")["objects"]
        self.assertEqual(item["position"], [2.05, 0, 2.5])
        self.assertEqual(item["review"], ["visualOnly"])

    def test_perspective_disagreement_is_not_silenced(self):
        def view(label, x, **fields):
            return {"image": label, "calibration": self.ground(),
                    "objects": [dict({"id": "A", "pixel": [x, 300]}, **fields)]}
        cases = [[view("a", 360), view("b", 354), view("c", 366)],
                 [view("a", 360), view("b", 364, position=[2.05, 0, 2.5])],
                 [view("a", 360, floor="1"), view("b", 364, floor="2")],
                 [view("a", 360), view("b", 364)],
                 [view("a", 360), view("b", 364)],
                 [view("a", 360), view("b", 364)]]
        cases[3][0]["calibration"]["tolerance"] = .03
        cases[4][1]["calibration"]["height"] = .001
        for shot in cases[5]:
            shot["objects"][0].pop("id")
            shot["objects"][0]["name"] = "same pump"
        floors = self.query(self.source("floors.json", {"images": cases.pop(2)}), "--detail")["objects"]
        self.assertEqual(len(floors), 2)
        self.assertTrue(all("multipleAreas" in o["review"] for o in floors))
        for views in cases:
            with self.subTest(views=views):
                item, = self.query(self.source("obs.json", {"images": views}), "--detail")["objects"]
                self.assertIn("position", item["conflicts"])
                self.assertIn("conflict", item["review"])

    def test_perspective_ground_check_and_boundary(self):
        view = self.camera(self.ground(), {"id": "A", "pixel": [360, 300]},
                           {"id": "B", "pixel": [100, 600]}, {"id": "C", "pixel": [350, 600]})
        a, b, c = self.query(view, "--detail")["objects"]
        self.assertEqual(a["position"], [2, 0, 2.5])
        self.assertEqual(c["position"], [0, 0, 10])
        self.assertEqual(a["evidence"][0]["calibration"]["residuals"], [0])
        self.assertIn("outsideCalibration", b["review"])
        self.assertNotIn("position", b)
        spec = self.ground()
        spec["anchors"][-1]["xz"][0] += 1
        view = self.camera(spec, {"id": "D", "pixel": [600, 300]})
        plan = self.query(view, "--blender-batch", 1)["blenderPlan"]
        self.assertEqual(plan["status"], "review")
        self.assertEqual(plan["views"][0]["maxCheckError"], 1)
        self.assertEqual(plan["views"][0]["checkCount"], 1)
        self.assertEqual(plan["views"][0]["worstCheck"], {"number": 5})
        self.assertEqual(plan["views"][0]["checks"], [{"number": 5, "error": 1}])
        item, = self.query(view, "--detail")["objects"]
        self.assertNotIn("position", item)
        self.assertIn("calibrationResidual", item["review"])

    def test_perspective_measured_ids_no_photo_feedback(self):
        spec = self.ground()
        rows = ["id,x,y,z"]
        for i, anchor in enumerate(spec["anchors"]):
            x, z = anchor.pop("xz")
            anchor["id"] = f"P{i}"
            rows.append(f"P{i},{x},3,{z}")
        table = self.source("plant.csv", "\n".join(rows + ["A,2.03,3,2.5", "B,7,3,4", "C,,,"]))
        view = self.camera(spec, *[{"id": i, "pixel": [360, 300]} for i in "ABC"])
        for inputs in ((table, view), (view, table)):
            by_id = {o["id"]: o for o in self.query(*inputs, "--detail")["objects"]}
            self.assertEqual(by_id["A"]["position"], [2.03, 3, 2.5])
            self.assertEqual(by_id["A"]["conflicts"], {})
            evidence = next(r for r in by_id["A"]["evidence"] if "image" in r)
            self.assertEqual(evidence["positionResidual"], .03)
            self.assertEqual(evidence["projectedPosition"], [2, 3, 2.5])
            self.assertIn("position", by_id["B"]["conflicts"])
            self.assertEqual(by_id["C"]["position"], [2, 3, 2.5])
        with self.assertRaises(ValueError):
            self.query(view)
        for bad in [rows + [rows[1]], rows[:-1], rows[:-1] + ["P4,5,4,2.5"]]:
            with self.assertRaises(ValueError):
                self.query(view, self.source("bad.csv", "\n".join(bad)))

    def test_perspective_id_reuses_only_unique_points_in_this_image(self):
        spec = self.ground()
        rows = ["id,x,z"]
        objects = []
        for i, anchor in enumerate(spec["anchors"]):
            x, z = anchor.pop("xz")
            anchor["id"] = f"P{i}"
            rows.append(f"P{i},{x},{z}")
            objects.append({"id": anchor["id"], "pixel": anchor.pop("pixel")})
        table = self.source("plant.csv", "\n".join(rows))
        target = {"id": "A", "pixel": [360, 300]}
        view = self.camera(spec, *objects, target)
        result = self.query(view, table, "--detail")
        item = next(o for o in result["objects"] if o["id"] == "A")
        self.assertEqual(item["position"], [2, 0, 2.5])
        resolved = item["evidence"][0]["calibration"]["anchors"][4]
        self.assertEqual(resolved, {"id": "P4", "pixel": [600, 300], "resolvedXZ": [5, 2.5]})
        for points in (objects[:-1], objects + [objects[4]]):
            with self.assertRaisesRegex(ValueError, "floor.jpg.*P4"):
                self.query(self.camera(spec, *points, target), table)

    def test_perspective_rejects_insufficient_or_degenerate_landmarks(self):
        for indices in ((0, 1, 2, 3), (0, 1, 2, 3, 0), (0, 2, 1, 3, 4), (0, 1, 1, 3, 4)):
            spec = self.ground()
            spec["anchors"] = [spec["anchors"][i] for i in indices]
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                self.query(self.camera(spec, {"id": "A", "pixel": [360, 300]}))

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
