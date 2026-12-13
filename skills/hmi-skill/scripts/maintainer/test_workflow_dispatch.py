"""Exercise dispatch and repair against an offline saved-project worklist."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build
import workflow_dispatch
import workflow_plan


class DispatchTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.site = Path(owner.name).resolve() / "line"
        build(self.site)

    def plan(self, *requests):
        return workflow_plan.prepare(self.site, list(requests))["tasks"]

    def test_only_confirmed_tasks_with_completed_dependencies_are_dispatched(self):
        tasks = self.plan(
            dict(id="finish", request="查看页面 home", dependsOn=["cached"]),
            dict(id="late-question", request="新增量杯监视页面", dependsOn=["root"]),
            dict(id="cached", request="查看页面 home", dependsOn=["root"]),
            dict(id="question", request="新增量杯监视页面"),
            dict(id="independent", request="查看页面 home"),
            dict(id="root", request="查看页面 home"),
            dict(id="tail", request="查看页面 home", dependsOn=["question"]),
            dict(id="prior", request="查看页面 home"),
            dict(id="post", request="查看页面 home", dependsOn=["prior"]),
        )
        by_id = {task["id"]: task for task in tasks}
        by_id["cached"].update(files=[dict(path="pages/home.tui")], checks=[dict(kind="json")])
        pending = ["post", "tail", "root", "independent", "question", "late-question", "finish"]
        unresolved = ["late-question", "question"]
        before = deepcopy((tasks, pending, unresolved))

        first = workflow_dispatch.batches(tasks, pending, unresolved, limit=2)
        self.assertEqual([row["id"] for row in first["dispatch"]], ["independent", "root"])
        self.assertEqual(first["remaining"], 1)
        self.assertEqual(first["waiting"], ["tail", "finish"])
        self.assertEqual(first["questions"], [
            dict(id=name, questions=by_id[name]["context"]["questions"]) for name in ("question", "late-question")
        ])
        self.assertEqual((tasks, pending, unresolved), before)

        second = workflow_dispatch.batches(tasks, [name for name in pending if name != "root"], unresolved)
        self.assertEqual([row["id"] for row in second["dispatch"]], ["independent", "post", "finish"])
        self.assertEqual(second["waiting"], ["tail"])
        self.assertEqual(second["remaining"], 0)

    def test_narrow_worker_result_is_independent_of_the_worklist(self):
        tasks = self.plan(
            dict(id="source", request="查看页面 home"),
            dict(id="move-point", request="把点位 1001 改绑到 2002", dependsOn=["source"]),
        )
        task = tasks[1]
        original_context = deepcopy(task["context"])
        task.update(files=[{"raw": "keep-private"}], checks=[{"expected": "keep-private"}],
                    revision="keep-private", acceptance=["页面使用目标点位"])
        task["context"]["project"] = {"contents": "keep-private"}
        task["context"]["candidates"][0]["address"] = "keep-private"
        task["context"]["references"][0]["source"]["raw"] = "keep-private"
        task["context"]["sourceHashes"]["extra.json"] = "keep-private"

        report = workflow_dispatch.batches(tasks, ["move-point"], [])
        self.assertNotIn("keep-private", json.dumps(report, ensure_ascii=False))
        self.assertEqual(report, dict(
            dispatch=[dict(id="move-point", request=task["request"], dependsOn=["source"],
                           resultFile="move-point.task.json", context=original_context,
                           acceptance=["页面使用目标点位"])],
            remaining=0, waiting=[], questions=[],
        ))
        row = report["dispatch"][0]
        row["dependsOn"].clear()
        row["context"]["candidates"][0]["id"] = "changed"
        row["acceptance"].clear()
        self.assertEqual(task["dependsOn"], ["source"])
        self.assertEqual(task["context"]["candidates"][0]["id"], original_context["candidates"][0]["id"])
        self.assertEqual(task["acceptance"], ["页面使用目标点位"])

    def test_default_batch_cap_and_already_complete_work(self):
        tasks = self.plan(*(dict(id=f"task-{i}", request="查看页面 home") for i in range(10)))
        names = [task["id"] for task in tasks]
        report = workflow_dispatch.batches(tasks, list(reversed(names)), [])
        self.assertEqual([row["id"] for row in report["dispatch"]], names[:8])
        self.assertEqual(report["remaining"], 2)
        self.assertEqual(workflow_dispatch.batches(tasks, [], []),
                         dict(dispatch=[], remaining=0, waiting=[], questions=[]))

    def test_repair_uses_exact_failure_locations_and_all_downstream_dependencies(self):
        tasks = self.plan(
            dict(id="final", request="查看页面 home", dependsOn=["branch", "clean"]),
            dict(id="branch", request="查看页面 home", dependsOn=["shared"]),
            dict(id="shared", request="查看页面 home"),
            dict(id="clean", request="查看页面 home"),
            dict(id="side", request="查看页面 home", dependsOn=["shared"]),
        )
        before = deepcopy(tasks)
        cases = [
            (dict(failures=[dict(taskId="shared", index=0), dict(taskId="shared", index=1)], failed=2),
             ["shared", "branch", "side", "final"]),
            (dict(taskId="branch"), ["branch", "final"]),
            (dict(taskIds=["clean", "shared"]), ["shared", "clean", "branch", "side", "final"]),
            (dict(taskId="unknown"), []),
            (dict(taskIds=["shared", "unknown"]), []),
            (dict(failures=[dict(taskId="shared")], failed=32), []),
            (dict(failures=[dict(taskId="shared"), dict(index=1)]), []),
            (dict(taskId="shared", truncated=True), []),
            (dict(code="mapping_conflict"), []),
        ]
        for failure, expected in cases:
            with self.subTest(failure=failure):
                self.assertEqual(workflow_dispatch.repair_tasks(tasks, failure), expected)
        self.assertEqual(tasks, before)


if __name__ == "__main__":
    unittest.main()
