"""Exercise saved request history, including independent reopening for every command."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SCRIPTS))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import file_round
import hmi
import hmi_tasks as io
from request_history import RequestHistory, undo_request
import template_sync
from test_widget_round import add, create_pair, plan, save


class RequestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        self.root = folder/"source"
        self.request = folder/"history"
        self.request.mkdir()
        shutil.copytree(SCRIPTS.parent/"assets/starter",self.root)
        self.ui = self.root/"pages/home.tui"

    def journal(self):
        return RequestHistory(self.root,self.request)

    def snapshot(self):
        return {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}

    def test_native_transaction_checked_before_and_after_resolving_drive_alias(self):
        args = SimpleNamespace(command="inspect",project=self.root/"project.tnp")
        canonical = self.root.with_name("physical-source")
        for busy in (self.root, canonical):
            with patch.object(Path,"resolve",return_value=canonical), \
                 patch("file_recovery.native_busy",side_effect=lambda path: path == busy):
                state = hmi.pending_file_edit(args)
                self.assertEqual(state["state"],"designerWritePending")
                self.assertFalse(state["automaticReplay"])
                self.assertIsNone(state["nextPlan"])

    def test_interrupted_request_cli_requires_reconciliation_before_next_plan(self):
        args = self.enroll(plan(self.root, *create_pair()))
        before = self.snapshot()
        script = SCRIPTS/"hmi.py"
        def cli(command, *flags, code=0, interrupt=False):
            run = [sys.executable,"-I","-B","-X","utf8"]
            if interrupt:
                run += ["-c", """
import os,runpy,sys
from pathlib import Path
sys.argv.pop(0)
sys.path.insert(0,str(Path(sys.argv[0]).parent))
import hmi_tasks
replace = hmi_tasks._replace_checked
def publish_one(*args):
    replace(*args)
    os._exit(86)
