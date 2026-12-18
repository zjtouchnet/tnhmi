"""Resolve object impact against isolated native saved-source fixtures."""

import base64
import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build, put
from test_project_facts import event, step, widget

import hmi_tasks as io
from object_catalog import Catalog
from object_impact import summarize
from project_changes import Snapshot


SIGNAL = dict(kind="point", id="1001", deviceId="0")
SIBLING = dict(kind="point", id="2002", deviceId="0")
PAGE = dict(kind="page", id="home")
SCRIPT = dict(kind="script", id="home")


def lw(offset, **fields):
    return dict(deviceId="0", segment="LW", address=str(offset), type="UINT16", length=1, **fields)


class ObjectImpactTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "line"
        self.manifest = build(self.root, pages=2)
        self.home = self.root / "pages/home.tui"
        self.instance = self.root / "pages/area/unit_1.tui"
        self.device = self.root / "device/local_hmi.json"

        project = io.read_json(self.manifest)
        project["history"]["groups"] = [dict(groupId="past", points=[dict(deviceId="0", pointId="1001")])]
        project["events"]["events"] = [dict(eventId="high", source=dict(deviceId="0", pointId="1001"),
                                             message="keep-private-message")]
        project["recipes"] = [dict(recipeId="wash", records=[dict(values=dict(rate="keep-private-value"))],
                                  plcTargets=[dict(deviceId="0", addressMode="individual", mappings=[
                                      dict(segment="LW", address="0", direction="both"),
                                      dict(segment="LW", address="2", direction="read")])])]
        put(self.manifest, project)

        page = io.read_json(self.home)
        page["bindings"] = []
        page["widgets"] = [
            widget("meter", "label", readDevice=lw(0, enabled=True)),
            widget("other", "label", readDevice=lw(2, enabled=True)),
            widget("trend", "chart", chartBindings=[dict(id="p", binding=dict(readDevice=lw(0, enabled=True)))]),
            widget("grid", "grid", gridRecipeId="wash", gridBindings=[
                dict(id="p", binding=dict(readDevice=lw(0, enabled=True))),
                dict(id="other", binding=dict(readDevice=lw(2, enabled=True)))]),
            widget("write", "button", interactions=dict(schemaVersion=2, events=[
                event(step("variable.write", target=lw(0)), step("variable.write", target=lw(17))),
                event(step("variable.write", target=lw(0)), enabled=False),
            ])),
            widget("dependent", "button", interactions=dict(schemaVersion=2, events=[event(step(
                "control.update", target="other", value=dict(sourceType="controlProperty",
                                                              controlProperty=dict(controlId="meter"))))])),
        ]
        page["lifecycle"] = dict(enable_init_script=True,
            initScriptBase64=base64.b64encode(b'ui:readByID("1001")').decode())
        put(self.home, page)
        self.home.with_suffix(".lua").write_text('-- keep-private-script\nui:writeByID("1001", 392714)\n'
                                                  'ui:readByID(dynamic)\nui:readByID("keep-private-id")\n',
                                                  encoding="utf8")
        put(self.instance, dict(page, ui_code="unit_1", widgets=[widget("meter", "label"),
                    widget("other", "label", readDevice=lw(2, enabled=True))], lifecycle={}))
        self.instance.with_suffix(".lua").write_text('ui:readByID("2002")', encoding="utf8")
        templates = self.root / ".tn-ai/templates"
        templates.mkdir(parents=True)
        put(templates / "unit_1.json", dict(pageId="unit_1", projectId=project["projectId"], template="home",
                                          points=dict(signal="1001"), overrides=[["page", "widgets", "meter", "x"]]))

    def query(self, *targets, **options):
        snapshot = Snapshot(self.manifest)
        catalog = Catalog(snapshot)
        options.setdefault("limit", 32)
        return summarize(snapshot, catalog, list(targets), **options)

    def test_one_point_crosses_2d_business_and_3d_without_assuming_runtime_playback(self):
        page = io.read_json(self.home)
        source = dict(sourceType="deviceVariable", deviceVariable=lw(0))
        scene = dict(instances=[dict(id="arm", deviceId="operator-code", statusSource=source,
                                     properties=dict(count=dict(source=source)))],
                     automation=dict(inputs=dict(cycle=dict(valueSource=source)),
                                     actions=dict(rotate=dict(input="cycle", owner="arm")),
                                     rules=dict(raiseArm=dict(trigger="rise", input="cycle",
                                                              steps=[{"wait":"cycle","if":{"input":"cycle"}}]))))
        page["widgets"].append(widget("plant", "scene3d", scene3d=scene))
        put(self.home, page)
        report = self.query(SIGNAL)
        self.assertEqual(report["byDomain"]["scene3d"], 3)
        self.assertTrue(all(report["byDomain"][key] for key in ("bindings","alarms","recipes","history")))
        reads = {row["propertyName"]:row for row in report["items"] if row["domain"] == "scene3d"}
        self.assertEqual(set(reads), {"scene3d.status.arm","scene3d.property.arm/count","scene3d.input.cycle"})
        self.assertEqual(reads["scene3d.status.arm"]["sceneTarget"]["instanceId"], "arm")
        result = reads["scene3d.input.cycle"]["sceneTarget"]
        self.assertEqual(result["consumerCount"], 4)
        self.assertEqual({x["role"] for x in result["consumers"]}, {"direct","trigger","wait","condition"})
        self.assertEqual(result["consumers"][0]["owner"], "arm")
        self.assertNotIn("scene3d", self.query(SIBLING)["byDomain"])

    def test_point_scope_and_direction(self):
        report = self.query(SIGNAL)
        for domain in ("chartBindings", "gridBindings", "history", "alarms", "recipes", "bindings", "templates",
                       "actions", "lifecycle", "lua"):
            self.assertGreater(report["byDomain"][domain], 0, domain)
        items = report["items"]
        self.assertFalse(any(r.get("target", {}).get("id") == SIBLING["id"] for r in items))
        recipe_dependencies = [r for r in items if r.get("target", {}).get("kind") == "recipe"]
        self.assertTrue(any(r["source"]["id"] == "grid" and r["scope"] == "indirect"
                            and r["via"][0]["pathComponents"][:1] == ["recipes"] for r in recipe_dependencies))
        self.assertTrue(any(r.get("source", {}).get("id") == "dependent" and r["scope"] == "indirect"
                            and r["relation"] == "read" and r["status"] == "confirmed" for r in items))
        self.assertTrue(any(r.get("source", {}).get("id") == "trend" and r["scope"] == "direct" for r in items))
        self.assertTrue(any(r["domain"] == "templates" and r.get("source", {}).get("id") == "unit_1" for r in items))
        self.assertGreater(report["writeRisk"]["confirmed"], 0)
        self.assertGreater(report["writeRisk"]["review"], 0)
        self.assertGreater(report["writeRisk"]["unknown"], 0)
        self.assertEqual(sum(report["byStatus"].values()), report["total"])
        self.assertEqual(sum(report["byDomain"].values()), report["total"])
        self.assertEqual(sum(report["byRelation"].values()), report["total"])

    def test_parent_expansion_and_target_ownership(self):
        device = self.query(dict(kind="device", id="0"))
        self.assertTrue(any(r.get("target") == SIBLING for r in device["items"]))
        self.assertTrue(any(r.get("code") == "unconfiguredAddress" and r.get("writeRisk") == "review"
                            for r in device["items"]))
        page = self.query(PAGE)
        self.assertTrue(any(r.get("source", {}).get("id") == "other" and r.get("target") == SIBLING
                            and r["scope"] == "direct" for r in page["items"]))
        meter = self.query(dict(kind="widget", id="meter", pageId="home"))
        self.assertFalse(any(r.get("target") == SIBLING for r in meter["items"]))
        inheritance = [r for r in meter["items"] if r["relation"] == "inherits"]
        self.assertEqual(len(inheritance), 1)
        self.assertEqual(inheritance[0]["source"], dict(kind="widget", id="meter", pageId="unit_1"))
        self.assertEqual(inheritance[0]["status"], "review")
        self.assertEqual(inheritance[0]["savedOverrideCount"], 1)
        writer = self.query(dict(kind="widget", id="write", pageId="home"))
        self.assertTrue(any(r.get("source", {}).get("id") == "trend" and r["scope"] == "indirect"
                            and r["via"][0]["relation"] == "write" for r in writer["items"]))
        self.assertFalse(any(r.get("target") == SIBLING for r in writer["items"]))

    def test_pair_script_file_and_redaction(self):
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        report = self.query(SCRIPT)
        self.assertEqual(report["files"], ["pages/home.lua"])
        self.assertEqual(report["pageIds"], ["home"])
        self.assertEqual(report["byStatus"], dict(confirmed=1, review=1, unknown=1))
        self.assertTrue(any(r.get("lines") == [3] and r["code"] == "luaDynamicPoint" for r in report["items"]))
        self.assertTrue(any(r.get("line") == 2 and r["writeRisk"] == "confirmed" for r in report["items"]))
        self.assertTrue(any(r.get("line") == 4 and r["target"] == dict(kind="point") for r in report["items"]))
        rendered = json.dumps(report)
        for secret in ("keep-private", "392714", str(self.root)):
            self.assertNotIn(secret, rendered)
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()})

    def test_ambiguity_and_layout_disagreement(self):
        device = io.read_json(self.device)
        device["points"].append(dict(device["points"][0], pointId="overlap"))
        put(self.device, device)
        report = self.query(SIGNAL)
        self.assertTrue(any(r.get("code") == "ambiguous" and r.get("writeRisk") == "review" for r in report["items"]))
        self.assertFalse(any(r.get("source", {}).get("id") == "meter" and r["status"] == "confirmed"
                             for r in report["items"]))
        device["points"].pop()
        device["points"][0].update(type="UINT16", bitStart=7, length=1)
        put(self.device, device)
        report = self.query(SIGNAL)
        self.assertTrue(any(r.get("code") == "addressLayout" and r.get("source", {}).get("id") == "meter"
                            for r in report["items"]))
        self.assertTrue(any(r.get("line") == 2 and r.get("target") == SIGNAL and r["status"] == "confirmed"
                            for r in report["items"]))

    def test_scoped_addresses_and_unscoped_lua_point_ids(self):
        local = io.read_json(self.device)
        put(self.device.with_name("remote.json"), dict(local, deviceId="remote"))
        instance = io.read_json(self.instance)
        instance["widgets"].append(widget("remote_read", "label", readDevice=dict(lw(0, enabled=True),
                                                                                  deviceId="remote")))
        put(self.instance, instance)
        local_result = self.query(SIGNAL)
        self.assertFalse(any(r.get("source", {}).get("id") == "remote_read" for r in local_result["items"]))
        for report in (local_result, self.query(dict(SIGNAL, deviceId="remote"))):
            lua_write = [r for r in report["items"] if r.get("line") == 2 and r["domain"] == "lua"]
            self.assertEqual(len(lua_write), 1)
            self.assertEqual((lua_write[0]["code"], lua_write[0]["writeRisk"]), ("ambiguous", "review"))

    def test_binding_overrides_and_conflicting_endpoints(self):
        page = io.read_json(self.home)
        page["bindings"] = [dict(controlId="trend", propertyName="chart.binding.p", variableId="2002")]
        put(self.home, page)
        device = io.read_json(self.device)
        device["points"][0]["accessMode"] = "readOnly"
        put(self.device, device)
        manifest = io.read_json(self.manifest)
        manifest["events"]["events"][0]["source"].update(address="397249", segment="LW")
        put(self.manifest, manifest)
        reports = self.query(SIGNAL, SIBLING)
        chart = [r for r in reports["items"] if r["domain"] == "chartBindings"]
        self.assertEqual(len(chart), 2)
        self.assertTrue(any(r["target"] == SIBLING and r["status"] == "confirmed" for r in chart))
        self.assertTrue(any(r["target"] == SIGNAL and r["status"] == "review" for r in chart))
        self.assertTrue(any(r.get("code") == "pointAccess" and r.get("writeRisk") == "review"
                            for r in reports["items"]))
        self.assertTrue(any(r.get("code") == "pointAddressConflict" and r["domain"] == "alarms"
                            for r in reports["items"]))
        self.assertNotIn("397249", json.dumps(reports))

    def test_paging_and_invalid_targets(self):
        def query(**options):
            return self.query(SIGNAL, SCRIPT, **options)
        report = query()
        offset, recovered = 0, []
        while offset is not None:
            batch = query(offset=offset, limit=3)
            self.assertEqual(report["total"], batch["total"])
            self.assertEqual(report["byStatus"], batch["byStatus"])
            self.assertEqual(report["writeRisk"], batch["writeRisk"])
            recovered.extend(batch["items"])
            offset = batch["nextOffset"]
        self.assertEqual(recovered, report["items"])
        self.assertTrue(any(r["targetIndexes"] == [0, 1] for r in recovered))
        self.assertEqual(query(offset=100)["items"], [])
        with self.assertRaises(io.TaskError) as invalid:
            self.query(SIGNAL, dict(kind="point", id="2002"))
        self.assertEqual((invalid.exception.code, invalid.exception.details), ("invalid_target", dict(targetIndex=1)))
        with self.assertRaises(io.TaskError) as too_many:
            self.query(*([SIGNAL] * 17))
        self.assertEqual(too_many.exception.code, "invalid_targets")
        with self.assertRaises(io.TaskError) as invalid_page:
            self.query(SIGNAL, limit=33)
        self.assertEqual(invalid_page.exception.code, "invalid_page")


if __name__ == "__main__":
    unittest.main()
