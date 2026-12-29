"""Portable workflow coordination across independent CLI processes."""
import json
import unittest
from unittest.mock import patch

import test_project_workflow as previous
import workflow_cycle
from test_project_changes import put


class CycleTests(unittest.TestCase):
    setUp = previous.WorkflowTests.setUp
    state = previous.WorkflowTests.state
    cli = previous.WorkflowTests.cli
    args = previous.WorkflowTests.args
    fragment = previous.WorkflowTests.fragment

    def prepare(self, rows=None):
        required = dict(kind="widget",pageId="home",widgetId="title_label",
                        pathComponents=["props","text"],equals="accepted")
        rows = rows or [dict(id="a",request="查找页面 home",acceptance=[required])]
        put(self.temp/"goal.json",rows)
        draft = self.cli("prepare","--requests-file",self.temp/"goal.json")
        self.revision,self.key = draft["revision"],draft["workHash"]

    def advance(self,ok=True,*options):
        return self.cli("advance","--work-hash",self.key,*options,ok=ok)

    def test_goal_to_verified_files_without_workers(self):
        goal = '将页面 home 的控件 title_label 的文本改为“生产总览”；将页面 home 的控件 description_label 的文本改为“运行状态”'
        result = self.cli("prepare","--goal",goal)
        self.assertEqual([t["generated"] for t in result["tasks"]],[True,True])
        self.key = result["workHash"]
        self.assertEqual(self.state(),self.old)
        outcome = self.advance()
        self.assertTrue(outcome["saved"])
        self.assertEqual((outcome["checks"],outcome["verification"]),(2,"offline"))
        self.assertEqual([w["props"]["text"] for w in json.loads(self.ui.read_bytes())["widgets"][:2]],
                         ["生产总览","运行状态"])
        self.assertFalse(self.advance()["written"])
        self.cli("undo")
        self.assertEqual(self.state(),self.old)
        self.assertEqual(self.advance(False)["state"],"undone")

    def test_worker_cannot_lower_target_and_retries_are_bounded(self):
        self.prepare()
        self.assertEqual(self.advance()["dispatch"][0]["acceptance"][0]["equals"],"accepted")
        for i in range(4):
            self.fragment("a",0,"different "+str(i))
            result = self.advance(False)
            if i<3:
                self.assertEqual(result["state"],"needs_correction")
                self.assertEqual(result["affected"],["a"])
                self.assertEqual(self.advance(False)["code"],"same_failed_input")
            else:
                self.assertEqual(result["code"],"correction_limit")
            self.assertEqual(self.state(),self.old)
        self.fragment("a",0,"accepted")
        self.assertTrue(self.advance()["readback"])
        self.assertEqual(self.cli("status")["checks"],1)

    def test_automatic_index_repair_before_save(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        part = self.work/"a.task.json"
        data = json.loads(part.read_bytes())
        data["files"][0]["changes"][0]["pathComponents"][1] = 1
        data.pop("checks")
        put(part,data)
        before = part.read_bytes()
        plan = self.cli("plan")
        self.assertEqual(plan["fixes"][0]["fromIndex"],1)
        applied = self.advance()
        self.assertEqual(applied["fixes"],plan["fixes"])
        self.assertEqual(applied["planHash"],plan["planHash"])
        self.assertEqual(part.read_bytes(),before)
        self.assertEqual(json.loads(self.ui.read_bytes())["widgets"][1],
                         json.loads(self.old[self.ui])["widgets"][1])
        self.cli("undo")
        self.assertEqual(self.state(),self.old)

    def test_pin_and_block_unknowns(self):
        self.prepare([dict(id="a",request="查找页面 home"),
                      dict(id="b",request="查找页面 home",dependsOn=["a"]),
                      dict(id="c",request="unknown-object-68sdh")])
        out = self.advance()
        self.assertEqual([t["id"] for t in out["dispatch"]],["a"])
        self.assertEqual(out["waiting"],["b"])
        self.assertEqual(out["questions"][0]["id"],"c")
        self.fragment("a",0,"alpha")
        self.assertEqual(self.advance()["dispatch"][0]["id"],"b")
        self.fragment("b",1,"beta")
        self.assertEqual(self.advance()["state"],"clarify")
        path = self.work/"workflow.json"
        path.write_bytes(path.read_bytes()+b" ")
        self.assertEqual(self.advance(False)["code"],"work_changed")
        self.assertEqual(self.state(),self.old)

    def test_conflicting_workers_repair_and_downstream(self):
        self.prepare([dict(id=k,request="查找页面 home",dependsOn=["a"] if k=="c" else [])
                      for k in "abc"])
        self.fragment("a",0,"one")
        self.fragment("b",0,"two")
        self.fragment("c",1,"three")
        result = self.advance(False)
        self.assertEqual(result["affected"],["a","b","c"])
        self.assertEqual(result["waiting"],["c"])
        self.assertEqual(self.state(),self.old)
        self.fragment("b",0,"one")
        self.assertTrue(self.advance()["saved"])

    def test_failure_to_render_does_not_lose_receipt(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        out = self.advance(False,"--designer",self.temp/"absent")
        self.assertEqual(out["state"],"verification_failed")
        self.assertTrue(out["saved"])
        self.assertTrue(self.receipt.is_file())
        self.assertFalse(self.advance()["written"])
        self.cli("undo")
        self.assertEqual(self.state(),self.old)

    def test_verify_saved_never_commits_missing_undone_or_stale_inputs(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        digest = self.cli("plan")["planHash"]
        pin = ("--work-hash",self.key,"--plan-hash",digest,"--designer",self.temp/"absent")
        self.assertEqual(self.cli("verify-saved",*pin,ok=False)["code"],"not_saved")
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.state(),self.old)
        saved = self.advance()
        self.assertEqual(saved["planHash"],digest)
        after = self.state()
        self.assertEqual(self.cli("verify-saved",ok=False)["code"],"pin_saved_work_and_plan")
        self.assertEqual(self.cli("verify-saved",*pin[:-2],ok=False)["code"],"designer_required")
        self.assertEqual(self.cli("verify-saved","--work-hash","0"*64,*pin[2:],ok=False)["code"],"work_changed")
        self.assertEqual(self.cli("verify-saved",*pin[:3],"f"*64,*pin[4:],ok=False)["code"],"receipt_mismatch")
        failed = self.cli("verify-saved",*pin,ok=False)
        self.assertTrue(failed["saved"])
        self.assertFalse(failed["written"])
        self.assertEqual(failed["nextAction"],"review_then_verify_saved")
        self.assertEqual(failed["workHash"],self.key)
        self.assertEqual(self.state(),after)
        self.cli("undo")
        self.assertEqual(self.cli("verify-saved",*pin,ok=False)["state"],"undone")
        self.assertEqual(self.state(),self.old)

    def test_inflight_input_change_cannot_certify_old_receipt(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        saved = self.advance()
        after = self.state()
        args = self.args("verify-saved")
        args.work_hash = self.key
        args.plan_hash = saved["planHash"]
        args.designer = self.temp/"designer"
        def change(_):
            path = self.work/"a.task.json"
            path.write_bytes(path.read_bytes()+b" ")
            return dict(success=True,report=str(self.receipt),designerSha256="a"*64)
        with patch.object(workflow_cycle,"verify_project",side_effect=change), \
                patch.object(workflow_cycle,"_artifacts",return_value=("project.xdp",{})):
            outcome = workflow_cycle.flow.run(args)
        self.assertEqual(outcome["state"],"verification_failed")
        self.assertTrue(outcome["saved"])
        self.assertFalse(outcome["written"])
        self.assertEqual(workflow_cycle.flow.run(args)["code"],"already_saved_inputs_changed")
        self.assertEqual(after,self.state())

    def test_preserve_native_failure_code_without_exposing_diagnostics(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        args = self.args("advance")
        args.work_hash = self.key
        args.designer = self.temp/"designer"
        failure = dict(success=False, report=str(self.receipt),
                       details=dict(errorCode="agent_quality_clean_room_failed",message="private-info"))
        with patch.object(workflow_cycle,"verify_project",return_value=failure):
            out = workflow_cycle.flow.run(args)
        self.assertEqual(out["code"],"designer_rejected")
        self.assertEqual(out["nativeCode"],"agent_quality_clean_room_failed")
        self.assertNotIn("private-info",str(out))
        self.assertEqual(out["workHash"],self.key)
        self.assertTrue(out["saved"])
        self.assertTrue(out["written"])
        self.ui.write_bytes(self.ui.read_bytes()+b" ")
        args.action = "verify-saved"
        args.plan_hash = out["planHash"]
        self.assertEqual(workflow_cycle.flow.run(args)["code"],"already_saved_project_changed")

    def test_native_render_is_verified_against_the_report(self):
        folder = self.work/"run"
        (folder/"pages").mkdir(parents=True)
        pic = folder/"pages/page.png"
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01IEND\xaeB\x60\x82"
        pic.write_bytes(png)
        (folder/"project.xdp").write_bytes(b"build")
        page = dict(passed=True,pageId="p",width=1,height=1,imagePath=str(pic),sha256=previous.io.sha(b"render"))
        checks = dict(renderAllPages=dict(passed=True,evidence=dict(pages=[page])),
                      releaseBuild=dict(passed=True,evidence=dict(artifactSha256=previous.io.sha(b"build"))))
        native = dict(details=dict(details=dict(checks=checks)))
        args = native,folder/"report.json",self.work
        preview = workflow_cycle._artifacts(*args)[1]
        self.assertEqual(preview["status"],"ready")
        self.assertEqual(preview["pages"][0]["pngSha256"],previous.io.sha(png))
        pic.write_bytes(b"other")
        with self.assertRaises(ValueError):
            workflow_cycle._artifacts(*args)

    def test_changed_fragment_after_dry_run_is_not_published(self):
        self.prepare()
        self.fragment("a",0,"accepted")
        args = self.args("advance")
        args.work_hash = self.key
        original = workflow_cycle.flow.run
        def mutate(options):
            outcome = original(options)
            if options.action=="plan":
                self.fragment("a",0,"changed")
            return outcome
        with patch.object(workflow_cycle.flow,"run",side_effect=mutate):
            self.assertEqual(original(args)["code"],"plan_changed")
        self.assertEqual(self.state(),self.old)
