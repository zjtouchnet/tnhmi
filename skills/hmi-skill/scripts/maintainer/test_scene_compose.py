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


def triangle(width=1):
    """One non-indexed triangle with embedded float positions, no external dependencies."""
    binary = struct.pack("<9f", 0, 0, 0, width, 0, 0, 0, 1, 0)
    doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
               accessors=[dict(bufferView=0, componentType=5126, count=3, type="VEC3",
                               min=[0, 0, 0], max=[width, 1, 0])],
               bufferViews=[dict(buffer=0, byteLength=len(binary), target=34962)],
               buffers=[dict(byteLength=len(binary))])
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
