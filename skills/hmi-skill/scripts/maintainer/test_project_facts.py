"""In-memory native fragments for the offline semantic fact extractor."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_facts import extract


def address(offset, **fields):
    return dict(deviceId="P1", segment="4x", address=str(offset), type="UINT16", length=1, **fields)


def widget(identifier, kind, **props):
    return dict(widgetId=identifier, widgetType=kind, props=props)


def step(action, **params):
    return dict(actionType=action, parameters=params)


def event(*steps, enabled=True):
    return dict(enabled=enabled, trigger=dict(type="click"), steps=list(steps))


def at(rows, *path):
    return [r for r in rows if r["pathComponents"] == list(path)]


class ProjectFactTests(unittest.TestCase):
    def test_widget_scope_addresses_and_override_order(self):
        page = dict(ui_code="work", widgets=[None,
            widget("editor", "edit", readDevice=address(1, enabled=True),
                   writeDevice=dict(enabled=True, useDiffAddress=False)),
            widget("chart", "chart", chartBindings=[False,
                   dict(id="pressure", binding=dict(readDevice=address(2, enabled=True)))]),
            widget("grid", "grid", gridBindings=[dict(id="rate", binding=dict(readDevice=address(3, enabled=True)))]),
            widget("disabled", "label", readDevice=address(99, enabled=False)),
        ], bindings=[None,
            dict(controlId="editor", propertyName="value", variableId="old"),
            dict(controlId="editor", propertyName="value", variableId="LW0042"),
            dict(controlId="chart", propertyName="chart.binding.pressure", variableId="EXTERNAL:P1|4x|9|UINT16|1"),
            dict(controlId="grid", propertyName="grid.binding.rate", variableId="RECIPE.part.recipe.current.rate"),
            dict(controlId="grid", propertyName="value", variableId="LSYSVAR.Value"),
        ])
        saved = deepcopy(page)
        result = extract("pages/work.tui", "page", page)
        self.assertEqual(page, saved)
        nodes, links = result["nodes"], result["links"]
        self.assertEqual(nodes[1], dict(kind="widget", id="editor", name="editor", pageId="work",
                                        widgetType="edit", pathComponents=["widgets", 1, "widgetId"]))
        old = at(links, "widgets", 1, "props", "readDevice")[0]
        self.assertTrue(old["review"])
        self.assertEqual(old["target"]["address"], "1")
        write = at(links, "widgets", 1, "props", "writeDevice")[0]
        self.assertEqual(write["relation"], "write")
        self.assertEqual(write["target"], old["target"])
        self.assertNotIn("review", write)
        self.assertEqual(at(links, "bindings", 1, "variableId")[0]["target"], dict(kind="point", id="old"))
        self.assertTrue(at(links, "bindings", 1, "variableId")[0]["review"])
        self.assertEqual(at(links, "bindings", 2, "variableId")[0]["target"],
                         dict(kind="address", deviceId="0", segment="LW", address="42"))
        self.assertTrue(at(links, "widgets", 2, "props", "chartBindings", 1, "binding", "readDevice")[0]["review"])
        self.assertEqual(at(links, "bindings", 3, "variableId")[0]["target"]["address"], "9")
        self.assertEqual(at(links, "bindings", 4, "variableId")[0]["target"], dict(kind="recipe", id="part.recipe"))
        self.assertEqual(at(links, "bindings", 5, "variableId"), [])
        self.assertFalse(any(link["source"]["id"] == "disabled" and not link.get("review") for link in links))

    def test_actions_navigation_value_sources_and_constants(self):
        stale = address(88, targetControlId="private-value")
        route = step("page.navigate", target="popup", navigationMode="tab", tabControlId="tabs",
                     arguments=[{"targetControlId": "dest", "value": {"sourceType": "controlProperty",
                                   "controlProperty": {"controlId": "meter"}, "deviceVariable": stale}}])
        phase = step("flow.condition", condition=dict(sourceType="deviceVariable", deviceVariable=address(2)),
                     thenSteps=[step("variable.write", target=address(3))])
        update = step("control.update", target="meter", value={"sourceType": "constant", "constant": {
            "value": {"sourceType": "deviceVariable", "deviceVariable": stale}}})
        logged = step("session.login.silent", password=dict(sourceType="constant", constant=dict(value="private-value")))
        action = step("variable.write", target=address(4), **{"write.algorithm": dict(type="toggle01")})
        action.update(execution=dict(onError="errorBranch"), branches=dict(error=dict(
            steps=[step("page.navigate", target="failure")])))
        page = dict(ui_code="cell", lifecycle=dict(initScriptBase64="private-value"), widgets=[
            widget("trigger", "button", **{"target.type": "page", "target.ref": "legacy"},
                   interactions=dict(schemaVersion=2, events=[event(route, phase, update, logged, action,
                       step("window.open", targetKind="system", target="system.page"),
                       step("recipe.manage", recipeId="batch")),
                       event(step("variable.write", target=address(5)), enabled=False)])),
            widget("meter", "edit", text="private-value"),
        ])
        result = extract("views/area/cell.tui", "page", page)
        links = result["links"]
        self.assertNotIn("private-value", json.dumps(result))
        self.assertFalse(any(r["target"].get("address") == "88" or r["target"].get("id") == "system.page" for r in links))
        expected = {
            ("navigate", "page", "popup", None, False), ("navigate", "page", "legacy", None, True),
            ("navigate", "page", "failure", None, True), ("uses", "widget", "tabs", "cell", False),
            ("read", "widget", "meter", "cell", False), ("write", "widget", "dest", "popup", False),
            ("write", "widget", "meter", "cell", False), ("uses", "recipe", "batch", None, False),
        }
        self.assertEqual({(r["relation"], r["target"]["kind"], r["target"]["id"], r["target"].get("pageId"),
                           r.get("review", False)) for r in links if "id" in r["target"]}, expected)
        self.assertEqual({(r["relation"], r["target"]["address"], r.get("review", False)) for r in links
                          if r["target"]["kind"] == "address"},
                         {("read", "2", False), ("write", "3", True), ("read", "4", False),
                          ("write", "4", False), ("write", "5", True)})

    def test_external_action_copy_and_inactive_references(self):
        from widget_round import _copy_references, check_removals
        params = dict(parameters=[dict(source="control", controlId="filter")],
                      gridTarget="list", fillGrid=True, writeTargets=False,
                      outputs=[dict(targetControlId="text"), dict(targetType="address", targetAddress=address(17))])
        http = dict(parameters=[dict(source=dict(sourceType="controlProperty", controlProperty=dict(controlId="filter")))],
                    resultMappings=[dict(targetType="chart", targetChartId="plot"),
                                    dict(targetType="grid", targetGridId="list"),
                                    dict(targetType="controlProperty", targetControlId="text")])
        literal = dict(sourceType="constant", constant=dict(value="private"))
        mutation = dict(assignments=[dict(valueSource=literal, output=dict(targetType="controlProperty",
                                                                          controlProperty=dict(controlId="text")))])
        trigger = event(step("remote.database.query", config=params), step("remote.http.call", config=http),
                        step("remote.database.visual_insert", config=mutation),
                        step("system.action", config=dict(actionId="action.file.select", arguments=dict(output_control="text"))),
                        step("window.close", target="stale"))
        trigger["id"] = "run"
        owner = widget("run", "button", interactions=dict(schemaVersion=2, events=[trigger]))
        page = dict(ui_code="line", widgets=[owner])
        rows = extract("views/line.tui", "page", page)["links"]
        self.assertEqual(sum(r.get("review", False) for r in rows), 2)
        self.assertEqual(len(rows), 10)
        self.assertNotIn("private", json.dumps(rows))
        self.assertNotIn("stale", json.dumps(rows))
        with self.assertRaises(ValueError):
            check_removals(json.dumps(page).encode(), b"", ["plot"])
        remap = {k:k+"_2" for k in ("list", "filter", "text", "plot")}
        _copy_references([owner], remap, across=True)
        copied = extract("views/line.tui", "page", page)["links"]
        ids = lambda links: [r["target"]["id"] for r in links if r["target"]["kind"] == "widget"]
        self.assertEqual(ids(copied), [remap[k] for k in ids(rows)])
        self.assertEqual(len(ids(copied)), 9)

    def test_manifest_feature_nodes_and_selected_binding_modes(self):
        doc = dict(projectId="plant", homePageId="start",
            history=dict(groups=[dict(groupId="log", points=[False, dict(deviceId="P1", pointId="sensor")])]),
            events=dict(events=[dict(eventId="overheat", name="Temperature", source=dict(deviceId="P1", pointId="sensor"),
                                    trigger=dict(valueMode="fixed", source=address(99)),
                                    notification=address(20, enabled=True), message="private-value")]),
            pidLoops=[dict(id="controller", enabled=False, pv=address(3), out=address(4),
                           sp=dict(source="constant", value="private-value", address=address(99)),
                           mode=dict(enabled=True, address=address(5)))],
            recipes=[dict(recipeId="batch", description="private-value", records=[{"values": {"field": "private-value"}}],
                          plcTargets=[dict(deviceId="P1", addressMode="individual", transferMode="direct",
                                           verifyAfterWrite=False, startSegment="4x", startAddress="99",
                                           mappings=[dict(segment="4x", address="8", direction="write")])])])
        result = extract("plant.tnp", "manifest", doc)
        self.assertEqual([(row["kind"], row["id"]) for row in result["nodes"]], [
            ("project", "plant"), ("history", "log"), ("alarm", "overheat"), ("pid", "controller"), ("recipe", "batch")])
        links = result["links"]
        self.assertEqual(links[0]["target"], dict(kind="page", id="start"))
        self.assertEqual(at(links, "history", "groups", 0, "points", 1)[0]["target"],
                         dict(kind="point", id="sensor", deviceId="P1"))
        self.assertTrue(all(r.get("review") for r in links if r["source"]["kind"] == "pid"))
        self.assertEqual(at(links, "recipes", 0, "plcTargets", 0, "mappings", 0)[0]["relation"], "write")
        self.assertFalse(any(r["target"].get("address") == "99" for r in links))
        self.assertNotIn("private-value", json.dumps(result))

    def test_device_template_and_simulation_ignore_other_content(self):
        device = extract("equipment/P1.json", "device", dict(deviceId="P1", displayName="Primary PLC", name="plc",
            endpoint=dict(password="private-value"), members=[dict(pointId="temp")],
            points=[False, dict(pointId="temp", displayName="Temperature", name="temp_raw", segment="4x", address=3,
                                fields=dict(sender="private-value"), script="private-value")]))
        template = extract(".tn-ai/templates/work.json", "template", dict(pageId="work", projectId="plant",
            template="model", sources=dict(signal="old"), points=dict(signal="temp"), labels=dict(secret="private-value")))
        simulation = extract("simulation.json", "simulation", dict(simulations=[None, address(3, defaultValue="private-value")]))
        self.assertEqual(device["nodes"][0]["alias"], "plc")
        self.assertEqual(device["nodes"][1], dict(kind="point", id="temp", name="Temperature", alias="temp_raw",
                         pathComponents=["points", 1, "pointId"], deviceId="P1", segment="4x", address="3"))
        self.assertEqual(template["nodes"][0]["projectId"], "plant")
        self.assertEqual([(r["source"]["kind"], r["target"]["kind"], r["target"]["id"]) for r in template["links"]], [
            ("page", "template", "work"), ("template", "page", "model"), ("template", "point", "old"),
            ("template", "point", "temp")])
        self.assertEqual(simulation["links"][0]["pathComponents"], ["simulations", 1])
        self.assertEqual(simulation["links"][0]["target"]["address"], "3")
        self.assertNotIn("private-value", json.dumps([device, template, simulation]))

    def test_invalid_fragments_are_empty(self):
        self.assertEqual(extract("page.tui", "page", []), dict(nodes=[], links=[]))
        self.assertEqual(extract(".tn-ai/templates/other.json", "template", dict(pageId="work", template="base")),
                         dict(nodes=[], links=[]))

    def test_native_pipe_and_callable_control_targets_stay_on_the_page(self):
        invoke = event(step("event.invoke", eventId="accept"))
        accept = dict(id="accept", callable=True, steps=[])
        scene = dict(statusSource=dict(sourceType="deviceVariable", deviceVariable=address(9)))
        page = dict(ui_code="process", widgets=[
            widget("caller", "button", interactions=dict(schemaVersion=2, events=[invoke])),
            widget("owner", "button", interactions=dict(schemaVersion=2, events=[accept])),
            widget("pipe1", "pipe", **{"pipe.connections": {"start": {"peer_id": "pipe2", "peer_endpoint": "end"}},
                                       "pipe.connection_peer_id": "stale"}),
            widget("pipe2", "pipe"),
            widget("scene", "scene3d", **{"scene3d.instances": [{"statusSource": scene["statusSource"]}]}),
        ])
        links = extract("views/process.tui", "page", page)["links"]
        self.assertEqual([(r["relation"], r["target"]["id"], r["target"]["pageId"]) for r in links
                          if r["target"]["kind"] == "widget"],
                         [("invokes", "owner", "process"), ("uses", "pipe2", "process")])
        self.assertEqual(at(links, "widgets", 4, "props", "scene3d.instances", 0, "statusSource", "deviceVariable")[0]
                         ["target"]["address"], "9")


if __name__ == "__main__":
    unittest.main()
