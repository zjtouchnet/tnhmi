"""Exercise native point relink plans without writing a project or running devices."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_relink import plan


def point(ident, coordinate, segment="D", kind="UINT16", access="readWrite", **extra):
    return dict(pointId=ident, address=coordinate, segment=segment, dataType=kind,
                length=1, accessMode=access, **extra)


def address(device="A", coordinate="4", segment="D", **extra):
    return dict(deviceId=device, address=coordinate, segment=segment, type="UINT16", length=1, **extra)


def widget(ident, kind="label", **props):
    return dict(widgetId=ident, widgetType=kind, props=props)


def series(ident, binding):
    return dict(id=ident, binding=dict(readDevice=binding, source=dict(type="UINT16", length=1)))


def page_binding(cid, ident):
    return dict(controlId=cid, propertyName="value", variableId=ident)


class PointRelinkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path.cwd().resolve()/"test_relink_snapshot"
        self.manifest = self.root/"project.tnp"
        self.devices = self.root/"drivers"
        self.page = self.root/"view/cells/overview.tui"
        self.docs = {
            self.manifest: dict(projectId="line", paths=dict(pages="view", devices="drivers")),
            self.devices/"A.json": dict(deviceId="A", points=[point("a", "4"), point("a2", "40")]),
            self.devices/"B.json": dict(deviceId="B", points=[point("b", "8"), point("other", "4")]),
            self.devices/"local_hmi.json": dict(deviceId="0", points=[point("L1", "1", "LW"), point("L2", "2", "LW")]),
            self.page: dict(ui_code="overview", widgets=[]),
        }

    def run_plan(self, mapping=None):
        return plan(self.docs, self.manifest, self.devices, mapping or {"a": "b"})

    def apply(self, edits, path):
        result = copy.deepcopy(self.docs[path])
        for edit in edits.get(path, []):
            node = result
            *parents, field = edit["pathComponents"]
            for key in parents:
                node = node[key]
            self.assertEqual(edit["oldValue"], node[field])
            self.assertEqual(edit["op"], "replace")
            node[field] = edit["newValue"]
        return result

    def test_configured_outputs_relink_only_selected_live_paths(self):
        def event(action, config, enabled=True):
            return dict(enabled=enabled, steps=[dict(actionType=action, parameters=dict(config=config))])
        a = dict(sourceType="deviceVariable", deviceVariable=address())
        literal = dict(sourceType="constant", constant=copy.deepcopy(a))
        http = dict(parameters=[dict(source=a), dict(source=literal)],
                    resultMappings=[dict(targetType="deviceVariable", targetAddress=address())])
        sql = dict(parameters=[dict(source="address", address=address())], writeTargets=False,
                   outputs=[dict(targetType="address", targetAddress=address())])
        self.docs[self.page]["widgets"] = [widget("send", "button", interactions=dict(schemaVersion=2, events=[
            event("remote.http.call", http), event("remote.database.query", sql),
            event("remote.http.call", copy.deepcopy(http), False)]))]
        before = copy.deepcopy(self.docs)
        edits, reviews = self.run_plan()
        self.assertEqual(self.docs, before)
        self.assertTrue(reviews)
        changed = self.apply(edits, self.page)["widgets"][0]["props"]["interactions"]["events"]
        first, second, disabled = [e["steps"][0]["parameters"]["config"] for e in changed]
        self.assertEqual(first["parameters"][0]["source"]["deviceVariable"]["address"], "8")
        self.assertEqual(first["parameters"][1]["source"], literal)
        self.assertEqual(first["resultMappings"][0]["targetAddress"]["deviceId"], "B")
        self.assertEqual(second["parameters"][0]["address"]["address"], "8")
        self.assertEqual(second["outputs"], sql["outputs"])
        self.assertEqual(disabled, http)

    def test_native_multidevice_references_and_unrelated_fields(self):
        exact = address(enabled=True, pointId="a", userLabel="4")
        action = dict(id="act", actionType="variable.write", parameters={"target": address(),
            "write.algorithm": {"type": "deviceVariableSource", "config": {
                "valueSource": {"sourceType":"deviceVariable", "deviceVariable": address()}}}})
        self.docs[self.page].update(widgets=[widget("raw", readDevice=exact,
            dataBindingConfig=dict(source=address(pointId="a", bytes="BA"))),
            widget("other", readDevice=address(device="B", enabled=True)),
            widget("shared", "edit", readDevice=address(enabled=True),
                   writeDevice=address(enabled=True, useDiffAddress=False)),
            widget("trend", "chart", chartBindings=[series("series", address(enabled=True))]),
            widget("grid", "grid", gridBindings=[series("cell", address(enabled=True))],
                   gridBindingCells=[dict(field="field", row=1, bindingId="cell")]),
            widget("cmd", "button", interactions=dict(events=[dict(steps=[action])])),
            widget("descriptor"), widget("bare"), widget("local"), widget("independent", "edit",
                readDevice=address(enabled=True), writeDevice=address(enabled=True, useDiffAddress=True))],
            bindings=[page_binding("descriptor", "EXTERNAL:A|D|4|UINT16|1"), page_binding("bare", "a"),
                      page_binding("local", "LW1"), page_binding("independent", "other")])
        alarm = dict(source=dict(sourceKind="point", deviceId="A", pointId="a"),
                     trigger=dict(valueMode="dynamic_address", source=address()),
                     notification=address(enabled=True))
        self.docs[self.manifest].update(events=dict(events=[alarm]), history=dict(groups=[
            dict(points=[dict(deviceId="0", pointId="L1", enabled=True)])]),
            pidLoops=[dict(pv=address(), out=address(), sp=dict(source="device", address=address()),
                           mode=dict(enabled=True, address=address()), manualOutput=dict(enabled=True, address=address()),
                           statusOutput=dict(enabled=True, address=address()))])
        self.docs[self.page.with_suffix(".lua")] = b'ui:readByID("a")'
        before = copy.deepcopy(self.docs)
        edits, reviews = self.run_plan({"a": "b", "L1": "L2"})
        self.assertEqual([], reviews)
        self.assertEqual(before, self.docs)
        self.assertEqual({self.manifest, self.page}, set(edits))
        result = self.apply(edits, self.page)
        widgets = {row["widgetId"]: row["props"] for row in result["widgets"]}
        self.assertEqual(address(device="B", coordinate="8", enabled=True, pointId="b", userLabel="4"),
                         widgets["raw"]["readDevice"])
        self.assertEqual(address(device="B", coordinate="8", pointId="b", bytes="BA"),
                         widgets["raw"]["dataBindingConfig"]["source"])
        self.assertEqual("4", widgets["other"]["readDevice"]["address"])
        self.assertEqual("8", widgets["shared"]["readDevice"]["address"])
        self.assertEqual("4", widgets["shared"]["writeDevice"]["address"])
        self.assertEqual("4", widgets["independent"]["readDevice"]["address"])
        self.assertEqual("8", widgets["independent"]["writeDevice"]["address"])
        self.assertEqual("8", widgets["trend"]["chartBindings"][0]["binding"]["readDevice"]["address"])
        self.assertEqual("8", widgets["grid"]["gridBindings"][0]["binding"]["readDevice"]["address"])
        params = widgets["cmd"]["interactions"]["events"][0]["steps"][0]["parameters"]
        self.assertEqual("B", params["target"]["deviceId"])
        self.assertEqual("B", params["write.algorithm"]["config"]["valueSource"]["deviceVariable"]["deviceId"])
        self.assertEqual(["EXTERNAL:B|D|8|UINT16|1", "b", "LW2", "other"],
                         [row["variableId"] for row in result["bindings"]])
        result = self.apply(edits, self.manifest)
        alarm = result["events"]["events"][0]
        self.assertEqual("b", alarm["source"]["pointId"])
        self.assertEqual("8", alarm["trigger"]["source"]["address"])
        self.assertEqual("8", alarm["notification"]["address"])
        self.assertEqual("L2", result["history"]["groups"][0]["points"][0]["pointId"])
        self.assertEqual("8", result["pidLoops"][0]["out"]["address"])

    def test_rejects_ambiguous_layout_permissions_and_disabled_endpoints(self):
        self.docs[self.page]["widgets"] = [widget("value", readDevice=address(enabled=True))]
        source = self.docs[self.devices/"A.json"]
        dest = self.docs[self.devices/"B.json"]
        source["points"].append(point("alias", "4"))
        edits, reviews = self.run_plan()
        self.assertEqual({}, edits)
        self.assertEqual("ambiguous_address", reviews[0]["code"])
        source["points"].pop()
        dest["points"].append(point("alias", "8"))
        edits, reviews = self.run_plan()
        self.assertEqual({}, edits)
        self.assertEqual("ambiguous_destination_address", reviews[0]["code"])
        dest["points"].pop()
        dest["points"][0]["accessMode"] = "read"
        with self.assertRaisesRegex(ValueError, "incompatible_point_access"):
            self.run_plan()
        dest["points"][0].update(accessMode="readWrite", dataType="INT16")
        with self.assertRaisesRegex(ValueError, "incompatible_point_layout"):
            self.run_plan()
        dest["points"][0]["dataType"] = "UINT16"
        dest["enabled"] = False
        with self.assertRaisesRegex(ValueError, "disabled_mapping_device"):
            self.run_plan()
        with self.assertRaisesRegex(ValueError, "unresolved_mapping_point"):
            self.run_plan({"A": "b"})

    def test_disjoint_bit_fields_keep_unique_matches(self):
        self.docs[self.devices/"A.json"]["points"][0]["fields"] = dict(bit_start="2")
        self.docs[self.devices/"A.json"]["points"].append(point("other-bit", "4", fields=dict(bit_start="3")))
        self.docs[self.devices/"B.json"]["points"][0]["fields"] = dict(bit_start="2")
        self.docs[self.page]["widgets"] = [widget("field", readDevice=address(enabled=True, bitStart=2)),
                                          widget("other", readDevice=address(enabled=True, bitStart=3))]
        edits, reviews = self.run_plan()
        self.assertEqual([], reviews)
        result = self.apply(edits, self.page)
        self.assertEqual(["8", "4"], [row["props"]["readDevice"]["address"] for row in result["widgets"]])

    def test_guarded_references_and_whole_recipe_target(self):
        self.docs[self.page]["widgets"] = [widget("inherited", readDevice=address(enabled=True)),
                                          widget("override", readDevice=address(enabled=True))]
        self.docs[self.root/".tn-ai/templates/overview.json"] = dict(projectId="line", template="template",
            pageId="overview", points=dict(pressure="a"), overrides=[["page", "widgets", "override", "props", "readDevice"]])
        self.docs[self.root/"simulation.json"] = dict(simulations=[address()])
        self.docs[self.devices/"A.json"]["members"] = [dict(memberId="member", pointId="a")]
        self.docs[self.manifest]["recipes"] = [dict(parameters=[dict(fieldName="one", dataType="UINT16")],
            plcTargets=[dict(deviceId="A", addressMode="individual", transferMode="direct",
                             mappings=[dict(fieldName="one", segment="D", address="4", dataLength=1)])])]
        edits, reviews = self.run_plan()
        self.assertEqual({}, edits)
        self.assertEqual({"template_binding", "simulation_binding", "device_association", "unsupported_recipe_mapping"},
                         {row["code"] for row in reviews})
        self.assertEqual(["widgets", 0, "props", "readDevice"],
                         next(row["pathComponents"] for row in reviews if row["path"].endswith(".tui")))
        edits, _ = self.run_plan({"a": "a2"})
        recipe = self.apply(edits, self.manifest)["recipes"][0]
        self.assertEqual("40", recipe["plcTargets"][0]["mappings"][0]["address"])
        self.docs[self.manifest]["recipes"][0]["plcTargets"][0]["addressMode"] = "continuous"
        edits, reviews = self.run_plan({"a": "a2"})
        self.assertNotIn(self.manifest, edits)
        self.assertIn("unsupported_recipe_target", {row["code"] for row in reviews})

    def test_reviews_history_duplicates_and_conflicting_mirror(self):
        self.docs[self.manifest]["history"] = dict(groups=[dict(points=[dict(deviceId="0", pointId="L1")]),
                                                           dict(points=[dict(deviceId="0", pointId="L2")])])
        self.docs[self.page]["widgets"] = [widget("conflict", readDevice=address(enabled=True),
                                                  dataBindingConfig=dict(source=dict(pointId="other")))]
        edits, reviews = self.run_plan({"a": "b", "L1": "L2"})
        self.assertEqual({}, edits)
        self.assertEqual({"binding_mirror_conflict", "invalid_history_destination"}, {row["code"] for row in reviews})

    def test_unused_mapping_returns_no_json_hits(self):
        self.assertEqual(({}, []), self.run_plan())

    def test_used_reports_only_sources_with_planned_replacements(self):
        self.docs[self.page]["widgets"] = [widget("active", readDevice=address(enabled=True)),
                                          widget("inactive", readDevice=address("0", "1", "LW", enabled=False))]
        used = {"external-agent-match"}
        edits, reviews = plan(self.docs, self.manifest, self.devices, {"a": "b", "L1": "L2"}, used=used)
        self.assertEqual({"external-agent-match", "a"}, used)
        self.assertEqual({self.page}, set(edits))
        self.assertEqual(["unsupported_page_binding"], [row["code"] for row in reviews])

    def test_native_special_selectors_request_review(self):
        self.docs[self.page]["widgets"] = [widget("safety", security=dict(enableByValue=True, enableDeviceId="A",
            enableSegment="D", enableAddress="4", enableType="UINT16")), widget("old", events=[dict(actions=[
                dict(type="controlConfig", params=dict(items=[dict(vType="dc", value1="A", value2="D", value3="4",
                    value4="UINT16")])), dict(type="writeWord", params=dict(address="LW1"))])]),
            widget("motion", animations=dict(rotate=dict(enabled=True, params=dict(driveMode="continuous"),
                                                         binding=address(coordinate="3"))))]
        edits, reviews = self.run_plan({"a": "b", "L1": "L2"})
        self.assertEqual({}, edits)
        self.assertEqual(4, len(reviews))
        self.assertEqual({"unsupported_page_binding"}, {row["code"] for row in reviews})


if __name__ == "__main__":
    unittest.main()
