"""Build independent native source fragments. No designer, device or sample required."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import hmi
import project_impact as impact


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def encode(code):
    return base64.b64encode(code.encode()).decode()


def build(root, size=2, points=1):
    ref = dict(deviceId="A0", pointId="p0_0")
    put(root/"line.tnp", dict(schemaVersion=1, projectId="line", homePageId="cell0",
        paths=dict(pages="view", devices="drivers"), settings=dict(site=dict(enable_ice="1", cent_server="private-value")),
        events=dict(events=[dict(trigger=ref)]), history=dict(groups=[dict(points=[ref])]),
        recipes=[dict(items=[ref])], pidLoops=[dict(input=ref)]))
    for i in range(size):
        device = f"A{i}"
        put(root/f"drivers/{device}.json", dict(deviceId=device, points=[
            dict(pointId=f"p{i}_{j}", name=f"sensor{j}", segment="D", address=str(j), type="UINT16", length=1)
            for j in range(points)]))
        target = dict(deviceId=device, segment="D", address="0", type="UINT16", length=1, bitStart=-1)
        event = dict(id="click", enabled=True, trigger=dict(type="click", parameters={}), steps=[
            dict(id="write", actionType="variable.write", parameters=dict(target=target))])
        widgets = [dict(widgetId="lcd", widgetType="label", props=dict(readDevice=dict(target, enabled=True))),
            dict(widgetId="cmd", widgetType="button", props=dict(interactions=dict(schemaVersion=2, events=[event]))),
            dict(widgetId="trend", widgetType="chart", props=dict(chartBindings=[
                dict(id="series", binding=dict(readDevice=dict(target, enabled=True)))]))]
        page = root/f"view/cells/cell{i}.tui"
        put(page, dict(ui_code=f"cell{i}", widgets=widgets, lifecycle=dict(
            enable_init_script=True, initScriptBase64=encode(f'ui:readByID("p{i}_0")'),
            enable_end_script=False, closeScriptBase64=encode(f'ui:writeByID("p{i}_0",1)'),
            enable_user_timer=True, userTimerScriptBase64=encode('ui:readByID("p0_0")'))))
        page.with_suffix(".lua").write_text(f'-- private-value\nui:readByID("p{i}_0")', encoding="utf-8")
    put(root/".tn-ai/templates/cell0.json", dict(projectId="line", template="model", pageId="cell0",
        points=dict(sensor="p0_0"), overrides=[["page", "widgets", "cmd", "x"]]))


class ImpactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()
        build(self.project)
        self.page = self.project/"view/cells/cell0.tui"

    def query(self, **kwargs):
        args = dict(device=None, point=None, widget=None, page=None, limit=100, offset=0, revision=None)
        args.update(kwargs)
        return impact.analyze(hmi.project_sources(self.project), SimpleNamespace(**args))

    def test_scene_sources_are_scoped_and_overrides_are_not_counted_as_active(self):
        data = json.loads(self.page.read_text(encoding="utf8"))
        binding = dict(sourceType="deviceVariable", deviceVariable=dict(
            deviceId="A0",segment="D",address="0",type="UINT16",length=1))
        other = dict(sourceType="constant",constant=dict(value=1))
        machine = dict(id="oven", deviceId="A1",statusSource=binding,
                       properties=dict(eqpt_state=dict(source=other), temperature=dict(source=binding)))
        behavior = dict(inputs=dict(temp=dict(valueSource=binding)),
                        actions={str(i):dict(owner="oven",input="temp") for i in range(15)})
        data["widgets"].append(dict(widgetType="scene3d",widgetId="plant",props={
            "scene3d.instances":[machine],"scene3d.automation":behavior}))
        put(self.page,data)
        impact = self.query(point="p0_0")
        self.assertEqual(impact["byDomain"]["scene3d"], 2)
        self.assertTrue(any(r.get("inactiveSceneSource") and r["needsReview"] for r in impact["matches"]))
        self.assertFalse(any(r.get("widgetId")=="plant" for r in self.query(device="A1")["matches"]))
        rows = self.query(page="cell0", widget="plant")["outgoing"]["matches"]
        inputs = [r for r in rows if r.get("propertyName")=="scene3d.input.temp"]
        self.assertEqual(inputs[0]["sceneTarget"]["consumerCount"],15)
        self.assertTrue(inputs[0]["sceneTarget"]["consumersTruncated"])
        self.assertEqual(len(inputs[0]["sceneTarget"]["consumers"]),12)
        self.assertEqual(len([r for r in rows if r["kind"]=="point"]),2)
        data["bindings"]=[dict(controlId="plant",propertyName="scene3d.input.temp",variableId="p1_0")]
        put(self.page,data)
        rows = self.query(page="cell0", widget="plant")["outgoing"]["matches"]
        self.assertTrue(any(r["kind"]=="supersededRead" and r["propertyName"]=="scene3d.input.temp" for r in rows))
        self.assertTrue(any(r.get("pointId")=="p1_0" and r["sceneTarget"]["input"]=="temp" for r in rows))

    def test_multidevice_same_address_and_name(self):
        before = {f:f.read_bytes() for f in self.project.rglob("*") if f.is_file()}
        with self.assertRaisesRegex(ValueError, "found 2"):
            self.query(point="sensor0")
        data = self.query(device="A0", point="sensor0")
        self.assertEqual(data["target"]["pointId"], "p0_0")
        self.assertEqual(data["byDomain"], dict(definition=1, events=1, history=1, recipes=1, pidLoops=1,
            templates=1, reads=1, actions=1, chartBindings=1, lifecycle=4, lua=1))
        self.assertEqual(data["needsReview"], 1)
        self.assertEqual(data["pageIds"], ["cell0","cell1"])
        self.assertNotIn("private-value", json.dumps(data))
        self.assertEqual(before, {f:f.read_bytes() for f in self.project.rglob("*") if f.is_file()})
        self.assertEqual(self.query(point="p1_0")["pageIds"], ["cell1"])
        self.assertEqual(self.query(device="A1")["pageIds"], ["cell1"])

    def test_widget_trace_and_override(self):
        data = self.query(page="cell0", widget="cmd")
        self.assertEqual(data["byDomain"]["templates"], 1)
        writes = [r["pointId"] for r in data["outgoing"]["matches"] if r["kind"]=="point" and r.get("direction")=="write"]
        self.assertEqual(writes, ["p0_0"])
        self.assertTrue(any(r.get("reason")=="checkPointAccess" for r in data["outgoing"]["matches"]))
        self.assertEqual({r["widgetId"] for r in data["outgoing"]["matches"] if r["kind"]=="sameAddressReader"},
                         {"lcd", "trend"})
        self.assertFalse(data["nativeValidationExecuted"])

    def test_snapshot_and_paging(self):
        data = self.query(point="p0_0", limit=1)
        self.assertEqual(data["affectedPages"], 2)
        remaining = self.query(point="p0_0", offset=data["nextOffset"], revision=data["revision"])
        self.assertEqual(len(remaining["matches"]), data["total"]-1)
        self.page.with_suffix(".lua").write_bytes(b"ui:readByID(dynamic)")
        with self.assertRaisesRegex(ValueError, "revision"):
            self.query(revision=data["revision"])
        self.assertGreater(self.query(point="p0_0")["needsReview"], data["needsReview"])

    def test_changes_while_reading(self):
        overview = impact._overview
        def change(*args):
            self.page.with_suffix(".lua").write_bytes(b"-- revised")
            return overview(*args)
        def insert(*args):
            put(self.page.with_name("new.tui"), dict(ui_code="new"))
            return overview(*args)
        for mutation in (change, insert):
            with patch.object(impact, "_overview", mutation), self.assertRaisesRegex(ValueError, "changed"):
                self.query()

    def test_bad_script_without_companion_and_bad_selectors(self):
        self.page.with_suffix(".lua").unlink()
        doc = hmi.read_json(self.page)
        doc["lifecycle"]["initScriptBase64"] = "??"
        put(self.page, doc)
        rows = self.query(point="p0_0")["matches"]
        self.assertTrue(any(r["kind"]=="luaEncoding" and r["needsReview"] for r in rows))
        for options in (dict(widget="cmd"), dict(page="cell0", device="A0"), dict(limit=101), dict(offset=-1)):
            with self.assertRaises(ValueError):
                self.query(**options)

    def test_portable_cli_respects_pending_writer(self):
        cmd = [sys.executable,"-I","-B",str(SCRIPTS/"hmi.py"),"impact",str(self.project/"line.tnp")]
        data = json.loads(subprocess.check_output(cmd, cwd=self.project))
        self.assertEqual(data["summary"]["counts"]["devices"], 2)
        (self.project/".hmi-task.lock").write_bytes(b"pending")
        result = subprocess.run(cmd, capture_output=True, cwd=self.project)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["code"], "project_busy")


if __name__ == "__main__":
    unittest.main()