hmi_tasks._replace_checked = publish_one
runpy.run_path(sys.argv[0], run_name="__main__")
"""]
            env = {k:v for k,v in os.environ.items() if k != "TN_HMI_DESIGNER_PATH"}
            proc = subprocess.run([*run,str(script),command,str(self.root),*map(str,flags)],
                                  env=env,capture_output=True,timeout=30)
            self.assertEqual(proc.returncode,code,(proc.stderr,proc.stdout))
            if not interrupt:
                return json.loads(proc.stdout)
        group = ["--request-dir",self.request]
        changes = ["--changes-file",args.changes_file]
        for command, extra, output, previous in (
            ("apply",changes,args.receipt,"empty"),("undo",[],self.journal().output,"saved")
        ):
            baseline = self.snapshot()
            cli(command,*group,*extra,interrupt=True,code=86)
            interrupted = self.snapshot()
            self.assertEqual(sum(interrupted[p]!=baseline[p] for p in (self.ui,self.ui.with_suffix(".lua"))),1)
            for name, flags in (("inspect",[]),("check",[]),("history",group),("handoff",group)):
                info=cli(name,*flags,code=1)
                self.assertEqual(info["state"],"writePending")
                self.assertIsNone(info["nextPlan"])
                if flags:
                    self.assertEqual(info["candidateReceipts"],[output.name])
            inspected=cli("recover","--receipt",output)
            self.assertEqual(inspected["state"],"pendingRollback")
            self.assertEqual({f["state"] for f in inspected["files"]},{"before","after"})
            self.assertEqual(self.snapshot(),interrupted)
            self.assertEqual(cli("recover","--receipt",output,"--repair")["state"],"rolledBack")
            self.assertEqual(self.snapshot(),baseline)
            self.assertEqual(cli("history",*group)["state"],previous)
            self.assertTrue(cli(command,*group,*extra)["success"])
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(cli("history",*group)["state"],"undone")

    def enroll(self,changes):
        journal = self.journal()
        args = SimpleNamespace(project=self.root,changes_file=journal.plan(len(journal.batches)+1),command="apply")
        save(args.changes_file,changes)
        journal.enroll(args)
        return args

    def apply(self,*args):
        result=file_round.edit_round(self.enroll(plan(self.root,*args)),hmi.check)
        self.assertTrue(result["success"],result)
        return result

    def undo(self):
        return undo_request(self.journal(),hmi.check)

    def test_reopen_and_reverse_multiple_edits_on_same_page_and_lua(self):
        before=self.snapshot()
        self.apply(*create_pair())
        self.apply([dict(op="copyWidgets",sources=dict(bt1="copy",la1="second"),dx=420,dy=0)],
                   [dict(op="appendText",newText='function onClick{{cid:copy}}() ui:set("{{cid:second}}","local only") end')])
        summary=self.journal().describe(True)
        self.assertEqual(len(summary["batches"]),2)
        self.assertNotIn("local only",json.dumps(summary))
        self.assertEqual(summary["nextPlan"],"0003.plan.json")
        self.assertEqual(summary["changedSinceLastSave"],[])
        with patch.object(io,"commit_files",wraps=io.commit_files) as commit:
            result=self.undo()
            self.assertTrue(result["success"],result)
            self.assertEqual(commit.call_count,1)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.journal().describe()["state"],"undone")
        with self.assertRaisesRegex(ValueError,"already been undone"):
            self.undo()

    def test_interleaved_and_later_manual_changes_are_classified_and_retained(self):
        self.apply([add("button","ack")])
        page=io.read_json(self.ui)
        page["widgets"][0]["props"]["text"]="manual title"
        save(self.ui,page)
        self.apply([dict(op="replace",pathComponents=["widgets",1,"x"],oldValue=48,newValue=51)])
        page=io.read_json(self.ui)
        page["widgets"][1]["y"]=212
        save(self.ui,page)
        summary=self.journal().describe()
        self.assertEqual(summary["changedBetweenBatches"],["pages/home.tui"])
        self.assertEqual(summary["changedSinceLastSave"],["pages/home.tui"])
        self.assertTrue(self.undo()["success"])
        first,second=io.read_json(self.ui)["widgets"]
        self.assertEqual(first["props"]["text"],"manual title")
        self.assertEqual((second["x"],second["y"]),(48,212))

    def test_first_batch_conflict_does_not_undo_the_second_batch(self):
        self.apply([add("button","ack")])
        self.apply([add("label","msg",440)])
        page=io.read_json(self.ui)
        page["widgets"][2]["x"]=201
        save(self.ui,page)
        before=self.snapshot()
        result=self.undo()
        self.assertEqual(result["batch"],1)
        self.assertFalse(result["written"])
        self.assertFalse(self.journal().output.exists())
        self.assertEqual(self.snapshot(),before)

    def test_no_partial_undo_on_receipt_write_failure(self):
        self.apply(*create_pair())
        self.apply([add("lcd","reading",550)])
        before=self.snapshot()
        with patch.object(io,"write_new",side_effect=OSError("receipt unavailable")):
            with self.assertRaises(io.TaskError):
                self.undo()
        self.assertEqual(self.snapshot(),before)
        self.assertTrue(self.undo()["success"])

    @unittest.skipUnless(sys.platform=="win32","Windows rename sharing")
    def test_windows_reader_released_during_replace(self):
        before=self.snapshot()
        with self.ui.open("rb") as reader:
            with patch.object(io.time,"sleep",side_effect=lambda delay:reader.close()) as wait:
                self.apply([add("button","ack")])
                self.assertTrue(wait.called)
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    @unittest.skipUnless(sys.platform=="win32","Windows rename sharing")
    def test_reader_replaced_file_during_backoff(self):
        before=self.ui.read_bytes()
        args=self.enroll(plan(self.root,[add("label","msg")]))
        with self.ui.open("rb") as reader:
            def race(delay):
                reader.close()
                self.ui.write_bytes(before+b" ")
            with patch.object(io.time,"sleep",side_effect=race):
                with self.assertRaises(io.TaskError) as failure:
                    file_round.edit_round(args,hmi.check)
        self.assertEqual(failure.exception.code,"stale_source")
        self.assertEqual(self.ui.read_bytes(),before+b" ")
        self.assertFalse(args.receipt.exists())
        self.assertEqual(self.journal().describe()["state"],"empty")

    @unittest.skipUnless(sys.platform=="win32","Windows rename sharing")
    def test_persistent_lua_reader_rolls_back_page_without_stranding_request(self):
        before=self.snapshot()
        args=self.enroll(plan(self.root,*create_pair()))
        with self.ui.with_suffix(".lua").open("rb"):
            with self.assertRaises(io.TaskError) as failure:
                file_round.edit_round(args,hmi.check)
            self.assertEqual(failure.exception.code,"commit_rolled_back")
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(list(self.request.iterdir()),[args.changes_file])
        self.assertTrue(file_round.edit_round(args,hmi.check)["success"])
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_cannot_undo_one_enrolled_batch_or_change_the_plan(self):
        self.apply(*create_pair())
        journal=self.journal()
        before=self.snapshot()
        args=SimpleNamespace(project=self.root,command="undo",changes_file=journal.plan(1),
                             receipt=journal.batches[0][0])
        with self.assertRaisesRegex(ValueError,"grouped request"):
            file_round.edit_round(args,hmi.check)
        journal.plan(1).write_bytes(b"{}")
        report=self.journal().describe()
        self.assertEqual(report["missingOrChangedEvidence"],["0001.plan.json"])
        self.assertIsNone(report["nextPlan"])
        with self.assertRaisesRegex(ValueError,"changed request evidence"):
            self.undo()
        self.assertEqual(self.snapshot(),before)

    def test_history_rejects_spliced_receipts_and_other_project_copy(self):
        self.apply([add("label","msg")])
        self.apply([add("button","ack")])
        clone=self.root.with_name("clone")
        shutil.copytree(self.root,clone)
        with self.assertRaisesRegex(ValueError,"project changed"):
            RequestHistory(clone,self.request)
        first=self.journal().batches[0][0]
        first.write_bytes(first.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"order"):
            self.journal()

    def test_another_batch_saved_while_undo_is_prepared(self):
        self.apply(*create_pair())
        old=self.journal()
        self.apply([add("lcd","more",520)])
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"history changed"):
            undo_request(old,hmi.check)
        self.assertEqual(self.snapshot(),before)

    def test_handoff_omits_private_inputs_and_can_refresh_after_undo(self):
        before=self.snapshot()
        self.apply(*create_pair())
        self.assertTrue(self.journal().handoff()["written"])
        path=self.root/".tn-ai/source-handoff.json"
        record=io.read_json(path)
        self.assertEqual(record["state"],"saved")
        self.assertEqual({row["path"] for row in record["files"]},{"pages/home.tui","pages/home.lua"})
        self.assertTrue(all(row["after"]==io.sha((self.root/row["path"]).read_bytes()) for row in record["files"]))
        for value in ("onClick","projectKey","oldText","tempRefMap","undoSha256",str(self.root)):
            self.assertNotIn(value,path.read_text(encoding="utf-8"))
        self.assertFalse(self.journal().handoff()["written"])
        self.assertTrue(self.undo()["success"])
        self.assertTrue(self.journal().handoff()["written"])
        self.assertEqual(io.read_json(path)["state"],"undone")
        self.assertEqual({k:v for k,v in self.snapshot().items() if k!=path},before)

    def test_handoff_preserves_unrelated_file_and_observes_project_lock(self):
        self.apply(*create_pair())
        folder=self.root/".tn-ai"
        folder.mkdir(exist_ok=True)
        path=folder/"source-handoff.json"
        lock=self.root/".hmi-task.lock"
        lock.write_bytes(b"other")
        with self.assertRaises(io.TaskError):
            self.journal().handoff()
        self.assertFalse(path.exists())
        lock.unlink()
        path.write_bytes(b'{"user":"private"}')
        with self.assertRaisesRegex(ValueError,"unrelated"):
            self.journal().handoff()
        self.assertEqual(path.read_bytes(),b'{"user":"private"}')

    def test_undo_rechecks_unchanged_script_after_validation(self):
        self.apply([add("button","ack")])
        before=self.ui.read_bytes()
        def race(*args,**kwargs):
            result=hmi.check(*args,**kwargs)
            self.ui.with_suffix(".lua").write_bytes(b"function onClickbt1() end")
            return result
        with self.assertRaisesRegex(ValueError,"Source changed"):
            undo_request(self.journal(),race)
        self.assertEqual(self.ui.read_bytes(),before)
        self.assertFalse(self.journal().output.exists())

    def test_undo_rechecks_manifest_after_validation(self):
        self.apply([add("button","ack")])
        before=self.ui.read_bytes()
        def race(*args,**kwargs):
            result=hmi.check(*args,**kwargs)
            entry=self.root/"project.tnp"
            entry.write_bytes(entry.read_bytes()+b" ")
            return result
        with self.assertRaisesRegex(ValueError,"manifest changed"):
            undo_request(self.journal(),race)
        self.assertEqual(self.ui.read_bytes(),before)
        self.assertFalse(self.journal().output.exists())

    def test_apply_rechecks_plan_manifest_and_history_after_validation(self):
        self.apply([add("label","first")])
        args=self.enroll(plan(self.root,[add("button","ack")]))
        before=self.snapshot()
        for source in (args.changes_file,self.root/"project.tnp",args.journal.plan(1)):
            with self.subTest(file=source.name):
                original=source.read_bytes()
                def race(*a,**kw):
                    result=hmi.check(*a,**kw)
                    source.write_bytes(original+b" ")
                    return result
                with self.assertRaisesRegex(ValueError,"changed"):
                    file_round.edit_round(args,race)
                self.assertEqual(source.read_bytes(),original+b" ")
                self.assertFalse(args.receipt.exists())
                self.assertFalse(args.receipt.with_name(args.receipt.name+".undo.json").exists())
                source.write_bytes(original)
                self.assertEqual(self.snapshot(),before)

    def test_scalar_undo_never_combines_a_manual_segment_with_an_old_address(self):
        self.root=self.root.with_name("monitoring")
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring",self.root)
        page=self.root/"pages/overview.tui"
        journal=self.journal()
        edit=dict(op="replace",pathComponents=["widgets",3,"props","readDevice","address"],
                  oldValue="0",newValue="2")
        change=dict(path="pages/overview.tui",expectedSha256=io.sha(page.read_bytes()),changes=[edit])
        args=self.enroll(dict(projectId=journal.project_id,projectKey=journal.project,files=[change]))
        self.assertTrue(file_round.edit_round(args,hmi.check)["success"])
        doc=io.read_json(page)
        doc["widgets"][0]["props"]["text"]="manual title"
        binding=doc["widgets"][3]["props"]["readDevice"]
        binding["segment"]="RW"
        save(page,doc)
        before=self.snapshot()
        self.assertFalse(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)
        self.assertFalse(self.journal().output.exists())
        binding["segment"]="LW"
        save(page,doc)
        self.assertTrue(self.undo()["success"])
        restored=io.read_json(page)["widgets"]
        self.assertEqual(restored[3]["props"]["readDevice"]["address"],"0")
        self.assertEqual(restored[0]["props"]["text"],"manual title")

    def test_checkpoint_after_a_shared_file_edit_then_sync_and_undo(self):
        self.root=self.root.with_name("monitoring")
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring",self.root)
        base=self.request.parent
        first=SimpleNamespace(project=self.root,changes_file=base/"init.json",dry_run=False,receipt=base/"created.json")
        journal=self.journal()
        points=dict(pressure="1001",command="1002")
        save(first.changes_file,dict(projectId=journal.project_id,projectKey=journal.project,template="overview",
             sources=points,instances=[dict(pageId=code,create=True,points=points) for code in ("unit_a","unit_b")]))
        created=template_sync.sync(first,hmi.check)
        self.assertEqual(created["pending"],[])
        def sync(checkpoint):
            args=SimpleNamespace(project=self.root,command="sync",template="overview",changes_file=None,
                                 dry_run=False,checkpoint=checkpoint)
            self.journal().enroll(args)
            return template_sync.sync(args,hmi.check)
        pages=[self.root/"pages"/(code+".tui") for code in ("overview","unit_a","unit_b")]
        def title(doc):
            return next(w for w in doc["widgets"] if w["widgetId"]=="title")
        for i,page in enumerate(pages):
            doc=io.read_json(page)
            title(doc)["props"]["text"]="common v1" if i<2 else "local"
            save(page,doc)
        before=self.snapshot()
        recorded=sync(True)
        self.assertTrue(recorded["success"])
        self.assertEqual(recorded["files"],[])
        self.assertEqual(recorded["baselineUpdates"],["unit_a","unit_b"])
        self.assertEqual(self.journal().describe()["batches"][0]["templateBaselineCount"],2)
        self.assertEqual(sync(True)["baselineUpdates"],[])
        self.assertEqual(len(self.journal().batches),1)
        master=io.read_json(pages[0])
        index=master["widgets"].index(title(master))
        change=dict(path="pages/overview.tui",expectedSha256=io.sha(pages[0].read_bytes()),
                    changes=[dict(op="replace",pathComponents=["widgets",index,"props","text"],
                                  oldValue="common v1",newValue="common v2")])
        args=self.enroll(dict(projectId=journal.project_id,projectKey=journal.project,files=[change]))
        self.assertTrue(file_round.edit_round(args,hmi.check)["success"])
        pending=self.snapshot()
        self.assertFalse(sync(True)["success"])
        self.assertEqual(self.snapshot(),pending)
        self.assertTrue(sync(False)["success"])
        self.assertEqual([title(io.read_json(p))["props"]["text"] for p in pages],
                         ["common v2","common v2","local"])
        self.assertEqual(len(self.journal().batches),3)
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_template_creation_followed_by_edit_and_grouped_undo(self):
        self.root=self.root.with_name("monitoring")
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring",self.root)
        before=self.snapshot()
        journal=self.journal()
        args=SimpleNamespace(project=self.root,command="sync",dry_run=False,changes_file=journal.plan(1))
        save(args.changes_file,dict(projectId=journal.project_id,projectKey=journal.project,
             template="overview",sources=dict(pressure="1001",command="1002"),
             instances=[dict(pageId="unit_a",create=True,points=dict(pressure="1001",command="1002"))]))
        journal.enroll(args)
        self.assertTrue(template_sync.sync(args,hmi.check)["success"])
        page=self.root/"pages/unit_a.tui"
        change=dict(path="pages/unit_a.tui",expectedSha256=io.sha(page.read_bytes()),changes=[add("label","local")])
        args=self.enroll(dict(projectId=journal.project_id,projectKey=journal.project,files=[change]))
        self.assertTrue(file_round.edit_round(args,hmi.check)["success"])
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
