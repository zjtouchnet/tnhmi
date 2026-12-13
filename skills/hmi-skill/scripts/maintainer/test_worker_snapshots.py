"""Measure reads in the real sequence worker and exercise its fresh byte checks."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_project_changes import build
from test_workflow_sequence import bind_request, point_request

import hmi_tasks as io
from project_changes import Snapshot
import project_workflow
import workflow_sequence


class WorkerSnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hmi-worker-snapshots-", dir=os.environ.get("TN_HMI_TEST_TEMP"))
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.manifest = build(self.folder / "project", pages=5)
        self.untouched = self.manifest.parent / "pages/area/unit_4.tui"

    def test_worker_reuses_parsed_snapshots_between_step_boundaries(self):
        revision = Snapshot(self.manifest).revision
        steps = [dict(id="point", operations=[point_request()]),
                 dict(id="binding", operations=[bind_request(pageId="home", id="title_label")])]
        snapshots, reads = [], []
        initialize = Snapshot.__init__
        read_bytes = Path.read_bytes

        def observe_snapshot(snapshot, project):
            snapshots.append(project)
            initialize(snapshot, project)

        def observe_bytes(path):
            if path == self.untouched:
                reads.append(path)
            return read_bytes(path)

        with patch.object(Snapshot, "__init__", observe_snapshot), patch.object(Path, "read_bytes", observe_bytes):
            result = workflow_sequence._run_steps(self.manifest, self.folder, revision, steps)

        self.assertEqual(result["revision"], Snapshot(self.manifest).revision)
        self.assertEqual([step["files"] for step in result["summaries"]], [1, 1])
        # Each step still snapshots for file-round validation, transactional integrity and saved acceptance.
        self.assertEqual(snapshots, [self.manifest] * 7)
        self.assertLessEqual(len(reads), 25)

    def test_prepared_snapshot_does_not_hide_changed_source_bytes(self):
        self.assert_rejects_changed_source("prepare", "stale_workspace")
        self.assertFalse((self.folder / "step/work/workflow.receipt.json").exists())

    def test_saved_snapshot_does_not_hide_changed_source_bytes(self):
        self.assert_rejects_changed_source("apply", "sequence_step_changed")

    def assert_rejects_changed_source(self, action, code):
        snapshot = Snapshot(self.manifest)
        run = project_workflow.run

        def change_source(args):
            result = run(args)
            if args.action == action:
                self.assertTrue(result["success"])
                self.untouched.write_bytes(self.untouched.read_bytes() + b"\n")
            return result

        with patch.object(project_workflow, "run", side_effect=change_source):
            with self.assertRaises(io.TaskError) as caught:
                workflow_sequence._stage_step(snapshot, [point_request()], "point", self.folder / "step")
        self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
