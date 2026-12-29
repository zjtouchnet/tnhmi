"""Offline end-to-end checks for scene-sources -> scene-compose -> native source files."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

HMI = Path(__file__).resolve().parents[1] / "hmi.py"


def triangle(width=1, source=None):
    """One non-indexed triangle with embedded float positions, no external dependencies."""
    binary = struct.pack("<9f", 0, 0, 0, width, 0, 0, 0, 1, 0)
    doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
               accessors=[dict(bufferView=0, componentType=5126, count=3, type="VEC3",
                               min=[0, 0, 0], max=[width, 1, 0])],
               bufferViews=[dict(buffer=0, byteLength=len(binary), target=34962)],
               buffers=[dict(byteLength=len(binary))])
    if source:
        doc["scenes"][0]["extras"] = {"tn_source": source}
    header = json.dumps(doc).encode()
    header += b" " * (-len(header) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(header) + len(binary), len(header), b"JSON")
            + header + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


def read(path):
    return json.loads(path.read_bytes())


def snapshot(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


class SceneComposeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scene-compose-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.model = self.root / "展品.glb"
        self.model.write_bytes(triangle())
        self.models = self.root / "models.json"
        self.models.write_text(json.dumps({"架": self.model.name}), encoding="utf-8")
        self.inventory = self.root / "inventory.json"
        self.project = self.root / "新工程"

    def command(self, *args, success=True):
        run = subprocess.run([sys.executable, "-B", str(HMI), *map(str, args)],
                             capture_output=True, cwd=self.root, timeout=60)
        self.assertEqual(run.returncode, 0 if success else 1, run.stderr + run.stdout)
        result = json.loads(run.stdout)
        self.assertEqual(result["success"], success, result)
        return result

    def source(self, text):
        path = self.root / "物品.csv"
        path.write_text(text, encoding="utf-8-sig")
        self.command("scene-sources", path, "--out", self.inventory, "--limit", 1)
        return read(self.inventory)["objects"]

    def compose(self, *args, success=True):
        return self.command("scene-compose", self.inventory, self.models, self.project, *args, success=success)

    def page(self, code="home"):
        path = self.project / "pages" / (code + ".tui")
        self.assertTrue(path.with_suffix(".lua").is_file())
        page = read(path)
        self.assertEqual(page["ui_code"], code)
        scene, = [w for w in page["widgets"] if w["widgetType"] == "scene3d"]
        links = [w["props"]["target.ref"] for w in page["widgets"] if w["widgetType"] == "button"]
        return scene["props"]["scene3d"]["instances"], links

    def test_csv_mapping_placement_and_overwrite_protection(self):
        rows = self.source("编号,名称,类型,型号,X,Y,Z\nA,茶架,架,M1,-6,2,5\nB,陈列架,架,M1,,,\nC,展架,架,,,,\n")
        override = self.root / "custom.glb"
        override.write_bytes(triangle(2))
        alias = self.root / "copy.glb"
        alias.write_bytes(self.model.read_bytes())
        self.models.write_text(json.dumps({rows[0]["objectId"]: override.name,
                                          "M1": alias.name, "架": self.model.name}), encoding="utf-8")
        result = self.compose("--spacing", 5, "--title", "展厅")
        self.assertEqual((result["resources"], result["inferredPositions"], result["pages"]), (2, 2, 1))
        self.assertFalse(result["nativeVerified"])
        manifest = read(self.project / "project.tnp")
        self.assertEqual((manifest["displayName"], manifest["homePageId"]), ("展厅", "home"))
        self.assertEqual(list((self.project / "device").iterdir()), [])
        instances, links = self.page()
        self.assertEqual(links, [])
        self.assertEqual([i["id"] for i in instances], [r["objectId"] for r in rows])
        self.assertEqual(instances[0]["position"], [-6, 2, 5])
        self.assertEqual(len({tuple(i["position"]) for i in instances}), 3)
        self.assertEqual(len(list((self.project / "assets/3d").glob("*.glb"))), 2)
        for i, expected in zip(instances, [override, alias, self.model]):
            self.assertTrue(i["model"].startswith("assets/3d/"))
            self.assertEqual((self.project / i["model"]).read_bytes(), expected.read_bytes())
        before = snapshot(self.project)
        self.compose("--title", "不能覆盖", success=False)
        self.command("scene-compose", self.inventory, self.models, self.project / "nested", success=False)
        self.assertEqual(snapshot(self.project), before)

    def test_513_split_at_native_page_limit(self):
        rows = self.source("编号,类型,数量\nA,架,512\nB,架,1\n")
        self.compose("--page-size", 513, success=False)
        self.assertFalse(self.project.exists())
        result = self.compose("--page-size", 512)
        self.assertEqual((result["pages"], result["objects"]), (2, 513))
        first, forward = self.page()
        last, back = self.page("zone2")
        self.assertEqual((len(first), len(last)), (512, 1))
        self.assertEqual((forward, back), (["zone2"], ["home"]))
        self.assertEqual([i["id"] for i in first + last], [r["objectId"] for r in rows])
        self.assertEqual(len({tuple(i["position"]) for i in first}), 512)
        self.assertEqual(first[-1]["label"], "A 512")

    def test_four_areas_1200(self):
        rows = self.source("编号,区域,类型,数量\n" + "".join(f"T{a},{a},架,300\n" for a in "DBCA"))
        result = self.compose()
        self.assertEqual((result["pages"], result["objects"], result["resources"]), (4, 1200, 1))
        report = self.command("check", result["project"])
        self.assertEqual((report["pages"], report["widgets"], report["devices"], report["errors"]),
                         (4, 14, 0, []))
        self.assertFalse(report["nativeValidationExecuted"])
        codes = ["home", "zone2", "zone3", "zone4"]
        for n, code in enumerate(codes):
            items, links = self.page(code)
            self.assertEqual(len(items), 300)
            self.assertEqual({i["id"] for i in items}, {r["objectId"] for r in rows if r["area"] == "ABCD"[n]})
            self.assertEqual(links, [c for j, c in enumerate(codes) if abs(n-j) == 1])

    def test_workbook_reimport_uses_manual_position_and_rejects_unseen(self):
        book = self.root / "inventory.xlsx"

        def workbook(records):
            with ZipFile(book, "w") as z:
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="urn:r"><sheets>'
                           '<sheet name="台账" r:id="r1"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" '
                           'Type="urn:/worksheet" Target="worksheets/items.xml"/></Relationships>')
                rows = []
                for n, record in enumerate([("编号", "名称", "类型"), *records], 1):
                    cells = "".join(f'<c r="{c}{n}" t="inlineStr"><is><t>{v}</t></is></c>'
                                    for c, v in zip("ABC", record))
                    rows.append(f'<row r="{n}">{cells}</row>')
                z.writestr("xl/worksheets/items.xml", "<worksheet><sheetData>" + "".join(rows)
                           + "</sheetData></worksheet>")

        previous = self.root / "previous.json"
        workbook([("A", "旧名", "架"), ("B", "书架", "架")])
        self.command("scene-sources", book, "--out", previous)
        data = read(previous)
        edited = data["objects"][0]
        edited["position"] = [7, 0, -8]
        previous.write_text(json.dumps(data), encoding="utf-8")
        workbook([("A", "新名", "架")])
        incomplete = self.root / "incomplete.json"
        self.command("scene-sources", book, "--previous", previous, "--out", incomplete)
        self.command("scene-compose", incomplete, self.models, self.project, success=False)
        self.assertFalse(self.project.exists())
        workbook([("B", "书架", "架"), ("A", "新名", "架")])
        self.command("scene-sources", book, "--previous", previous, "--out", self.inventory)
        self.compose()
        items, _ = self.page()
        updated, = [i for i in items if i["id"] == edited["objectId"]]
        self.assertEqual((updated["position"], updated["label"]), ([7, 0, -8], "新名"))

    def test_blender_template_integrity_and_isolation(self):
        self.source("编号,类型,数量\nA,架,2\n")
        project = self.root / "template"
        for sub in ("pages", "blender", "assets/3d"):
            (project / sub).mkdir(parents=True)
        digest = hashlib.sha256(b"fixture").hexdigest()
        data = triangle(source=digest)
        ref = "assets/3d/" + hashlib.sha256(data).hexdigest() + ".glb"
        (project / ref).write_bytes(data)
        src = project / "blender" / (digest + ".blend")
        port = dict(name="feed", n=[0,1,0], p=[0,.25,0], dn=50)
        process = dict(blenderPorts=True, ports=[dict(port, point="private")], route="private")
        obj = dict(id="unit", model=ref, deviceId="private", appearance=dict(process=process))
        widget = dict(widgetId="view", widgetType="scene3d", props=dict(scene3d=dict(instances=[obj])))
        (project / "pages/p.tui").write_text(json.dumps(dict(widgets=[widget])))
        spec = dict(page="template/pages/p.tui", control="view", owner="unit")
        self.models.write_text(json.dumps({"架": spec}))
        self.compose(success=False)
        src.write_bytes(b"changed")
        self.compose(success=False)
        self.assertFalse(self.project.exists())
        src.write_bytes(b"fixture")
        before = snapshot(project)
        self.assertEqual(self.compose()["blenderSources"], 1)
        self.assertEqual(snapshot(project), before)
        self.assertEqual((self.project / "blender" / src.name).read_bytes(), b"fixture")
        for item in self.page()[0]:
            self.assertNotIn("private", json.dumps(item))
            self.assertEqual(item["appearance"]["process"]["ports"], [port])

    def nested_plan(self, root=None, mid=None, extra="", flags=0):
        plan = self.root / "assembly.dxf"
        block = ("0\nBLOCK\n2\nRack\n70\n%d\n10\n100\n20\n50\n30\n10\n" % flags
                 + "0\nINSERT\n2\nPump\n5\nB\n8\n0\n10\n600\n20\n250\n30\n60\n50\n30\n66\n1\n"
                   "0\nATTRIB\n2\nTAG\n1\nP1\n0\nSEQEND\n0\nENDBLK\n")
        if mid is None:
            mid = "0\nINSERT\n2\nrack\n5\nA\n10\n200\n20\n300\n30\n100\n50\n90\n"
        if root is None:
            root = "0\nINSERT\n2\nLine\n5\n1\n8\nWater\n10\n11000\n20\n22000\n30\n500\n50\n90\n"
        plan.write_text("0\nSECTION\n2\nBLOCKS\n"
                        "0\nBLOCK\n2\nLine\n10\n100\n20\n100\n30\n0\n"
                        + mid + "0\nENDBLK\n" + block + extra +
                        "0\nENDSEC\n0\nSECTION\n2\nENTITIES\n" + root + "0\nENDSEC\n0\nEOF\n")
        return plan

    def test_nested_dxf_rotation_bases_layers_and_height(self):
        table = self.root / "equipment.csv"
        table.write_text("id,kind\nP1,架\n", encoding="utf-8")
        plan = self.nested_plan(extra="0\nBLOCK\n2\nUnused\n10\n0\n20\n0\n0\nINSERT\n2\nRack\n0\nENDBLK\n")
        result = self.command("scene-sources", plan, table, "--dxf-unit", "mm", "--out", self.inventory)
        self.assertEqual((result["total"], result["reviewCount"]), (1, 0))
        entry, = read(self.inventory)["objects"]
        cad = next(row for row in entry["evidence"] if "block" in row)
        self.assertEqual((cad["handle"], cad["layer"]), ("B", "Water"))
        self.assertEqual([p["handle"] for p in cad["parents"]], ["1", "A"])
        self.assertEqual(self.compose()["inferredPositions"], 0)
        pump, = self.page()[0]
        self.assertEqual((pump["position"], pump["yaw"]), ([10.3, .65, -21.9], 210))

    def test_nested_dxf_repeated_assembly_reviews_duplicate_ids(self):
        plan = self.nested_plan(root="".join("0\nINSERT\n2\nLine\n10\n%d\n20\n0\n" % x for x in [0,1000]))
        result = self.command("scene-sources", plan, "--dxf-unit", "mm", "--out", self.inventory)
        self.assertEqual((result["total"], result["reviewCount"]), (2, 2))
        for entry in read(self.inventory)["objects"]:
            self.assertIn("duplicateIdentity", entry["review"])
        self.assertNotEqual(*[r["baseline"]["position"] for r in read(self.inventory)["objects"]])
        self.compose(success=False)

    def test_nested_dxf_oblique_uniform_scale_and_leaf_scale(self):
        root = "0\nINSERT\n2\nRack\n10\n10\n20\n20\n30\n40\n41\n2\n42\n2\n43\n3\n50\n-45\n"
        # A direct reference to Rack must not include the unused Line definition.
        plan = self.nested_plan(root=root)
        self.command("scene-sources", plan, "--dxf-unit", "cm", "--out", self.inventory)
        item, = read(self.inventory)["objects"]
        x, y, z = item["position"]
        self.assertAlmostEqual(x, .1 + 7 * 2 ** .5)
        self.assertAlmostEqual(y, 1.9)
        self.assertAlmostEqual(z, 3 * 2 ** .5 - .2)
        self.assertEqual(item["yaw"], 345)
        self.assertIn("cadOnly", item["review"])
        plan.write_text(plan.read_text().replace("2\nPump\n", "2\nPump\n41\n2\n"))
        self.command("scene-sources", plan, "--dxf-unit", "cm", success=False)

    def test_nested_dxf_unterminated_definition_cannot_supply_devices(self):
        plan = self.nested_plan()
        plan.write_text(plan.read_text().replace("0\nENDBLK\n0\nENDSEC", "0\nENDSEC"))
        failed = self.command("scene-sources", plan, "--dxf-unit", "mm", "--out", self.inventory,
                              success=False)
        self.assertIn("ENDBLK", failed["error"])
        self.assertFalse(self.inventory.exists())

    def test_nested_dxf_invalid_parent_or_reference(self):
        for changes in (dict(mid="0\nINSERT\n2\nLINE\n10\n0\n20\n0\n"),
                        dict(root="0\nINSERT\n2\nLine\n10\n0\n20\n0\n70\n2\n"),
                        dict(root="0\nINSERT\n2\nLine\n10\n0\n20\n0\n41\n-1\n"),
                        dict(root="0\nINSERT\n2\nLine\n10\n0\n20\n0\n67\n1\n"),
                        dict(flags=4)):
            self.command("scene-sources", self.nested_plan(**changes), "--dxf-unit", "mm",
                         "--out", self.inventory, success=False)
            self.assertFalse(self.inventory.exists())

    def test_tagged_dxf_and_image_merge(self):
        plan = self.root / "site.dxf"
        table = self.root / "list.csv"
        vision = self.root / "evidence.json"
        table.write_text("id,kind\nP1,架\n", encoding="utf-8")
        vision.write_text(json.dumps(dict(images=[dict(image="a.jpg", objects=[
            dict(id="P1", box=[0,0,1,1], name="Pump")])])))
        header = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n"
        block = ("0\nINSERT\n2\npump\n66\n1\n10\n1250\n20\n2000\n30\n500\n50\n90\n"
                 "0\nATTRIB\n2\nTAG\n1\nP1\n0\nSEQEND\n")
        tail = "0\nENDSEC\n0\nEOF\n"
        plan.write_text(header + block + tail)
        self.command("scene-sources", table, plan, vision, "--out", self.inventory)
        row, = read(self.inventory)["objects"]
        self.assertEqual(len(row["evidence"]), 3)
        self.assertEqual(self.compose()["inferredPositions"], 0)
        item, = self.page()[0]
        self.assertEqual((item["label"], item["position"], item["yaw"]), ("Pump", [1.25,.5,-2], 90))

    def test_unresolved_dxf_units_duplicates_and_conflicts(self):
        plan = self.root / "site.dxf"
        table = self.root / "list.csv"
        table.write_text("id,kind,x,z\nP1,架,10,20\n", encoding="utf-8")
        block = "0\nINSERT\n2\npump\n66\n1\n10\n0\n20\n0\n0\nATTRIB\n2\nTAG\n1\nP1\n0\nSEQEND\n"
        for count in (1,2):
            plan.write_text("0\nSECTION\n2\nENTITIES\n" + block * count + "0\nENDSEC\n0\nEOF\n")
            self.command("scene-sources", plan, success=False)
            self.inventory = self.root / f"{count}.json"
            self.command("scene-sources", plan, table, "--dxf-unit", "m", "--out", self.inventory)
            self.compose(success=False)
            self.assertFalse(self.project.exists())

    def test_editable_template_preserves_geometry_without_source_behaviour(self):
        self.source("编号,类型,数量\nA,架,2\n")
        source = self.root / "sample"
        (source / "pages").mkdir(parents=True)
        (source / "assets/3d").mkdir(parents=True)
        ref = "assets/3d/" + hashlib.sha256(triangle()).hexdigest() + ".glb"
        (source / ref).write_bytes(triangle())
        original = {"parts": {"body": {"shape": "box"}}, "linked": "old", "follow": "other"}
        scene = dict(instances=[dict(id="display", model=ref, deviceId="test")],
                     automation=dict(models={"display": original}, inputs={"old": {"owner": "display"}}))
        page = dict(widgets=[dict(widgetType="scene3d", widgetId="presentation", props=dict(scene3d=scene))])
        (source / "pages/show.tui").write_text(json.dumps(page), encoding="utf8")
        mapping = dict(page="sample/pages/show.tui", control="presentation", owner="display", linked=True)
        self.models.write_text(json.dumps({"架": mapping}), encoding="utf8")
        before = snapshot(source)
        self.compose()
        self.assertEqual(before, snapshot(source))
        result = read(self.project / "pages/home.tui")["widgets"][0]["props"]["scene3d"]
        self.assertEqual(set(result["automation"]), {"models"})
        models = result["automation"]["models"]
        self.assertEqual(set(models), {row["id"] for row in result["instances"]})
        self.assertTrue(all("deviceId" not in row for row in result["instances"]))
        self.assertEqual(len({m["linked"] for m in models.values()}), 1)
        for model in models.values():
            self.assertNotIn("follow", model)
            self.assertNotEqual(model["linked"], "old")
            self.assertEqual(model["parts"], original["parts"])
        self.project = self.root / "rejected"
        (source / ref).write_bytes(triangle(2))
        self.compose(success=False)
        self.assertFalse(self.project.exists())

    def test_missing_invalid_and_out_of_scope_models_leave_no_project(self):
        rows = self.source("编号,类型,数量\nA,架,1\nB,椅,23\n")
        failure = self.compose(success=False)
        self.assertEqual((failure["error"], failure["count"]), ("missingModels", 23))
        self.assertEqual(failure["objectIds"], [r["objectId"] for r in rows[1:21]])
        bad = self.root / "bad.glb"
        bad.write_bytes(b"bad header"*5)
        for model in (bad.name, "missing.glb", str(self.model)):
            with self.subTest(model=model):
                self.models.write_text(json.dumps({"架": self.model.name, "椅": model}), encoding="utf-8")
                self.compose(success=False)
                self.assertFalse(self.project.exists())
                self.assertEqual(list(self.root.glob(".scene-*")), [])
        nested = self.root / "mapping"
        nested.mkdir()
        self.models = nested / "models.json"
        self.models.write_text(json.dumps({"架": "../展品.glb", "椅": "../展品.glb"}), encoding="utf-8")
        self.compose(success=False)
        self.assertFalse(self.project.exists())


if __name__ == "__main__":
    unittest.main()
