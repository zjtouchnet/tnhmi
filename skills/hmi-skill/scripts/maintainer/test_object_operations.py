"""Explicit object edits and acceptance using a captured native project."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build

import file_round
import hmi_tasks as io
from object_catalog import Catalog
from object_operations import compile_tasks
from project_changes import Snapshot
import workflow_checks
import workflow_merge
import workflow_plan


class ObjectOperationTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.site = Path(owner.name).resolve() / "project"
        self.snapshot = Snapshot(build(self.site))
        self.catalog = Catalog(self.snapshot)
        self.page_path = self.site / "pages/home.tui"
        self.page = self.snapshot.documents[self.page_path]

    def widget_operation(self, **fields):
        return dict(id="title", target=dict(kind="widget", pageId="home", id="title_label"), set=fields)

    def test_compile_merge_and_verify_exact_native_replacements(self):
        title = self.widget_operation(text="总览", x=100, y=self.page["widgets"][0]["y"])
        rename = dict(id="page", target=dict(kind="page", id="home"), set=dict(displayName="监控"),
                      dependsOn=["title"])
        operations = [rename, title]
        original_operations = deepcopy(operations)
        original = {path: path.read_bytes() for path in self.snapshot.documents}
        tasks = compile_tasks(self.snapshot, self.catalog, operations)
        self.assertEqual(operations, original_operations)
        self.assertEqual([task["id"] for task in tasks], ["page", "title"])
        self.assertEqual(workflow_plan.levels(tasks), [["title"], ["page"]])
        self.assertEqual(tasks[0]["acceptance"], [dict(kind="json", path="pages/home.tui",
                                                       pathComponents=["displayName"], equals="监控")])
        self.assertEqual(tasks[1]["acceptance"], [dict(kind="widget", pageId="home", widgetId="title_label",
                pathComponents=path, equals=value) for path, value in ((["props", "text"], "总览"), (["x"], 100),
                                                                        (["y"], self.page["widgets"][0]["y"]))])
        self.assertEqual(tasks[1]["checks"], tasks[1]["acceptance"])
        self.assertIsNot(tasks[1]["checks"][0]["pathComponents"], tasks[1]["acceptance"][0]["pathComponents"])
        self.assertEqual(tasks[1]["context"]["status"], "matched")
        self.assertEqual(tasks[1]["context"]["candidates"][0]["pathComponents"], ["widgets", 0])
        widget = self.page["widgets"][0]
        self.assertEqual(tasks[1]["files"], [dict(path="pages/home.tui", expectedSha256=io.sha(original[self.page_path]),
            changes=[dict(op="replace", pathComponents=["widgets", 0, "props", "text"],
                          oldValue=widget["props"]["text"], newValue="总览"),
                     dict(op="replace", pathComponents=["widgets", 0, "x"], oldValue=widget["x"], newValue=100)])])

        (merged,) = workflow_merge.merge(tasks)
        patched, _ = file_round._json_patch(original[self.page_path], merged["changes"], False, None)
        results = workflow_checks.evaluate(self.snapshot, tasks, {self.page_path: patched})
        self.assertEqual(len(results), 4)
        self.assertTrue(all(row["passed"] for row in results))
        edited = io.strict_json(patched)
        edited["widgets"].reverse()
        reordered = json.dumps(edited, ensure_ascii=False).encode()
        self.assertTrue(all(row["passed"] for row in workflow_checks.evaluate(
            self.snapshot, tasks, {self.page_path: reordered})))
        edited["widgets"][1]["props"]["text"] = "另一个标题"
        wrong_text = json.dumps(edited, ensure_ascii=False).encode()
        failed = [row for row in workflow_checks.evaluate(self.snapshot, tasks, {self.page_path: wrong_text})
                  if not row["passed"]]
        self.assertEqual([(row["taskId"], row["index"]) for row in failed], [("title", 0)])
        self.assertEqual(original, {path: path.read_bytes() for path in original})

    def test_invalid_inputs_report_operation_position_without_echoing_input(self):
        private = "private-input-do-not-echo"
        title = self.widget_operation(x=100)
        invalid = [
            (dict(title, path=private), "invalid_operation"),
            (dict(title, set={}), "invalid_operation"),
            (dict(title, set={private: "example"}), "unknown_field"),
            (self.widget_operation(x=private), "invalid_field_value"),
            (self.widget_operation(x=True), "invalid_field_value"),
            (self.widget_operation(x=float("nan")), "invalid_field_value"),
            (self.widget_operation(text={"value": private}), "invalid_field_value"),
            (dict(title, target=dict(kind="widget", pageId="home", id=private)), "unknown_target"),
            (self.widget_operation(x=self.page["widgets"][0]["x"]), "unchanged_operation"),
        ]
        for operation, code in invalid:
            with self.subTest(code=code), self.assertRaises(io.TaskError) as caught:
                compile_tasks(self.snapshot, self.catalog, [operation])
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.details, dict(operationIndex=0, taskId="title"))
            self.assertNotIn(private, str(caught.exception))

    def test_rejects_invalid_dependency_graph_before_resolving_targets(self):
        title = self.widget_operation(x=100)
        cases = [[], [dict(title, id="../private")], [title, title], [dict(title, dependsOn=["missing"])],
                 [dict(title, dependsOn=["title"])]]
        for operations in cases:
            with self.subTest(operations=operations), self.assertRaises(io.TaskError) as caught:
                compile_tasks(self.snapshot, None, operations)
            self.assertEqual(caught.exception.code, "invalid_operations")
            self.assertEqual(caught.exception.details, {})

    def test_derive_relative_json_paths_for_project_and_scoped_point(self):
        manifest = self.snapshot.documents[self.snapshot.manifest]
        operations = [
            dict(id="project", target=dict(kind="project", id=manifest["projectId"]), set=dict(displayName="设备总览")),
            dict(id="point", target=dict(kind="point", deviceId="0", id="2002"), set=dict(displayName="备用读数")),
        ]
        tasks = compile_tasks(self.snapshot, self.catalog, operations)
        self.assertEqual(tasks[0]["checks"], [dict(kind="json", path="line.tnp", pathComponents=["displayName"],
                                                  equals="设备总览")])
        self.assertEqual(tasks[1]["checks"], [dict(kind="json", path="device/local_hmi.json",
                                                  pathComponents=["points", 1, "displayName"], equals="备用读数")])
        staged = {}
        for item in workflow_merge.merge(tasks):
            path = self.site / item["path"]
            staged[path], _ = file_round._json_patch(path.read_bytes(), item["changes"], False, None)
        self.assertTrue(all(row["passed"] for row in workflow_checks.evaluate(self.snapshot, tasks, staged)))

    def test_conflicting_replacements_leave_conflict_resolution_to_workflow(self):
        operations = [self.widget_operation(x=100), dict(self.widget_operation(x=200), id="move")]
        tasks = compile_tasks(self.snapshot, self.catalog, operations)
        with self.assertRaises(workflow_merge.Conflict) as caught:
            workflow_merge.merge(tasks)
        self.assertEqual(caught.exception.code, "overlapping_changes")


if __name__ == "__main__":
    unittest.main()
