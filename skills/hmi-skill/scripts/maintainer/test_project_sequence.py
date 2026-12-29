"""Public sequence CLI tests using independent processes and a disposable project."""
import json
import unittest

import test_project_objects as base
from test_project_changes import put


def point_step():
    return dict(id="sensor", op="points.add", deviceId="0",
                points=[dict(pointId="2009", name="SparePV", segment="LW",
                             address="8", dataType="UINT16", accessMode="read")])


def make_page():
    return dict(id="panel", op="createPage", target=dict(kind="page", id="shift"),
                widgets=[dict(type="lcd", x=40, y=40, tempRef="pv")],
                lua="-- {{cid:pv}}\n")


def binding():
    return dict(id="display", op="bindRead",
                target=dict(kind="widget", pageId="shift", fromStep="screen", tempRef="pv"),
                point=dict(kind="point", deviceId="0", id="2009"))


def title(text):
    return dict(id="caption", target=dict(kind="widget", pageId="overview", id="title"),
                set=dict(text=text))


class ProjectSequence(unittest.TestCase):
    snapshot = base.ProjectObjects.snapshot
    run_cli = base.ProjectObjects.run_cli

    def setUp(self):
        base.ProjectObjects.setUp(self)
        self.spec = self.root/"steps.json"
        self.revision = self.run_cli("objects")["revision"]

    def seq(self, action, *args, ok=True):
        request = ("--steps-file", self.spec) if action in ("plan", "advance") else ()
        return self.run_cli("sequence",action,"--work-dir",self.work,*request,*args,ok=ok)

    def test_verify_saved_requires_the_original_sequence_and_receipt(self):
        put(self.spec,dict(revision=self.revision,operations=[title("A")]))
        digest = self.seq("plan")["planHash"]
        pins = ("--steps-file",self.spec,"--plan-hash",digest,"--designer",self.root/"missing")
        self.assertEqual(self.seq("verify-saved",*pins,ok=False)["code"],"not_saved")
        self.assertEqual(self.snapshot(),self.before)
        self.seq("advance","--plan-hash",digest)
        after = self.snapshot()
        failed = self.seq("verify-saved",*pins,ok=False)
        self.assertTrue(failed["saved"])
        self.assertFalse(failed["written"])
        self.assertEqual(failed["nextAction"],"review_then_verify_saved")
        self.assertEqual(self.seq("verify-saved","--steps-file",self.spec,ok=False)["code"],"pin_saved_plan")
        raw = self.spec.read_bytes()
        self.spec.write_bytes(raw+b" ")
        self.assertEqual(self.seq("verify-saved",*pins,ok=False)["code"],"already_saved_inputs_changed")
        self.spec.write_bytes(raw)
        self.assertEqual(self.snapshot(),after)
        self.seq("undo")
        self.assertEqual(self.seq("verify-saved",*pins,ok=False)["state"],"undone")
        self.assertEqual(self.snapshot(),self.before)

    def test_generated_cid_and_new_point_one_undo(self):
        steps = [dict(id="wire",dependsOn=["screen","device"],operations=[binding()]),
                 dict(id="device",operations=[point_step()]),
                 dict(id="screen",operations=[make_page()])]
        put(self.spec,dict(revision=self.revision,steps=steps))
        plan = self.seq("plan")
        self.assertEqual(plan["state"],"planned")
        self.assertEqual([s["id"] for s in plan["steps"]],["device","screen","wire"])
        self.assertFalse(list(self.work.iterdir()))
        self.assertEqual(self.snapshot(),self.before)
        pin = ("--plan-hash",plan["planHash"])
        result = self.seq("advance",*pin)
        self.assertTrue(result["readback"])
        self.assertEqual(plan["changeImpact"], result["changeImpact"])
        self.assertEqual(result["files"],3)
        page = json.loads((self.page.parent/"shift.tui").read_bytes())
        widget = page["widgets"][0]
        self.assertEqual(widget["props"]["readDevice"]["address"],"8")
        self.assertIn(widget["widgetId"],(self.page.parent/"shift.lua").read_text("utf8"))
        self.assertEqual(self.seq("status")["state"],"applied")
        self.assertFalse(self.seq("advance",*pin)["written"])
        self.assertTrue(self.seq("undo",*pin)["written"])
        self.assertEqual(self.seq("status")["state"],"undone")
        self.assertFalse(self.seq("undo")["written"])
        self.assertFalse(self.seq("advance",ok=False)["written"])
        self.assertEqual(self.snapshot(),self.before)

    def test_only_valid_scope_can_use_a_generated_id(self):
        bad = binding()
        bad["target"]["pageId"] = "overview"
        put(self.spec,dict(revision=self.revision,steps=[
            dict(id="screen",operations=[make_page()]),dict(id="bind",operations=[bad])]))
        result = self.seq("advance",ok=False)
        self.assertEqual(result["code"],"unresolved_sequence_ref")
        self.assertEqual(self.snapshot(),self.before)
        self.assertFalse(list(self.work.iterdir()))

    def test_brief_preserves_plan_and_counts_all_generated_ids(self):
        widgets = [dict(type="lcd", x=10+90*(n%5), y=10+45*(n//5),
                        width=85, height=42, tempRef="v"+str(n)) for n in range(20)]
        page = dict(make_page(), widgets=widgets, lua="-- local\n")
        put(self.spec, dict(revision=self.revision, steps=[dict(id="screen", operations=[page])]))
        full = self.seq("plan")
        plan = self.seq("plan", "--brief")
        for key in ("planHash", "workHash", "integrity"):
            self.assertEqual(plan[key], full[key])
        for key in ("writeImpact", "reviews", "fingerprint"):
            self.assertEqual(plan["changeImpact"][key], full["changeImpact"][key])
        self.assertNotIn("samples", plan["changeImpact"]["objects"])
        self.assertNotIn("tempRefMap", plan["steps"][0])
        self.assertEqual(plan["steps"][0]["tempRefOmitted"], 20)
        pin = ("--plan-hash", plan["planHash"])
        result = self.seq("advance", "--brief", *pin)
        self.assertTrue(result["readback"])
        self.assertEqual(plan["changeImpact"], result["changeImpact"])
        step = self.seq("status")["steps"][0]
        self.assertEqual((step["tempRefCount"], len(step["tempRefMap"]), step["tempRefOmitted"]),
                         (20, 16, 4))
        self.assertTrue(self.seq("undo", *pin)["written"])
        self.assertEqual(self.snapshot(), self.before)

    def test_status_rejects_modified_summary(self):
        put(self.spec,dict(revision=self.revision,operations=[title("A")]))
        self.seq("advance")
        receipt = self.work/"sequence.receipt.json"
        row = json.loads(receipt.read_bytes())
        row["steps"][0]["checks"] = 1234
        put(receipt,row)
        saved = self.snapshot()
        self.assertEqual(self.seq("status",ok=False)["code"],"receipt_changed")
        self.assertEqual(self.seq("advance",ok=False)["code"],"receipt_changed")
        self.assertEqual(self.snapshot(),saved)

    def test_pins_and_manual_changes(self):
        put(self.spec,dict(revision=self.revision,operations=[title("private-test-value")]))
        plan = self.seq("plan")
        put(self.spec,dict(revision=self.revision,operations=[title("B")]))
        self.assertEqual(self.seq("advance","--plan-hash",plan["planHash"],ok=False)["code"],"plan_changed")
        self.assertEqual(self.snapshot(),self.before)
        self.seq("advance")
        script = self.page.with_suffix(".lua")
        script.write_bytes(script.read_bytes()+b"\n-- manual\n")
        manual = self.snapshot()
        self.assertTrue(self.seq("status")["projectChanged"])
        self.seq("undo",ok=False)
        self.assertEqual(self.seq("advance",ok=False)["code"],"already_saved_project_changed")
        self.assertEqual(self.snapshot(),manual)

    def test_later_goal_must_not_cancel_earlier_acceptance(self):
        put(self.spec,dict(revision=self.revision,steps=[
            dict(id="one",operations=[title("A")]),
            dict(id="two",operations=[dict(title("B"),id="change")])]))
        result = self.seq("advance",ok=False)
        self.assertEqual(result["code"],"sequence_acceptance_conflict")
        self.assertEqual(self.snapshot(),self.before)
        self.assertFalse(list(self.work.iterdir()))

    def test_stale_or_changed_input_never_becomes_an_implicit_retry(self):
        put(self.spec,dict(revision=self.revision,operations=[title("A")]))
        self.page.write_bytes(self.page.read_bytes()+b"\n")
        manual = self.snapshot()
        self.assertEqual(self.seq("advance",ok=False)["code"],"stale_workspace")
        self.assertEqual(self.snapshot(),manual)
        self.assertFalse(list(self.work.iterdir()))
