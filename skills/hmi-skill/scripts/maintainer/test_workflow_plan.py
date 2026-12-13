"""Saved-project context and dependency validation for editable worklists."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_project_changes import build, put
import hmi_tasks as io
import workflow_plan


class DependencyTests(unittest.TestCase):
    def test_stable_layers_with_forward_dependencies(self):
        tasks = [
            dict(id="finish", dependsOn=["tune", "display"]),
            dict(id="tune", dependsOn=["device"]),
            dict(id="display", dependsOn=["device", "layout"]),
            dict(id="layout"),
            dict(id="device", dependsOn=[]),
        ]
        self.assertEqual(workflow_plan.levels(tasks), [["layout", "device"], ["tune", "display"], ["finish"]])
        self.assertNotIn("dependsOn", tasks[3])
        at_limit = [dict(id=f"job-{i}") for i in range(64)]
        self.assertEqual(workflow_plan.levels(at_limit), [[task["id"] for task in at_limit]])

    def test_rejects_invalid_graphs(self):
        invalid = [
            None,
            [],
            [dict(id=f"job-{i}") for i in range(65)],
            ["a"],
            [{}],
            [dict(id="../outside")],
            [dict(id="x" * 65)],
            [dict(id="workflow")],
            [dict(id="con")],
            [dict(id="com1")],
            [dict(id="lpt9")],
            [dict(id="a"), dict(id="a")],
            [dict(id="a", dependsOn="a")],
            [dict(id="a", dependsOn=[[]])],
            [dict(id="a", dependsOn=["b"])],
            [dict(id="a", dependsOn=["b", "b"]), dict(id="b")],
            [dict(id="a", dependsOn=["a"])],
            [dict(id="a", dependsOn=["b"]), dict(id="b", dependsOn=["a"])],
        ]
        for tasks in invalid:
            with self.subTest(tasks=tasks), self.assertRaisesRegex(ValueError, "Invalid workflow tasks or dependencies"):
                workflow_plan.levels(tasks)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.site = Path(owner.name).resolve() / "workshop"
        self.manifest = build(self.site, pages=17)

    def snapshot(self):
        return {path.relative_to(self.site): path.read_bytes() for path in self.site.rglob("*") if path.is_file()}

    def test_one_index_and_graph_with_bounded_independent_contexts(self):
        requests = [
            dict(id="move-point", request="把点位 1001 改绑到 2002", dependsOn=["new-panel"]),
            dict(id="old-control", request="查找控件 description_label"),
            dict(id="new-panel", request="新增量杯监视页面"),
        ]
        before = self.snapshot()
        with (patch.object(workflow_plan.project_index, "read", wraps=workflow_plan.project_index.read) as read,
              patch.object(workflow_plan, "Graph", wraps=workflow_plan.Graph) as graph):
            result = workflow_plan.prepare(self.site, requests)
        read.assert_called_once()
        graph.assert_called_once()
        self.assertEqual(result, workflow_plan.prepare(self.manifest, requests))
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(result["projectId"], io.read_json(self.manifest)["projectId"])
        self.assertEqual(result["projectKey"], io.project_key(self.manifest))
        self.assertRegex(result["revision"], r"^[0-9a-f]{64}$")
        self.assertEqual([task["id"] for task in result["tasks"]], [task["id"] for task in requests])
        self.assertEqual(workflow_plan.levels(result["tasks"]), [["old-control", "new-panel"], ["move-point"]])
        self.assertEqual(before, self.snapshot())
        self.assertNotIn("keep-private", json.dumps(result, ensure_ascii=False))

        move, old, new = result["tasks"]
        context = move["context"]
        self.assertEqual(context["status"], "matched")
        self.assertEqual(context["suggestedMapping"], {"1001": "2002"})
        self.assertEqual([point["id"] for point in context["candidates"]], ["1001", "2002"])
        self.assertNotIn("address", context["candidates"][0])
        self.assertEqual(len(context["references"]), 12)
        self.assertTrue(any("仅显示部分" in step for step in context["steps"]))
        self.assertTrue(any(ref["pathComponents"] and ref["path"].endswith(".tui") for ref in context["references"]))
        for task in result["tasks"]:
            self.assertEqual(task["files"], [])
            self.assertEqual(task["checks"], [])
            for path, digest in task["context"]["sourceHashes"].items():
                self.assertEqual(digest, io.sha(before[Path(path)]))
        self.assertEqual(old["context"]["status"], "ambiguous")
        self.assertEqual(len(old["context"]["candidates"]), 6)
        self.assertEqual(old["context"]["references"], [])
        self.assertEqual(new["context"]["status"], "unresolved")
        self.assertTrue(any("新建" in question for question in new["context"]["questions"]))
        move["files"].append(dict(path="pages/home.tui"))
        self.assertEqual(old["files"], [])
        self.assertNotIn("files", requests[0])

    def test_invalid_requests_fail_before_source_reads(self):
        with patch.object(workflow_plan.project_index, "read") as read:
            for request in (None, 0, " \n", "字" * 2049):
                with self.subTest(request_type=type(request)), self.assertRaises(ValueError):
                    workflow_plan.prepare(self.site, [dict(id="check", request=request)])
            with self.assertRaises(ValueError):
                workflow_plan.prepare(self.site, [dict(id="check", request="查找 1001", dependsOn=["missing"])])
        read.assert_not_called()

    def test_preserves_the_manifest_identity_verbatim(self):
        project_id = " workshop project "
        put(self.manifest, dict(io.read_json(self.manifest), projectId=project_id))
        result = workflow_plan.prepare(self.manifest, [dict(id="home", request="查看页面 home")])
        self.assertEqual(result["projectId"], project_id)
        references = result["tasks"][0]["context"]["references"]
        by_line = next(ref for ref in references if ref["path"] == "pages/home.lua")
        self.assertEqual(by_line["line"], 3)


if __name__ == "__main__":
    unittest.main()
