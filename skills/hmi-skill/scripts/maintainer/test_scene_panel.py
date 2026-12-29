"""Offline mixed-page contract tests. The GLB here is a format fixture only."""
import base64
import copy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_builder as pb
import hmi
from test_scene_compose import triangle


class ScenePanelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name).resolve()/"project"
        design = dict(metrics=[["active","Running",["0","1001"]]],
                      scene=[["unit","Model One","Station",["active","OFF","ON"]]])
        self.spec = dict(name="Group", displayName="Group", size=[1280,800],
                         points=[[1001,"Running","BOOL",0]],
                         pages=[dict(page=dict(ui_code=k,displayName=k),design=copy.deepcopy(design))
                                for k in ("home","detail")])
        self.spec["pages"][1]["design"]["scene"][0][1] = "X01"
        self.glb = triangle()
        self.catalog = [["X01","一号","Model One","station"],
                        ["X02","二号","Alternative","station"],
                        ["X03","三号","Alternative","station"]]
        self.start("scene_native.executable", Path("designer"))
        self.query = self.start("scene_native.invoke", dict(items=self.catalog))
        self.model = self.start("scene_create.invoke", dict(glb=base64.b64encode(self.glb).decode()))

    def start(self, name, value):
        p = patch(name, return_value=value)
        self.addCleanup(p.stop)
        return p.start()

    def test_geometry_shared_but_feedback_and_layout_are_local(self):
        self.spec["points"].append([1002,"Backup","BOOL",1])
        second = self.spec["pages"][1]["design"]
        second["metrics"][0][2][1] = "1002"
        second["dock"] = "top"
        for size in ([800,480],[1280,1024],[1920,1080]):
            self.spec["size"] = size
            before = copy.deepcopy(self.spec)
            out = self.dest.with_name(str(size[0]))
            result = pb.create(self.spec, out)
            self.assertEqual(self.spec, before)
            self.assertEqual(result["sceneAssetCount"], 1)
            self.query.assert_called_once()
            self.model.assert_called_once()
            self.query.reset_mock()
            self.model.reset_mock()
            for i,page in enumerate(("home","detail")):
                doc = pb.read(out/("pages/"+page+".tui"))
                controls = {w["widgetId"]:w for w in doc["widgets"]}
                view = controls["scene3d1"]
                instance, = view["props"]["scene3d"]["instances"]
                self.assertEqual(instance["model"], "assets/3d/"+hashlib.sha256(self.glb).hexdigest()+".glb")
                self.assertEqual((out/instance["model"]).read_bytes(), self.glb)
                binding = instance["statusSource"]["deviceVariable"]
                self.assertEqual(binding, controls["active"]["props"]["readDevice"])
                self.assertEqual(binding["address"], str(i))
                for w in controls.values():
                    if w != view:
                        self.assertTrue(any(a[k]+a[dim] <= b[k] for a,b in ((w,view),(view,w))
                                            for k,dim in (("x","width"),("y","height"))),w["widgetId"])

    def test_failure_on_second_page_leaves_no_project_or_orphan_glb(self):
        row = self.spec["pages"][1]["design"]["scene"][0]
        for wrong in ("Alternative","station","absent","../x.glb"):
            row[1] = wrong
            with self.assertRaisesRegex(ValueError, "3D gallery subject"):
                pb.create(self.spec, self.dest)
            self.assertEqual(list(self.dest.parent.iterdir()), [])

    def test_fractional_camera_does_not_relax_other_integer_fields(self):
        fields = pb.read(Path(__file__).resolve().parents[2]/"catalogs/controls/fields/scene3d.json")["fields"]
        camera = dict(yaw=-15.5, pitch=23.1, zoom=1.37, maxZoom=7.5)
        widget = dict(widgetType="scene3d", props=dict(scene3d=dict(camera=camera, version=1.5)))
        def warnings():
            return dict(hmi.catalog_type_differences(widget, fields))
        self.assertEqual(warnings(), {"props.scene3d.version":"integer"})
        for invalid in ("1.3", False, None):
            camera["zoom"] = invalid
            self.assertEqual(warnings()["props.scene3d.camera.zoom"], "number")

    def test_failed_draft_highlights_local_points_and_page_specific_lamps(self):
        design = self.spec["pages"][0]["design"]
        self.spec["cycle"] = {"localPoints":[["motor","Motor","BOOL"],["count","Count","UINT16"]]}
        design["metrics"] = [["lamp","Feedback","motor"],["qty","Quantity","count"],
                             ["sum","Total","missing"]]
        self.spec["pages"][1]["design"]["metrics"] = [["active","Running","motor"]]
        design["scene"][0][3][0] = "motor"
        hints = " ".join(pb._repair_hints(self.spec))
        self.assertIn("lamp reads motor", hints)
        self.assertIn("missing", hints)
        self.assertNotIn("qty reads", hints)
        self.assertNotIn("pages[1]", hints)
        design["scene"][0][3][0] = "lamp"
        design["metrics"].pop()
        self.assertFalse(pb._repair_hints(self.spec))
        self.query.assert_not_called()

    def test_invalid_state_or_model_rejects_project(self):
        self.spec["points"][0][2] = "UINT16"
        with self.assertRaisesRegex(ValueError, "BOOL"):
            pb.create(self.spec, self.dest)
        self.model.assert_not_called()
        self.spec["points"][0][2] = "BOOL"
        self.model.return_value = dict(glb="AA==")
        with self.assertRaisesRegex(ValueError, "GLB"):
            pb.create(self.spec,self.dest)
        self.assertEqual(list(self.dest.parent.iterdir()), [])
