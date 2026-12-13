"""Exact object locations and selection against saved project snapshots."""

import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build, put

import hmi_tasks as io
from object_catalog import Catalog
from project_changes import Snapshot


class ObjectCatalogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "line"
        self.manifest = build(self.root, pages=2)
        self.home = self.root / "pages/home.tui"
        self.nested = self.root / "pages/area/unit_1.tui"
        self.device = self.root / "device/local_hmi.json"
        self.nested.with_suffix(".lua").write_bytes(b'-- keep-private nested source\n')
        self.nested.with_name("unpaired.lua").write_bytes(b'-- keep-private unpaired source\n')

        project = io.read_json(self.manifest)
        project["history"]["groups"] = [dict(groupId="archive", displayName="History")]
        project["events"]["events"] = [dict(eventId="high_pressure", displayName="Alarm")]
        project["pidLoops"] = [dict(id="inlet_pid", displayName="Inlet")]
        project["recipes"] = [dict(recipeId="wash", displayName="Wash")]
        project["security"]["roles"] = [dict(roleId="operator", rightLevel=3)]
        project["security"]["permissions"] = [
            dict(permissionId="open_home", roleId="operator", targetKind="page", pageId="home", rightLevel=3),
            dict(permissionId="read_title", roleId="operator", targetKind="control", pageId="unit_1",
                 controlId="title_label", rightLevel=3),
        ]
        project["security"]["users"] = [dict(userId="keep-private-account", userName="keep-private-user",
                                             password="keep-private-value")]
        put(self.manifest, project)

        templates = self.root / ".tn-ai/templates"
        templates.mkdir(parents=True)
        put(templates / "unit_1.json", dict(projectId=project["projectId"], pageId="unit_1", template="home"))
        put(templates / "other.json", dict(projectId="other", pageId="other", template="home"))
        put(self.root / "simulation.json", dict(schemaVersion=1, simulations=[
            dict(deviceId="0", segment="LW", address="0", defaultValue="keep-private-config")]))
        device = io.read_json(self.device)
        device["connection"] = dict(password="keep-private-device")
        put(self.device, device)
        self.remote = self.device.with_name("line-bus.json")
        put(self.remote, dict(device, deviceId="bus"))

    def catalog(self):
        return Catalog(Snapshot(self.manifest))

    def test_all_kinds_locate_the_object_itself(self):
        snapshot = Snapshot(self.manifest)
        catalog = Catalog(snapshot)
        cases = [
            ("project", "project.offline-demo", {}, "line.tnp", [], "projectId"),
            ("page", "unit_1", {}, "pages/area/unit_1.tui", [], "ui_code"),
            ("widget", "title_label", {"pageId": "unit_1"}, "pages/area/unit_1.tui",
             ["widgets", 0], "widgetId"),
            ("script", "unit_1", {}, "pages/area/unit_1.lua", [], None),
            ("device", "0", {}, "device/local_hmi.json", [], "deviceId"),
            ("point", "1001", {"deviceId": "0"}, "device/local_hmi.json", ["points", 0], "pointId"),
            ("history", "archive", {}, "line.tnp", ["history", "groups", 0], "groupId"),
            ("alarm", "high_pressure", {}, "line.tnp", ["events", "events", 0], "eventId"),
            ("pid", "inlet_pid", {}, "line.tnp", ["pidLoops", 0], "id"),
            ("recipe", "wash", {}, "line.tnp", ["recipes", 0], "recipeId"),
            ("template", "unit_1", {}, ".tn-ai/templates/unit_1.json", [], "pageId"),
            ("simulation", "simulation", {}, "simulation.json", [], None),
            ("role", "operator", {}, "line.tnp", ["security", "roles", 0], "roleId"),
            ("permission", "open_home", {}, "line.tnp", ["security", "permissions", 0], "permissionId"),
        ]
        self.assertEqual({row["target"]["kind"] for row in catalog.rows}, {case[0] for case in cases})
        for kind, identifier, scope, path, base, id_key in cases:
            with self.subTest(kind=kind):
                target = dict(kind=kind, id=identifier, **scope)
                row = catalog.resolve(target)
                self.assertEqual(set(row), {"target", "path", "base", "name"})
                self.assertEqual((row["target"], row["path"], row["base"]), (target, path, base))
                self.assertTrue(row["name"])
                node = snapshot.documents[self.root / path]
                for part in base:
                    node = node[part]
                if id_key is not None:
                    self.assertEqual(node[id_key], identifier)
                elif kind == "script":
                    self.assertIsInstance(node, bytes)
                else:
                    self.assertIn("simulations", node)
        scripts = {row["path"] for row in catalog.rows if row["target"]["kind"] == "script"}
        self.assertEqual(scripts, {"pages/home.lua", "pages/area/unit_1.lua"})
        self.assertTrue(any(edge["path"] == "pages/home.lua" for edge in catalog.graph.edges))
        self.assertNotIn("keep-private", json.dumps(catalog.rows))
        self.assertNotIn(str(self.root), json.dumps(catalog.rows))
        snapshot.verify(snapshot.hashes)

    def test_explicit_ids_and_scopes(self):
        catalog = self.catalog()
        self.assertEqual(catalog.resolve(dict(kind="widget", id="title_label", pageId="home"))["path"],
                         "pages/home.tui")
        self.assertEqual(catalog.resolve(dict(kind="point", id="1001", deviceId="bus"))["path"],
                         "device/line-bus.json")
        invalid = [None, [], dict(kind=[], id="home"), dict(kind="widget", id="title_label"),
                   dict(kind="point", id="1001"), dict(kind="page", id="home", pageId="home"),
                   dict(kind="widget", id="title_label", pageId="home", deviceId="bus"),
                   dict(kind="point", id=1001, deviceId="0"), dict(kind="user", id="keep-private-user")]
        unknown = [dict(kind="page", id="HOME"), dict(kind="page", id="hom"),
                   dict(kind="page", id="首页"), dict(kind="page", id=" home "),
                   dict(kind="widget", id="title_label", pageId="HOME"),
                   dict(kind="point", id="1001", deviceId="local_hmi"),
                   dict(kind="script", id="unpaired"), dict(kind="template", id="other")]
        for targets, code in ((invalid, "invalid_target"), (unknown, "unknown_target")):
            for target in targets:
                with self.subTest(target=target), self.assertRaises(io.TaskError) as error:
                    catalog.resolve(target)
                self.assertEqual(error.exception.code, code)
                self.assertNotIn("keep-private", str(error.exception))

    def test_duplicates_case_collisions_and_ambiguous_owners(self):
        device = io.read_json(self.remote)
        put(self.remote.with_name("duplicate.json"), dict(device, deviceId="BUS", points=[]))
        page = io.read_json(self.home)
        put(self.nested, dict(page, ui_code="HOME", widgets=[]))
        widget = page["widgets"][0]
        page["widgets"].append(dict(widget, widgetId="TITLE_LABEL"))
        put(self.home, page)
        project = io.read_json(self.manifest)
        project["events"]["events"].extend(project["events"]["events"])
        project["security"]["roles"].append(dict(roleId="Operator", rightLevel=3))
        project["security"]["permissions"].append(
            dict(permissionId="ambiguous_title", roleId="operator", targetKind="control",
                 pageId="home", controlId="description_label", rightLevel=3))
        put(self.manifest, project)

        catalog = self.catalog()
        targets = [dict(kind="widget", id="title_label", pageId="home"),
                   dict(kind="widget", id="description_label", pageId="home"),
                   dict(kind="point", id="1001", deviceId="bus"), dict(kind="script", id="HOME"),
                   dict(kind="page", id="home"), dict(kind="page", id="HoMe"),
                   dict(kind="alarm", id="high_pressure"), dict(kind="role", id="operator")]
        for target in targets:
            with self.subTest(target=target), self.assertRaises(io.TaskError) as error:
                catalog.resolve(target)
            self.assertEqual(error.exception.code, "ambiguous_target")
        ambiguous = [edge for edge in catalog.graph.edges
                     if edge["relation"] == "targets" and edge["source"]["id"] == "ambiguous_title"]
        self.assertEqual(len(ambiguous), 1)
        self.assertTrue(ambiguous[0]["review"])

    def test_security_declarations_are_reachable_from_both_endpoints(self):
        project = io.read_json(self.manifest)
        project["security"]["permissions"].append(
            dict(permissionId="mismatched_role", roleId="OPERATOR", targetKind="page",
                 pageId="home", rightLevel=3))
        put(self.manifest, project)
        graph = self.catalog().graph
        edge_rows = [edge for edge in graph.edges if edge["relation"] in ("declares", "targets")]
        self.assertNotIn("keep-private", json.dumps(edge_rows))
        role_key = ("role", "", "operator")
        for identifier, destination, location in (
                ("open_home", ("page", "", "home"), ["security", "permissions", 0, "pageId"]),
                ("read_title", ("widget", "unit_1", "title_label"), ["security", "permissions", 1, "controlId"])):
            with self.subTest(permission=identifier):
                permission_key = ("permission", "", identifier)
                declares = set(graph.neighbors[role_key]) & set(graph.neighbors[permission_key])
                targets = set(graph.neighbors[permission_key]) & set(graph.neighbors[destination])
                self.assertEqual((len(declares), len(targets)), (1, 1))
                declaration = graph.edges[declares.pop()]
                self.assertEqual((declaration["relation"], declaration["source"]["kind"],
                                  declaration["target"]["id"]), ("declares", "role", identifier))
                target = graph.edges[targets.pop()]
                self.assertEqual((target["relation"], target["source"]["id"], target["pathComponents"]),
                                 ("targets", identifier, location))
                self.assertFalse(declaration.get("review"))
                self.assertFalse(target.get("review"))
        mismatch = [edge for edge in edge_rows
                    if edge["relation"] == "declares" and edge["target"]["id"] == "mismatched_role"]
        self.assertEqual(len(mismatch), 1)
        self.assertTrue(mismatch[0]["review"])

    def test_snapshot_is_stable_after_sources_change(self):
        snapshot = Snapshot(self.manifest)
        initial = Catalog(snapshot).rows
        page = io.read_json(self.home)
        put(self.home, dict(page, ui_code="renamed_home"))
        self.assertEqual(Catalog(snapshot).rows, initial)
        refreshed = self.catalog()
        self.assertEqual(refreshed.resolve(dict(kind="script", id="renamed_home"))["path"], "pages/home.lua")


if __name__ == "__main__":
    unittest.main()
