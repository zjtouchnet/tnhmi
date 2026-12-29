"""Offline acceptance for the ordered object workflow preview."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_project_changes import SCRIPTS, build, put
from test_template_round import family, first

import hmi_tasks as io
from project_changes import Snapshot
import project_workflow
import workflow_sequence


def point_request():
    return dict(id="add-point", op="points.add", deviceId="0", points=[
        dict(pointId="2010", name="Sequence_Value", segment="LW", address="12", dataType="UINT16")])


def bind_request(**selector):
    return dict(id="bind-value", op="bindRead", target=dict(kind="widget", **selector),
                point=dict(kind="point", deviceId="0", id="2010"))


class WorkflowSequenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hmi-sequence-test-", dir=os.environ.get("TN_HMI_TEST_TEMP"))
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.site = self.folder / "site"
        self.work = self.folder / "work"
        self.work.mkdir()
        self.manifest = build(self.site)
        self.page = self.site / "pages/home.tui"
        self.device = self.site / "device/local_hmi.json"
        self.extra = self.site / "untracked-data.txt"
        self.extra.write_text("private-file-content", encoding="utf-8")

    def originals(self):
        return {p: p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def preview(self, *steps):
        before = self.originals()
        try:
            return workflow_sequence.stage(Snapshot(self.manifest), list(steps), self.work)
        finally:
            self.assertEqual(self.originals(), before)
            self.assertEqual(list(self.work.iterdir()), [])

    def test_new_point_can_be_bound_by_stable_id_in_later_step(self):
        steps = [dict(id="point", operations=[point_request()]),
                 dict(id="binding", operations=[bind_request(pageId="home", id="title_label")])]
        staged, summaries = self.preview(*steps)
        self.assertEqual(set(staged), {self.page, self.device})
        self.assertEqual([row["id"] for row in summaries], ["point", "binding"])
        self.assertEqual([row["files"] for row in summaries], [1, 1])
        self.assertTrue(all(row["checks"] > 0 for row in summaries))
        for row in summaries:
            self.assertRegex(row["changeImpact"], r"\A[0-9a-f]{64}\Z")
        report = json.dumps(summaries)
        for private in ("private", "Sequence_Value", "title_label", self.site.as_posix()):
            self.assertNotIn(private, report)
        device = io.strict_json(staged[self.device])
        point, = [point for point in device["points"] if point["pointId"] == "2010"]
        props = io.strict_json(staged[self.page])["widgets"][0]["props"]
        self.assertEqual(props["readDevice"]["address"], point["address"])
        self.assertEqual(props["readDevice"]["segment"], "LW")
        self.assertEqual(self.preview(*steps), (staged, summaries))

    def test_later_step_can_bind_a_new_page_control_using_the_producing_step(self):
        create = dict(id="create-page", op="createPage", target=dict(kind="page", id="shift"),
                      widgets=[dict(type="label", tempRef="value", x=80, y=70, props=dict(text="Shift"))],
                      lua='error("execution is forbidden during preview")\n')
        binding = bind_request(pageId="shift", fromStep="structure", tempRef="value")
        steps = [dict(id="point", operations=[point_request()]), dict(id="structure", operations=[create]),
                 dict(id="binding", operations=[binding])]
        staged, summaries = self.preview(*steps)
        page = self.site / "pages/shift.tui"
        script = page.with_suffix(".lua")
        self.assertEqual(set(staged), {self.device, page, script})
        widget, = io.strict_json(staged[page])["widgets"]
        self.assertEqual(widget["props"]["text"], "Shift")
        self.assertEqual(widget["props"]["readDevice"]["address"], "12")
        self.assertEqual(staged[script], create["lua"].encode())
        self.assertEqual([row["files"] for row in summaries], [1, 2, 1])
        self.assertEqual(summaries[1]["tempRefMap"], [dict(pageId="shift", tempRef="value", id=widget["widgetId"])])

    def test_missing_later_widget_rejects_the_whole_preview(self):
        steps = [dict(id="point", operations=[point_request()]), dict(id="binding", operations=[
            bind_request(pageId="home", id="missing-widget")])]
        with self.assertRaises(io.TaskError) as caught:
            self.preview(*steps)
        self.assertEqual(caught.exception.details["stepId"], "binding")
        self.assertEqual(caught.exception.details["phase"], "prepare")

    def test_later_overwrite_conflicts_with_earlier_assertion(self):
        target = dict(kind="widget", pageId="home", id="title_label")
        steps = [dict(id=name, operations=[dict(id="rename", target=target, set=dict(text=name))])
                 for name in ("first", "second")]
        with self.assertRaises(io.TaskError) as caught:
            self.preview(*steps)
        self.assertEqual(caught.exception.code, "sequence_acceptance_conflict")
        self.assertEqual(caught.exception.details, dict(stepId="first", conflictingStepId="second"))

    def test_event_copy_is_rejected_before_generating_random_ids(self):
        page = io.read_json(self.page)
        page["widgets"][0]["props"]["interactions"] = dict(schemaVersion=2, events=[
            dict(id="event-test", trigger="click", steps=[])])
        put(self.page, page)
        copy = dict(id="copy-widget", op="copyWidgets", target=dict(kind="page", id="home"), dx=20, dy=20,
                    sources=[dict(target=dict(kind="widget", pageId="home", id="title_label"), tempRef="copy")])
        with self.assertRaises(io.TaskError) as caught:
            self.preview(dict(id="copy", operations=[copy]))
        self.assertEqual(caught.exception.code, "sequence_nondeterministic_copy")
        self.assertEqual(caught.exception.details["stepId"], "copy")

    def test_relink_summary_keeps_caption_targets_without_exporting_text(self):
        page = io.read_json(self.page)
        caption = "private-label LW 0"
        page["widgets"][0]["props"]["text"] = caption
        put(self.page, page)
        relink = dict(id="relink", op="points.relink", target=dict(kind="point", deviceId="0", id="1001"),
                      replacement=dict(kind="point", deviceId="0", id="2002"))
        staged, (summary,) = self.preview(dict(id="relink", operations=[relink]))
        self.assertEqual(summary["captionReview"], dict(code="possible_old_address", count=1, omitted=0,
                         targets=[dict(kind="widget", pageId="home", id="title_label")]))
        self.assertNotIn(caption, json.dumps(summary))
        self.assertEqual(io.strict_json(staged[self.page])["widgets"][0]["props"]["text"], caption)

    def test_template_round_checks_all_instances_and_can_verify_an_unchanged_step(self):
        self.site = self.folder / "monitor"
        shutil.copytree(SCRIPTS.parent / "assets/examples/local-monitoring", self.site)
        self.manifest = self.site / "project.tnp"
        partial = first()
        del partial["instances"][1]["points"]["command"]
        with self.assertRaises(io.TaskError) as caught:
            self.preview(dict(id="template", operations=[partial]))
        self.assertEqual(caught.exception.code, "sequence_partial_template")
        self.assertEqual(caught.exception.details, dict(stepId="template", phase="plan"))
        staged, summaries = self.preview(dict(id="template", operations=[first()]),
                                         dict(id="repeat", operations=[family()]))
        self.assertEqual(len(staged), 7)
        self.assertEqual([row["files"] for row in summaries], [7, 0])
        self.assertTrue(all(row["checks"] > 0 for row in summaries))

    def test_only_private_worker_records_are_disposable(self):
        scratch = self.work / ".sequence-private"
        scratch.mkdir()
        with patch("os.fsync", side_effect=OSError("disk sync failed")) as sync:
            token = io._sequence_scratch.set(scratch)
            try:
                io.write_new(scratch / "preview", b"complete")
                self.assertEqual((scratch / "preview").read_bytes(), b"complete")
                sync.assert_not_called()
                with self.assertRaises(OSError):
                    io.write_new(self.work / "receipt", b"outside")
            finally:
                io._sequence_scratch.reset(token)
            with self.assertRaises(OSError):
                io.write_new(scratch / "receipt", b"parent")
            self.assertEqual(sync.call_count, 2)
            self.assertFalse((self.work / "receipt").exists())
            self.assertFalse((scratch / "receipt").exists())

    def test_hardlinked_source_is_rejected(self):
        linked = self.folder / "hardlink.tui"
        os.link(self.page, linked)
        with self.assertRaises(io.TaskError) as caught:
            self.preview(dict(id="point", operations=[point_request()]))
        self.assertEqual(caught.exception.code, "linked_path")
        self.assertEqual(linked.read_bytes(), self.page.read_bytes())

    def test_original_change_since_snapshot_is_rejected(self):
        before = Snapshot(self.manifest)
        page = io.read_json(self.page)
        page["displayName"] = "Concurrent edit"
        put(self.page, page)
        changed = self.originals()
        with self.assertRaises(io.TaskError) as caught:
            workflow_sequence.stage(before, [dict(id="point", operations=[point_request()])], self.work)
        self.assertEqual(caught.exception.code, "stale_workspace")
        self.assertEqual(caught.exception.details["stepId"], "point")
        self.assertEqual(self.originals(), changed)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_one_worker_sees_only_pinned_sources_and_an_independent_environment(self):
        run = workflow_sequence.subprocess.run

        def lint(command, *args, **kwargs):
            self.assertEqual(command[1:3], ["-I", "-B"])
            clone = Path(command[4]).parent
            self.assertNotEqual(clone, self.site)
            self.assertFalse((clone / self.extra.name).exists())
            self.assertNotIn("TN_HMI_DESIGNER_PATH", kwargs["env"])
            self.assertNotIn("TN_HMI_PICTURE_QUERY_PATH", kwargs["env"])
            self.assertNotIn("LUA_INIT", kwargs["env"])
            self.assertEqual(Path(kwargs["env"]["HOME"]), kwargs["cwd"])
            self.assertEqual(Path(kwargs["env"]["TN_HMI_PICTURE_DATABASE"]).parent, kwargs["cwd"])
            return run(command, *args, **kwargs)

        ambient = {name: str(self.extra) for name in ("TN_HMI_DESIGNER_PATH", "TN_HMI_PICTURE_QUERY_PATH", "LUA_INIT")}
        with patch.dict(os.environ, ambient), patch.object(workflow_sequence.subprocess, "run", side_effect=lint) as child:
            self.preview(dict(id="point", operations=[point_request()]),
                         dict(id="binding", operations=[bind_request(pageId="home", id="title_label")]))
            child.assert_called_once()
            self.assertEqual({name: os.environ[name] for name in ambient}, ambient)

    def test_worker_timeout_cleans_up_without_exposing_child_output(self):
        private = b"private workflow output"
        timeout = subprocess.TimeoutExpired([str(self.manifest)], 1, output=private, stderr=private)
        with patch.object(workflow_sequence.subprocess, "run", side_effect=timeout):
            with self.assertRaises(io.TaskError) as caught:
                self.preview(dict(id="point", operations=[point_request()]))
        self.assertEqual(caught.exception.code, "sequence_step_timeout")
        self.assertNotIn(private.decode(), str(caught.exception))
        self.assertNotIn(str(self.manifest), str(caught.exception))

    def test_parent_rejects_changes_after_worker_readback(self):
        run = workflow_sequence.subprocess.run

        def change_clone(command, *args, **kwargs):
            result = run(command, *args, **kwargs)
            page = Path(command[4]).parent / "pages/home.tui"
            self.assertEqual(result.returncode, 0)
            page.write_bytes(page.read_bytes() + b"\n")
            return result

        with patch.object(workflow_sequence.subprocess, "run", side_effect=change_clone):
            with self.assertRaises(io.TaskError) as caught:
                self.preview(dict(id="point", operations=[point_request()]))
        self.assertEqual(caught.exception.code, "sequence_source_changed")

    def test_worker_rejects_receipt_whose_file_hash_differs_from_readback(self):
        clone = self.folder / "clone"
        shutil.copytree(self.site, clone)
        snapshot = Snapshot(clone / self.manifest.name)
        run = project_workflow.run

        def alter_receipt(args):
            result = run(args)
            if args.action == "apply":
                receipt = args.work_dir / "workflow.receipt.json"
                record = io.read_json(receipt)
                record["files"][0]["after"] = "0" * 64
                put(receipt, record)
            return result

        with patch.object(project_workflow, "run", side_effect=alter_receipt):
            with self.assertRaises(io.TaskError) as caught:
                workflow_sequence._stage_step(snapshot, [point_request()], "point", self.folder / "step")
        self.assertEqual(caught.exception.code, "sequence_step_changed")


if __name__ == "__main__":
    unittest.main()
