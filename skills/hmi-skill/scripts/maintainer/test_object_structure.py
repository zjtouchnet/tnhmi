"""Exercise guarded structural object edits on an isolated native project."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import file_round
import hmi
import hmi_tasks as io
from object_catalog import Catalog
from object_structure import compile_group, compile_structure
from project_changes import Snapshot
import workflow_checks
import workflow_merge


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def page_target(identifier):
    return dict(kind="page", id=identifier)


def widget_target(page_id, cid):
    return dict(kind="widget", id=cid, pageId=page_id)


def widget(kind, ref, y=280, **extra):
    return dict(type=kind, tempRef=ref, x=80, y=y, **extra)


def copy_source(page_id, cid, ref):
    return dict(target=widget_target(page_id, cid), tempRef=ref)


def append(text):
    return dict(op="appendText", newText=text)


class ObjectStructureTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix="hmi-object-structure-")
        self.addCleanup(workspace.cleanup)
        self.work = Path(workspace.name).resolve()
        self.root = self.work / "project"
        shutil.copytree(SCRIPTS.parent / "assets/starter", self.root)
        self.manifest = self.root / "project.tnp"
        self.home = self.root / "pages/home.tui"
        self.lua = self.home.with_suffix(".lua")

    def sources(self):
        return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def capture(self):
        snap = Snapshot(self.manifest)
        return snap, Catalog(snap)

    def exercise_round(self, snapshot, compiled, *, verify_saved=None):
        before = self.sources()
        tasks = [dict(id=op_id, checks=checks) for op_id, checks in compiled["checksById"].items()]
        files = workflow_merge.merge([dict(id="structure", files=compiled["files"])])
        args = SimpleNamespace(project=self.manifest, changes_file=self.work / "changes.json",
                               receipt=self.work / "receipt.json", command="apply")
        save(args.changes_file, dict(projectId=snapshot.documents[snapshot.manifest]["projectId"],
                                    projectKey=snapshot.entry["projectKey"], files=files))

        def validate(manifest, *, staged):
            rows = workflow_checks.evaluate(snapshot, tasks, staged)
            self.assertTrue(rows)
            self.assertTrue(all(row["passed"] for row in rows), rows)
            return hmi.check(manifest, staged=staged)

        preview = file_round.edit_round(args, validate, preview_only=True)
        self.assertTrue(preview["success"], preview)
        self.assertFalse(preview["written"])
        self.assertEqual(self.sources(), before)
        saved = file_round.edit_round(args, validate)
        self.assertTrue(saved["success"], saved)
        rows = workflow_checks.evaluate(Snapshot(self.manifest), tasks)
        self.assertTrue(all(row["passed"] for row in rows), rows)
        if verify_saved:
            verify_saved(saved)
        args.command = "undo"
        undone = file_round.edit_round(args, hmi.check)
        self.assertTrue(undone["success"], undone)
        self.assertEqual(self.sources(), before)

    def test_create_page_with_native_controls_and_resolved_paired_lua(self):
        folder = self.home.parent / "Shift"
        folder.mkdir()
        snap, catalog = self.capture()
        before = self.sources()
        operation = dict(id="shift", op="createPage", target=page_target("shift"), folder="Shift",
                         page=dict(displayName="交接", pageWidth=1280, pageHeight=720),
                         widgets=[widget("button", "ack"), widget("label", "status", 420,
                                                                 props={"text": "待确认"})],
                         lua='function onClick{{cid:ack}}() ui:set("{{cid:status}}", "已确认") end\n')
        original = deepcopy(operation)
        compiled = compile_structure(snap, catalog, operation)
        self.assertEqual(operation, original)
        self.assertEqual(self.sources(), before)
        self.assertEqual([file["path"] for file in compiled["files"]], ["pages/Shift/shift.tui", "pages/Shift/shift.lua"])
        self.assertTrue(all(file["expectedSha256"] is None for file in compiled["files"]))
        self.assertEqual(set(compiled["tempRefMap"]), {"ack", "status"})

        def verify_saved(_):
            page = io.read_json(folder / "shift.tui")
            self.assertEqual((page["ui_code"], page["pageWidth"], page["pageHeight"]), ("shift", 1280, 720))
            self.assertEqual([w["widgetType"] for w in page["widgets"]], ["button", "label"])
            script = (folder / "shift.lua").read_text(encoding="utf-8")
            self.assertNotIn("{{cid:", script)
            self.assertIn("onClick" + compiled["tempRefMap"]["ack"], script)

        self.exercise_round(snap, compiled, verify_saved=verify_saved)

    def test_grouped_batch_add_copy_and_remove_uses_native_cids(self):
        page = io.read_json(self.home)
        for widget_row in page["widgets"]:
            widget_row["group_id"] = 7
        save(self.home, page)
        self.lua.write_bytes(b"-- la20 appears in existing Lua\r\n")
        snap, catalog = self.capture()
        add = dict(id="new", op="addWidget", target=page_target("home"),
                   widgets=[widget("label", "status", props={"text": "待确认"}), widget("button", "ack", 380)],
                   lua=[append('function onClick{{cid:ack}}()\n  ui:set("{{cid:status}}", "ok")\nend\n')])
        copy = dict(id="copy", op="copyWidgets", target=page_target("home"), dx=10, dy=460,
                    sources=[copy_source("home", "description_label", "second"),
                             copy_source("home", "title_label", "first")])
        remove = dict(id="remove", op="removeWidget", target=widget_target("home", "description_label"))
        compiled = compile_group(snap, catalog, [add, copy, remove])
        names = compiled["tempRefMap"]
        self.assertEqual((names["status"], names["first"], names["second"]), ("la21", "la22", "la23"))
        self.assertEqual(compiled["checksById"]["remove"], [dict(kind="widget", pageId="home",
                                                                widgetId="description_label", present=False)])
        self.assertEqual([edit["op"] for edit in compiled["files"][0]["changes"]],
                         ["addWidget", "addWidget", "copyWidgets", "removeWidget"])

        def verify_saved(_):
            by_id = {w["widgetId"]: w for w in io.read_json(self.home)["widgets"]}
            self.assertNotIn("description_label", by_id)
            self.assertEqual(by_id["la22"]["group_id"], by_id["la23"]["group_id"])
            self.assertNotEqual(by_id["la22"]["group_id"], by_id["title_label"]["group_id"])
            self.assertEqual(by_id["la23"]["y"], 604)
            self.assertIn(b"\r\n  ui:set(\"la21\", \"ok\")\r\n", self.lua.read_bytes())

        self.exercise_round(snap, compiled, verify_saved=verify_saved)

    def test_cross_page_copy_retains_pair_and_refuses_unresolved_lua(self):
        source = self.home.with_name("source.tui")
        page = io.read_json(self.home)
        page["ui_code"] = "source"
        for entry in page["widgets"]:
            entry["group_id"] = 8
        private_text = "private-source-content-kept-in-native-page"
        page["widgets"][1]["props"]["text"] = private_text
        save(source, page)
        source.with_suffix(".lua").write_bytes(b'function onClicktitle_label() ui:set("description_label","ok") end\n')
        snap, catalog = self.capture()
        operation = dict(id="copy", op="copyWidgets", target=page_target("home"), dx=25, dy=480,
                         sources=[copy_source("source", "title_label", "title"),
                                  copy_source("source", "description_label", "description")])
        with self.assertRaises(io.TaskError) as error:
            compile_structure(snap, catalog, operation)
        self.assertEqual(error.exception.code, "structure_reference_conflict")
        operation["lua"] = [append('function onClick{{cid:title}}() ui:set("{{cid:description}}","ok") end\n')]
        compiled = compile_structure(snap, catalog, operation)
        self.assertNotIn(private_text, json.dumps(compiled))
        edit = compiled["files"][0]["changes"][0]
        self.assertEqual(edit["sourcePath"], "pages/source.tui")
        self.assertEqual(edit["expectedSourceSha256"], snap.hashes[source])
        self.assertEqual(compiled["context"]["sourceHashes"]["pages/source.lua"],
                         snap.hashes[source.with_suffix(".lua")])
        original_source = source.read_bytes()

        def verify_saved(receipt):
            transfers = receipt["files"][0]["crossPageCopies"]
            self.assertEqual(transfers[0]["widgetIdMap"], dict(title_label="la1", description_label="la2"))
            self.assertEqual(source.read_bytes(), original_source)
            copied = next(widget for widget in io.read_json(self.home)["widgets"] if widget["widgetId"] == "la2")
            self.assertEqual(copied["props"]["text"], private_text)

        self.exercise_round(snap, compiled, verify_saved=verify_saved)

    def test_removal_requires_clearing_lua_and_preserves_exact_acceptance(self):
        old = '-- old\r\nui:set("title_label", "value")\r\n'
        self.lua.write_bytes(old.encode("utf-8"))
        snap, catalog = self.capture()
        operation = dict(id="remove", op="removeWidget", target=widget_target("home", "title_label"))
        with self.assertRaises(io.TaskError) as error:
            compile_structure(snap, catalog, operation)
        self.assertEqual(error.exception.code, "structure_reference_conflict")
        operation["lua"] = [dict(op="replaceText", oldText=old, newText=""), append("-- removal\nreturn\n")]
        compiled = compile_structure(snap, catalog, operation)
        self.assertTrue(any(check.get("contains") == "-- removal\nreturn\n" for check in compiled["checks"]))
        self.exercise_round(snap, compiled)

    def test_removal_blocks_manifest_permission_for_the_same_page_and_widget(self):
        manifest = io.read_json(self.manifest)
        permissions = manifest["security"]["permissions"]
        permissions.append(dict(permissionId="restricted", targetKind="control", pageId="home",
                                controlId="title_label", rightLevel=0))
        save(self.manifest, manifest)
        snap, catalog = self.capture()
        before = self.sources()
        operation = dict(id="remove", op="removeWidget", target=widget_target("home", "title_label"))
        with self.assertRaises(io.TaskError) as error:
            compile_structure(snap, catalog, operation)
        self.assertEqual(error.exception.code, "structure_reference_conflict")
        self.assertIn("permission", str(error.exception))
        self.assertEqual(self.sources(), before)
        operation["target"] = widget_target("home", "description_label")
        self.exercise_round(snap, compile_structure(snap, catalog, operation))

    def test_rejects_unknown_fields_and_occupied_or_nonexact_targets(self):
        self.home.with_name("module.lua").write_bytes(b"-- An existing module\n")
        snap, catalog = self.capture()
        baseline = self.sources()
        create = dict(id="new", op="createPage", target=page_target("shift"))
        add = dict(id="add", op="addWidget", target=page_target("home"), widgets=[widget("label", "new")])
        invalid = [
            dict(create, target=page_target("HOME")),
            dict(create, target=page_target("module")),
            dict(create, folder="../"),
            dict(create, page={"ui_code": "other"}),
            dict(create, path="pages/shift.tui"),
            dict(add, target=page_target("Home")),
            dict(add, widgets=[widget("label", "new", unexpected=True)]),
            dict(add, widgets=[widget("label", "repeated"), widget("button", "repeated")]),
            dict(add, lua=[dict(op="appendText", newText="-- unsafe shape", oldText="extra")]),
        ]
        for operation in invalid:
            with self.subTest(operation=operation), self.assertRaises(io.TaskError):
                compile_structure(snap, catalog, operation)
        self.assertEqual(self.sources(), baseline)


if __name__ == "__main__":
    unittest.main()
