"""Static link tests built from in-memory native project data."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_integrity import scan


def address(device="P1", offset="12"):
    return dict(deviceId=device, segment="4x", address=offset, type="UINT16", length=1)


def step(action, **parameters):
    return dict(actionType=action, parameters=parameters)


class ProjectIntegrityTests(unittest.TestCase):
    def setUp(self):
        root = Path.cwd() / "synthetic-project"
        self.entry = root / "machine.tnp"
        self.devices = root / "equipment"
        self.plc = self.devices / "P1.json"
        self.page = root / "views" / "section" / "operate.tui"
        self.state = root / ".tn-ai" / "templates" / "operate.json"
        self.device = dict(deviceId="P1", points=[dict(pointId="sensor", accessMode="readWrite",
                           fields={"read_write_type": "0"}, segment="4x", address="12", dataType="UINT16", length=1)])
        self.manifest = dict(projectId="test-1", homePageId="operate", paths=dict(pages="views", devices="equipment"))
        self.widget = dict(widgetId="meter", widgetType="edit", props={})
        self.view = dict(ui_code="operate", widgets=[self.widget], bindings=[])
        self.docs = {self.entry: self.manifest, self.plc: self.device, self.page: self.view,
                     self.page.with_suffix(".lua"): b'ui:readByID("lua-handled-separately")'}

    def scan(self):
        return scan(self.docs, self.entry, self.devices)

    def test_dormant_query_targets_are_review_only(self):
        config = dict(gridTarget="retired", fillGrid=False, writeTargets=False,
                      outputs=[dict(targetControlId="old")])
        self.widget["props"]["interactions"] = dict(schemaVersion=2, events=[
            dict(steps=[step("remote.database.query", config=config)])])
        rows = self.scan()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["severity"] for r in rows}, {"review"})
        config.update(fillGrid=True, writeTargets=True)
        self.assertEqual([r["severity"] for r in self.scan()], ["error", "error"])

    def test_external_result_direction_and_named_targets(self):
        config = dict(parameters=[dict(source=dict(sourceType="deviceVariable", deviceVariable=address()))],
                      resultMappings=[dict(targetType="deviceVariable", targetAddress=address()),
                                      dict(targetType="chart", targetChartId="missing_chart"),
                                      dict(targetType="grid", targetGridId="meter")])
        self.widget["props"]["interactions"] = dict(schemaVersion=2, events=[
            dict(steps=[step("remote.http.call", config=config)])])
        rows = self.scan()
        self.assertEqual({r["pathComponents"][-1] for r in rows}, {"targetAddress", "targetChartId"})
        self.assertEqual(len(rows), 2)
        config["resultMappings"][1]["targetChartId"] = "meter"
        self.device["points"][0]["fields"]["read_write_type"] = "6"
        self.assertEqual(self.scan(), [])

    def test_direct_and_builtin_addresses_do_not_require_registered_points(self):
        self.view["bindings"] = [dict(controlId="meter", propertyName="value", variableId=source) for source in
                                 ("EXTERNAL:P1|4x|123|UINT16|1", "LW3", "LB2", "LSYSVAR.Value")]
        self.widget["props"]["writeDevice"] = dict(address(offset="234"), enabled=True, useDiffAddress=True)
        self.assertEqual(self.scan(), [])

    def test_native_access_precedence_and_shadowed_read(self):
        self.view["bindings"] = [dict(controlId="meter", propertyName="value", variableId=source)
                                 for source in ("absent", "sensor")]
        self.widget["props"]["readDevice"] = dict(address(), enabled=True)
        self.widget["props"]["writeDevice"] = {"enabled": True, "useDiffAddress": False}
        rows = self.scan()
        self.assertEqual([(row["code"], row["severity"], row["pathComponents"]) for row in rows], [
            ("missing_pointId", "review", ["bindings", 0, "variableId"]),
            ("direct_address_access_review", "review", ["widgets", 0, "props", "writeDevice"]),
        ])
        self.device["points"][0]["fields"]["read_write_type"] = "1"
        rows = self.scan()
        self.assertIn(("point_access_mismatch", "error"), {(row["code"], row["severity"]) for row in rows})
        self.assertIn(("direct_address_access_review", "review"), {(row["code"], row["severity"]) for row in rows})

    def test_shared_write_inherits_an_enabled_read_for_template_controls(self):
        self.widget["widgetType"] = "lcd"
        self.widget["props"].update(readDevice=dict(address(), enabled=True),
                                    writeDevice=dict(enabled=True, useDiffAddress=False))
        self.device["points"][0]["fields"]["read_write_type"] = "6"
        self.assertEqual(self.scan(), [])
        self.widget["props"]["writeDevice"]["useDiffAddress"] = True
        self.assertEqual([row["code"] for row in self.scan()], ["incomplete_address"])

    def test_moving_a_point_keeps_direct_addresses_valid_and_flags_explicit_disagreement(self):
        self.widget["props"].update(readDevice=dict(address(), enabled=True),
                                    writeDevice=dict(enabled=True, useDiffAddress=False))
        self.device["points"][0]["fields"]["read_write_type"] = "6"
        self.view["bindings"] = [dict(controlId="meter", propertyName="text", variableId="sensor")]
        self.assertEqual(self.scan(), [])
        self.device["points"][0]["address"] = "54"
        self.assertEqual(self.scan(), [])
        self.widget["props"]["readDevice"]["pointId"] = "sensor"
        self.assertEqual({(row["code"], row["severity"]) for row in self.scan()},
                         {("point_address_conflict", "review")})

    def test_manifest_and_template_references_follow_current_definitions(self):
        point = dict(deviceId="P1", pointId="sensor")
        self.manifest.update(
            history={"groups": [{"points": [dict(point)]}]},
            events={"events": [{"source": dict(point, sourceKind="point")}]},
            pidLoops=[dict(enabled=True, pv=address(), out=address(offset="41"),
                           sp=dict(source="device", address=address("P1", "13")))],
            recipes=[dict(recipeId="recipe.with.dots", parameters=[dict(fieldName="heat")],
                          records=[dict(values={"heat": "ordinary recipe value"})],
                          plcTargets=[dict(deviceId="P1", mappings=[dict(fieldName="heat")])])],
        )
        self.docs[self.state] = dict(projectId="test-1", pageId="operate", template="operate", points={"read": "sensor"})
        self.view["bindings"] = [dict(controlId="meter", propertyName="value", variableId="RECIPE.recipe.with.dots.current.heat")]
        self.assertEqual(self.scan(), [])

        self.device["points"][0]["pointId"] = "replacement"
        self.manifest["pidLoops"][0]["sp"]["address"]["deviceId"] = "unknown"
        self.manifest["recipes"][0]["parameters"][0]["fieldName"] = "temperature"
        rows = self.scan()
        self.assertEqual({(row["code"], tuple(row["pathComponents"])) for row in rows}, {
            ("missing_pointId", ("history", "groups", 0, "points", 0, "pointId")),
            ("missing_pointId", ("events", "events", 0, "source", "pointId")),
            ("missing_pointId", ("points", "read")),
            ("missing_deviceId", ("pidLoops", 0, "sp", "address", "deviceId")),
            ("missing_recipeField", ("recipes", 0, "records", 0, "values", "heat")),
            ("missing_recipeField", ("recipes", 0, "plcTargets", 0, "mappings", 0, "fieldName")),
        })
        self.assertTrue(all(r["severity"] == "error" for r in rows))

    def test_actions_only_report_typed_targets_and_preserve_context(self):
        self.widget["props"]["interactions"] = {"events": [dict(id="run", steps=[
            step("page.navigate", target="missing_page"),
            step("control.update", target="missing_control"),
            step("event.invoke", eventId="missing_event"),
            step("recipe.manage", recipeId="missing_recipe"),
            step("window.open", targetKind="system", target="system.recipe.management"),
            step("user.login", password={"sourceType": "constant", "constant": {"value": {
                "deviceId": "secret-value", "segment": "secret-value", "address": "secret-value",
                "targetControlId": "secret-value",
            }}}),
        ])]}
        rows = self.scan()
        self.assertEqual({r["code"] for r in rows}, {"missing_pageId", "missing_widgetId", "missing_eventId", "missing_recipeId"})
        self.assertTrue(all((r["pageId"], r["widgetId"], r["path"]) == ("operate", "meter", "views/section/operate.tui") for r in rows))
        self.assertNotIn("secret-value", json.dumps(rows))

    def test_window_arguments_resolve_destination_controls(self):
        dest = self.page.with_name("popup.tui")
        self.docs[dest] = dict(ui_code="popup", widgets=[dict(widgetId="selection", widgetType="label")])
        self.widget["props"]["interactions"] = {"events": [dict(id="open", steps=[
            step("window.open", targetKind="user", target="popup", arguments=[
                {"targetControlId": "selection", "value": {"sourceType": "controlProperty",
                                                           "controlProperty": {"controlId": "meter"}}},
                {"targetControlId": "meter"},
            ]),
        ])]}
        rows = self.scan()
        self.assertEqual([(row["target"], row["pathComponents"][-3:]) for row in rows],
                         [({"widgetId": "meter"}, ["arguments", 1, "targetControlId"])])

    def test_duplicate_points_are_indexed_and_report_ambiguity(self):
        self.docs[self.devices / "P2.json"] = dict(deviceId="P2", points=list(self.device["points"]))
        self.view["bindings"] = [dict(controlId="meter", propertyName="value", variableId="sensor")]
        self.assertEqual({(r["code"], r["severity"]) for r in self.scan()},
                         {("duplicate_point_id", "error"), ("ambiguous_point_id", "review")})


if __name__ == "__main__":
    unittest.main()
