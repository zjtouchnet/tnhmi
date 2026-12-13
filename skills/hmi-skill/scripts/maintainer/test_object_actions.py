"""Cross-process acceptance for the object compiler, native plan and undo."""
import json
import unittest

import test_project_objects as base


def binding(name, cid):
    return dict(id=name, op="bindRead", target=dict(kind="widget", pageId="overview", id=cid),
                point=dict(kind="point", deviceId="0", id="1001"))


def devices():
    return [dict(id="pressure", op="points.add", dependsOn=["plc"], deviceId="1007",
                 points=[dict(pointId="2007", name="PressureA", segment="4x", address="0", dataType="UINT16")]),
            dict(id="plc", op="device.create", driverId="modbus_tcp", model="Modbus TCP", interface="Ethernet",
                 deviceId="1007", deviceCode="PLC_A")]


class Actions(unittest.TestCase):
    setUp = base.ProjectObjects.setUp
    snapshot = base.ProjectObjects.snapshot
    run_cli = base.ProjectObjects.run_cli
    flow = base.ProjectObjects.flow
    prepare = base.ProjectObjects.prepare

    def apply(self, operations):
        prepared = self.prepare(self.run_cli("objects")["revision"], operations)
        dry = self.flow("plan")
        self.assertEqual(self.snapshot(), self.before)
        run = ("advance", "--work-hash", prepared["workHash"])
        applied = self.flow(*run)
        self.assertTrue(applied["written"] and applied["readback"])
        self.assertEqual(applied["planHash"], dry["planHash"])
        self.assertFalse(self.flow(*run)["written"])
        return prepared

    def test_device_and_point_creation(self):
        prepared = self.apply(devices())
        self.assertEqual(prepared["tasks"][0]["operationIds"], ["plc", "pressure"])
        doc = json.loads((self.site / "device/1007.json").read_bytes())
        self.assertIs(doc["enabled"], False)
        self.assertEqual(doc["points"][0]["pointId"], "2007")
        self.flow("undo")
        self.assertEqual(self.snapshot(), self.before)

    def test_binding_batch_and_undo(self):
        self.apply([binding("title", "title"), binding("caption", "pressure_label")])
        widgets = {w["widgetId"]: w["props"] for w in json.loads(self.page.read_bytes())["widgets"]}
        for name in ("title", "pressure_label"):
            read = widgets[name]["readDevice"]
            self.assertEqual((read["deviceId"], read["address"]), ("0", "0"))
        self.flow("undo")
        self.assertEqual(self.snapshot(), self.before)

    def test_manual_change_blocks_binding_undo(self):
        self.apply([binding("title", "title")])
        self.page.write_bytes(self.page.read_bytes() + b"\n")
        manual = self.snapshot()
        self.flow("undo", ok=False)
        self.assertEqual(self.snapshot(), manual)

    def test_native_group_and_new_page(self):
        page = dict(kind="page", id="overview")
        ops = [dict(id="added", op="addWidget", target=page, dependsOn=["remove"],
                    widgets=[dict(type="label", x=20, y=20, tempRef="caption")]),
               dict(id="remove", op="removeWidget", target=dict(kind="widget", pageId="overview", id="title")),
               dict(id="new", op="createPage", target=dict(kind="page", id="shift"), dependsOn=["added"],
                    widgets=[dict(type="lcd", x=20, y=20, tempRef="reading")], lua="-- {{cid:reading}}\n")]
        prepared = self.apply(ops)
        self.assertEqual(prepared["waves"], [["remove"], ["new"]])
        self.assertEqual(prepared["tasks"][0]["operationIds"], ["remove", "added"])
        ids = [w["widgetId"] for w in json.loads(self.page.read_bytes())["widgets"]]
        self.assertNotIn("title", ids)
        self.assertIn(prepared["tasks"][0]["tempRefMap"]["caption"], ids)
        script = (self.page.parent / "shift.lua").read_text("utf-8")
        self.assertIn(prepared["tasks"][1]["tempRefMap"]["reading"], script)
        self.flow("undo")
        self.assertEqual(self.snapshot(), self.before)

    def test_device_round_is_separate_and_recomputed(self):
        revision = self.run_cli("objects")["revision"]
        mixed = self.prepare(revision, devices() + [binding("title", "title")], ok=False)
        self.assertEqual(mixed["code"], "mixed_device_round")
        self.prepare(revision, devices())
        path = self.work / "workflow.json"
        work = json.loads(path.read_bytes())
        work["tasks"][0]["files"][0]["changes"][0]["expectedAfterSha256"] = "0" * 64
        base.put(path, work)
        self.assertEqual(self.flow("plan", ok=False)["code"], "device_plan_changed")
        self.assertEqual(self.snapshot(), self.before)


if __name__ == "__main__":
    unittest.main()
