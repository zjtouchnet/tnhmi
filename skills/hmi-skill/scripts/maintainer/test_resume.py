"""Read real CLI checkpoints in disposable projects, including terminated writers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_project_changes import SCRIPTS, build, put
import hmi_tasks as io


STOP_WRITER = """
import os
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import hmi
import hmi_tasks as io

receipt, boundary, *args = sys.argv[2:]
publish = io.write_new

def stop(path, data):
    if path == Path(receipt):
        if boundary == 'after':
            publish(path, data)
        os._exit(71)
    return publish(path, data)

io.write_new = stop
sys.argv = ['hmi.py', *args]
sys.exit(hmi.main())
"""


class ResumeTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory(prefix="hmi-resume-")
        self.addCleanup(owner.cleanup)
        self.root = Path(owner.name).resolve()
        self.project = build(self.root / "project")
        self.folder = self.root / "work"
        self.folder.mkdir()
        self.page = self.project.parent / "pages/home.tui"
        self.steps = self.root / "steps.json"
        revision = self.cli("objects", self.project)["revision"]
        self.request = dict(revision=revision, operations=[dict(id="caption", set=dict(text="new-text"),
                            target=dict(kind="widget", pageId="home", id="title_label"))])
        put(self.steps, self.request)

    def execute(self, *args):
        return subprocess.run([sys.executable, "-B", "-I", *map(str, args)], cwd=self.root,
                              env={k:v for k,v in os.environ.items() if k != "TN_HMI_DESIGNER_PATH"},
                              capture_output=True, timeout=45)

    def cli(self, *args, code=0):
        proc = self.execute(SCRIPTS / "hmi.py", *args)
        self.assertEqual(proc.returncode, code, (proc.stdout[:700], proc.stderr[:700]))
        return json.loads(proc.stdout)

    def round(self, kind, action, *args):
        return self.cli(kind, self.project, action, "--work-dir", self.folder, *args)

    def read_files(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def resume(self, *args, code=0):
        files = self.read_files()
        result = self.cli("resume", self.project, "--work-dir", self.folder, *args, code=code)
        self.assertEqual(self.read_files(), files)
        self.assertIs(result["written"], False)
        self.assertIs(result["automaticReplay"], False)
        self.assertNotIn("new-text", json.dumps(result))
        return result

    def test_brief_resume_excludes_untrusted_text_and_ids(self):
        from project_resume import brief
        data = dict(kind="workflow", state="waiting", saved=False, code="private-name",
                    pending=dict(ready=["private-name"*5000]), workHash="private-name",
                    revision="private-name", nextAction="private-name", journalState="private-name")
        result = brief(data)
        self.assertNotIn("private-name", json.dumps(result))
        self.assertLess(len(json.dumps(result)), 512)
        self.assertFalse(result["saved"])
        self.assertFalse(result["automaticReplay"])
        self.assertEqual(brief(dict(state="private-name", saved=True))["state"], "blocked")
        for state in ("blocked", "stale", "write_pending"):
            for value in (True, False, None):
                facts = brief(dict(state=state, saved=value, code="project_revision_changed"))
                self.assertEqual(facts["saveVerdict"], "unknown")
                self.assertIn("UNKNOWN", facts["finding"])
        self.assertIsNone(brief(dict(state="write_pending", saved=True))["saved"])
        self.assertEqual(brief(dict(state="stale", saved=True))["saved"], True)

    def test_shared_lua_resume_checks_receipts_and_interrupted_writers(self):
        import project_builder as pb
        import shared_lua_plan
        self.project = self.folder / "Line"
        plan, receipt, spec, old, new = (self.folder / f for f in (
            "plan.json", "receipt.json", "spec.json", "before.lua", "after.lua"))
        put(spec, dict(name="Line", displayName="Line", size=[1280, 800],
                       points=[[1001, "T", "INT16", 0]], pages=[
                           dict(page=dict(ui_code=k, displayName=k),
                                design=dict(metrics=[["t", "Temperature", ["0", "1001"]]]))
                           for k in ("home", "detail")]))
        old.write_bytes(b"local rate=3\n")
        new.write_bytes(b"local rate=4\n")
        pb.create(pb.input_spec(spec, old), self.project)
        proposal = shared_lua_plan.prepare(self.project, spec, old, new, plan)
        args = ("--shared-lua", "--work-hash", proposal["planHash"])
        self.assertEqual(self.resume(*args)["state"], "ready")
        self.assertEqual(self.resume("--shared-lua", "--work-hash", "0"*64, code=3)["code"],
                         "work_hash_mismatch")
        self.assertEqual(self.resume(*args, "--steps-file", self.steps, code=3)["code"], "ambiguous_checkpoint")
        for name in ("r.json.undone.json", "other.recovery.json", "workflow.json"):
            other = self.folder / name
            other.write_bytes(b"{}")
            self.assertEqual(self.resume(*args, code=3)["code"], "ambiguous_checkpoint")
            other.unlink()
        initial = {p:p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        for action, final in (("apply", "applied"), ("undo", "undone")):
            out = receipt if action == "apply" else self.folder / "receipt.json.undone.json"
            for boundary, expected in (("before", "pendingRollback"), ("after", "committed")):
                proc = self.execute("-c", STOP_WRITER, SCRIPTS, out, boundary, action, self.project,
                                    "--changes-file", plan, "--receipt", receipt)
                self.assertEqual(proc.returncode, 71, (proc.stdout[:200], proc.stderr[:200]))
                result = self.resume(*args, code=3)
                self.assertEqual((result["state"], result["journalState"], result["saved"]),
                                 ("write_pending", expected, None))
                self.assertEqual(result["journalAction"], "undo" if action == "undo" else "save")
                self.cli("recover", self.project, "--receipt", out, "--repair")
            check = self.resume(*args)
            self.assertEqual(check["state"], final)
            self.assertTrue(check["checkpointVerified"])
            self.assertFalse(check["businessVerified"])
            self.assertIs(check["saved"], action == "apply")
            self.assertEqual(check, self.cli("resume", self.folder, "--work-dir", self.folder, *args))
            short = self.resume(*args, "--brief")
            self.assertEqual(short["state"], final)
            self.assertEqual(short["saveVerdict"], "verified_saved" if action == "apply" else "verified_undone")
            self.assertEqual(short["saved"], check["saved"])
            self.assertNotIn(proposal["planHash"], json.dumps(short))
            self.assertNotIn(check["revision"], json.dumps(short))
            page = self.project/"pages/home.tui"
            prior = page.read_bytes()
            page.write_bytes(prior+b"\n")
            self.assertEqual(self.resume(*args, code=3)["state"], "stale")
            short = self.resume(*args, "--brief", code=3)
            self.assertEqual(short["code"], "project_revision_changed")
            self.assertEqual(short["saveVerdict"], "unknown")
            self.assertIsNone(short["saved"])
            page.write_bytes(prior)
        self.assertEqual(initial, {p:p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    def crash(self, kind, action, boundary, *args):
        receipt = self.folder / (kind + ".receipt.json" + (".undone.json" if action == "undo" else ""))
        proc = self.execute("-c", STOP_WRITER, SCRIPTS, receipt, boundary, kind, self.project, action,
                            "--work-dir", self.folder, *args)
        self.assertEqual(proc.returncode, 71, (proc.stdout[:700], proc.stderr[:700]))
        self.assertTrue(receipt.with_name(receipt.name + ".recovery.json").exists())

    def test_workflow_rollback_finalize_and_stale_saved_revision(self):
        prepared = self.round("workflow", "prepare", "--operations-file", self.steps)
        pin = ("--work-hash", prepared["workHash"])
        self.assertEqual(self.resume(*pin)["state"], "ready")
        original = self.page.read_bytes()
        self.crash("workflow", "advance", "before", *pin)
        self.assertNotEqual(self.page.read_bytes(), original)
        result = self.resume(code=3)
        self.assertEqual((result["state"], result["journalState"], result["saved"]),
                         ("write_pending", "pendingRollback", None))
        self.round("workflow", "recover", "--repair")
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual(self.resume(*pin)["state"], "ready")
        self.crash("workflow", "advance", "after", *pin)
        result = self.resume(code=3)
        self.assertEqual((result["journalState"], result["saved"]), ("committed", None))
        self.round("workflow", "recover", "--repair")
        self.assertIs(self.resume(*pin)["saved"], True)
        work = self.folder / "workflow.json"
        work.write_bytes(work.read_bytes() + b"\n")
        self.assertEqual(self.resume(*pin, code=3)["code"], "inputs_changed")
        self.page.write_bytes(original)
        result = self.resume(code=3)
        self.assertEqual((result["state"], result["code"], result["saved"]), ("stale", "project_changed", None))

    def test_sequence_original_input_and_interrupted_undo(self):
        steps = ("--steps-file", self.steps)
        self.assertEqual(self.resume(code=3)["code"], "checkpoint_missing")
        plan = self.round("sequence", "plan", *steps)
        pin = ("--work-hash", plan["workHash"])
        self.assertEqual(self.resume(*steps, *pin)["state"], "ready")
        source = self.steps.read_bytes()
        self.steps.write_bytes(source + b"\n")
        self.assertEqual(self.resume(*steps, *pin, code=3)["code"], "inputs_changed")
        self.steps.write_bytes(source)
        original = self.page.read_bytes()
        self.page.write_bytes(original + b"\n")
        self.assertEqual(self.resume(*steps, *pin, code=3)["code"], "project_changed")
        self.page.write_bytes(original)
        self.crash("sequence", "advance", "before", *steps)
        self.assertEqual(self.resume(code=3)["journalState"], "pendingRollback")
        self.round("sequence", "recover", "--repair")
        self.round("sequence", "advance", *steps, "--plan-hash", plan["planHash"])
        self.assertEqual(self.resume(*steps, *pin)["state"], "applied")
        self.crash("sequence", "undo", "after")
        result = self.resume(code=3)
        self.assertEqual((result["journalAction"], result["journalState"], result["saved"]),
                         ("undo", "committed", None))
        self.round("sequence", "recover", "--repair")
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual(self.resume()["state"], "undone")

    def test_pending_and_same_failed_worker_inputs(self):
        acceptance = dict(kind="widget", pageId="home", widgetId="title_label",
                          pathComponents=["props", "text"], equals="required-caption")
        put(self.steps, [dict(id="caption", request="查找页面 home", acceptance=[acceptance])])
        prepared = self.round("workflow", "prepare", "--requests-file", self.steps)
        pin = ("--work-hash", prepared["workHash"])
        self.assertEqual(self.resume(*pin)["pending"]["ready"], ["caption"])
        old = io.read_json(self.page)["widgets"][0]["props"]["text"]
        change = dict(op="replace", pathComponents=["widgets", 0, "props", "text"],
                      oldValue=old, newValue="wrong-caption")
        path = self.folder / "caption.task.json"
        put(path, dict(id="caption", revision=prepared["revision"],
                       files=[dict(path="pages/home.tui", expectedSha256=io.sha(self.page.read_bytes()),
                                   changes=[change])]))
        failure = self.cli("workflow", self.project, "advance", "--work-dir", self.folder, *pin, code=1)
        self.assertEqual(failure["state"], "needs_correction")
        self.assertEqual(self.resume(*pin, code=3)["code"], "same_failed_input")
        fixed = io.read_json(path)
        fixed["files"][0]["changes"][0]["newValue"] = "required-caption"
        put(path, fixed)
        self.assertEqual(self.resume(*pin)["nextAction"], "review_workflow_plan")


if __name__ == "__main__":
    unittest.main()
