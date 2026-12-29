"""End-to-end workflow behavior with the portable CLI and isolated native files."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_project_changes import SCRIPTS, build, put
import hmi_tasks as io
import project_workflow as flow


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.temp = Path(owner.name).resolve()
        self.site = self.temp/"site"
        self.entry = build(self.site)
        self.work = self.temp/"round"
        self.work.mkdir()
        self.ui = self.site/"pages/home.tui"
        self.lua = self.ui.with_suffix(".lua")
        self.receipt = self.work/"workflow.receipt.json"
        self.old = self.state()

    def state(self):
        return {p:p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def cli(self,action,*args,ok=True):
        run = subprocess.run([sys.executable,"-I","-B",SCRIPTS/"hmi.py","workflow",self.entry,
                              action,"--work-dir",self.work,*args],cwd=self.temp,capture_output=True,
                              timeout=40,env={k:v for k,v in os.environ.items() if k!="TN_HMI_DESIGNER_PATH"})
        self.assertNotIn(b"keep-private",run.stdout)
        self.assertEqual(run.returncode,0 if ok else 1,(run.stdout[:480],run.stderr[:350]))
        return json.loads(run.stdout)

    def prepare(self,names=("a","b","lua")):
        requests = [dict(id=name,request="查找页面 home",dependsOn=["a"] if name=="lua" else [])
                    for name in names]
        put(self.temp/"input.json",requests)
        r = self.cli("prepare","--requests-file",self.temp/"input.json")
        self.revision = r["revision"]
        return r

    def fragment(self,name,index,value,expected=None):
        widget = io.read_json(self.ui)["widgets"][index]
        change = dict(op="replace",pathComponents=["widgets",index,"props","text"],
                      oldValue=widget["props"]["text"],newValue=value)
        row = dict(path="pages/home.tui",expectedSha256=io.sha(self.ui.read_bytes()),changes=[change])
        test = dict(kind="widget",pageId="home",widgetId=widget["widgetId"],
                    pathComponents=["props","text"],equals=value if expected is None else expected)
        put(self.work/(name+".task.json"),dict(id=name,revision=self.revision,files=[row],checks=[test]))

    def args(self,action):
        return SimpleNamespace(project=self.entry,command="workflow",action=action,work_dir=self.work,
                               designer=None,request=None,requests_file=None,plan_hash=None)

    def test_parallel_tasks_in_one_round_with_retry_and_undo(self):
        work = self.prepare()
        self.assertEqual(work["waves"],[["a","b"],["lua"]])
        self.assertEqual(self.cli("status")["ready"],["a","b"])
        self.fragment("a",0,"new title")
        self.assertEqual(self.cli("apply",ok=False)["pending"],["b","lua"])
        self.fragment("b",1,"new caption")
        self.assertEqual(self.cli("status")["ready"],["lua"])
        script = dict(path="pages/home.lua",expectedSha256=io.sha(self.lua.read_bytes()),
                      changes=[dict(op="appendText",newText="\nfunction sampleReading() return 42 end\n")])
        put(self.work/"lua.task.json",dict(id="lua",revision=self.revision,files=[script],
            checks=[dict(kind="lua",path=script["path"],contains="function sampleReading()")]))
        plan = self.cli("plan")
        self.assertEqual((plan["checks"],plan["files"]),(3,2))
        self.assertEqual(self.state(),self.old)
        result = self.cli("apply","--plan-hash",plan["planHash"])
        self.assertEqual(result["integrity"],plan["integrity"])
        self.assertTrue(result["readback"])
        self.assertIn(b"sampleReading",self.lua.read_bytes())
        applied = self.state()
        self.assertFalse(self.cli("apply")["written"])
        self.assertEqual(self.state(),applied)
        self.assertEqual(self.cli("status")["state"],"applied")
        self.assertTrue(self.cli("undo")["written"])
        self.assertFalse(self.cli("undo")["written"])
        self.assertEqual(self.cli("apply",ok=False)["state"],"undone")
        self.assertEqual(self.state(),self.old)

    def test_plan_without_temporary_writes_and_apply_preserves_digest(self):
        self.prepare(("a",))
        self.fragment("a",0,"read-only preview")
        with patch("tempfile.mkdtemp",side_effect=PermissionError), patch.object(io,"write_new",side_effect=PermissionError):
            plan = flow.run(self.args("plan"))
        self.assertTrue(plan["success"])
        self.assertFalse(plan["written"])
        self.assertEqual(self.state(),self.old)
        self.assertEqual(self.cli("apply","--plan-hash",plan["planHash"])["planHash"],plan["planHash"])

    def test_merged_plan_requires_acceptance(self):
        self.prepare(("a",))
        self.fragment("a",0,"verified")
        path = self.work/"a.task.json"
        valid = io.read_json(path)
        put(path,dict(valid,checks=[dict(kind="unsupported")]))
        self.assertEqual(self.cli("plan",ok=False)["taskId"],"a")
        put(path,valid)
        digest = self.cli("apply")["planHash"]
        self.cli("undo")
        run = subprocess.run([sys.executable,"-I","-B",SCRIPTS/"hmi.py","apply",self.entry,
                              "--changes-file",self.work/(digest+".plan.json"),
                              "--receipt",self.work/"extra.json"],capture_output=True,timeout=30)
        self.assertNotEqual(run.returncode,0)
        self.assertIn(b"workflow apply",run.stdout)
        self.assertEqual(self.state(),self.old)

    def test_conflict_and_failed_check_repaired_by_owning_task(self):
        self.prepare(("a","b"))
        self.fragment("a",0,"alpha")
        self.fragment("b",0,"beta")
        self.assertEqual(set(self.cli("apply",ok=False)["taskIds"]),{"a","b"})
        self.fragment("b",1,"beta","wrong")
        blocked = self.cli("apply",ok=False)
        self.assertEqual(blocked["failures"][0]["taskId"],"b")
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.state(),self.old)
        self.fragment("b",1,"beta")
        self.assertEqual(self.cli("apply")["checks"],2)

    def test_reject_old_plan_and_preserve_manual_properties(self):
        self.prepare(("a",))
        self.fragment("a",0,"first")
        plan = self.cli("plan")
        self.fragment("a",0,"corrected")
        self.assertEqual(self.cli("apply","--plan-hash",plan["planHash"],ok=False)["code"],"plan_changed")
        self.assertEqual(self.state(),self.old)
        self.cli("apply")
        doc = io.read_json(self.ui)
        doc["widgets"][1]["props"]["text"] = "operator"
        put(self.ui,doc)
        self.assertTrue(self.cli("status")["projectChanged"])
        self.assertEqual(self.cli("apply",ok=False)["code"],"already_saved_project_changed")
        self.cli("undo")
        self.assertEqual(io.read_json(self.ui)["widgets"][1]["props"]["text"],"operator")

    def test_relink_task_with_real_graph_acceptance(self):
        prep = self.cli("prepare","--request","把点位 1001 改绑到 2002")
        check = dict(kind="link",source=dict(kind="widget",pageId="home",id="description_label"),
                     target=dict(kind="point",deviceId="0",id="2002"),relation="read")
        put(self.work/"task1.task.json",dict(id="task1",revision=prep["revision"],
            pointRelink={"1001":"2002"},checks=[check]))
        self.assertEqual(self.cli("plan")["checks"],1)
        self.assertEqual(self.cli("apply")["files"],2)
        self.assertIn(b'"2002"',self.lua.read_bytes())
        self.cli("undo")
        self.assertEqual(self.state(),self.old)

    def test_stale_dependency_prevents_publication(self):
        self.prepare(("a",))
        self.fragment("a",0,"first")
        self.lua.write_bytes(self.lua.read_bytes()+b" ")
        before = self.state()
        self.assertEqual(self.cli("apply",ok=False)["code"],"stale_workspace")
        self.assertEqual(self.state(),before)

    def test_readback_disagreement_rolls_back_before_receipt(self):
        self.prepare(("a",))
        self.fragment("a",0,"first")
        evaluate = flow.workflow_checks.evaluate
        def mismatch(snapshot,tasks,staged=None):
            results = evaluate(snapshot,tasks,staged)
            if staged is None:
                self.assertNotEqual(self.ui.read_bytes(),self.old[self.ui])
                results[0]["passed"] = False
            return results
        with patch.object(flow.workflow_checks,"evaluate",side_effect=mismatch) as hook:
            self.assertEqual(flow.run(self.args("apply"))["code"],"commit_rolled_back")
            self.assertEqual(hook.call_count,2)
        self.assertEqual(self.state(),self.old)
        self.assertFalse(self.receipt.exists())
        self.assertTrue(self.cli("apply")["readback"])

    def test_real_interruption_before_and_after_receipt(self):
        self.prepare(("a",))
        self.fragment("a",0,"first")
        child = """
from pathlib import Path
import sys,os
sys.path.insert(0,sys.argv[1])
import hmi_tasks as io
import hmi
entry,folder,phase = sys.argv[2:]
publish = io.write_new
def stop(path,data):
    if path == Path(folder)/'workflow.receipt.json':
        if phase=='published':
            publish(path,data)
        os._exit(71)
    publish(path,data)
io.write_new = stop
sys.argv = ['hmi.py','workflow',entry,'apply','--work-dir',folder]
hmi.main()
"""
        for mark,state,repair in (("pending","pendingRollback","rolledBack"),("published","committed","finalized")):
            proc = subprocess.run([sys.executable,"-B","-I","-c",child,SCRIPTS,self.entry,self.work,mark],
                                  cwd=self.temp,capture_output=True,timeout=30)
            self.assertEqual(proc.returncode,71,proc.stderr[:250])
            self.assertNotEqual(self.ui.read_bytes(),self.old[self.ui])
            self.assertEqual(self.cli("apply",ok=False)["code"],"project_busy")
            self.assertEqual(self.cli("recover")["state"],state)
            self.assertEqual(self.cli("recover","--repair")["state"],repair)
            if mark=="pending":
                self.assertEqual(self.state(),self.old)
            else:
                self.assertFalse(self.cli("apply")["written"])
                self.cli("undo")
                self.assertEqual(self.state(),self.old)

    def test_new_structure_and_lua_from_one_worker(self):
        self.prepare(("a",))
        from test_widget_round import create_pair
        controls,script = create_pair()
        files = [dict(path=name,expectedSha256=io.sha((self.site/name).read_bytes()),changes=changes)
                 for name,changes in (("pages/home.tui",controls),("pages/home.lua",script))]
        checks = [dict(kind="json",path="pages/home.tui",pathComponents=["widgets",2,"props","text"],equals="确认"),
                  dict(kind="lua",path="pages/home.lua",contains="已确认")]
        put(self.work/"a.task.json",dict(id="a",revision=self.revision,files=files,checks=checks))
        self.assertEqual(self.cli("plan")["checks"],2)
        self.assertEqual(self.cli("apply")["files"],2)
        added = io.read_json(self.ui)["widgets"][2:]
        self.assertTrue(all(w["widgetId"].encode() in self.lua.read_bytes() for w in added))
        self.assertNotIn(b"{{cid:",self.lua.read_bytes())
        self.cli("undo")
        self.assertEqual(self.state(),self.old)

    def test_pending_resolution_and_wrong_worker_revision(self):
        work = self.cli("prepare","--request","create new widget f83b42")
        self.revision = work["revision"]
        self.fragment("task1",0,"changed")
        self.assertEqual(self.cli("plan",ok=False)["unresolved"],["task1"])
        path = self.work/"task1.task.json"
        item = io.read_json(path)
        put(path,dict(item,resolved=True,revision="old"))
        self.assertEqual(self.cli("apply",ok=False)["code"],"invalid_fragment")
        self.assertEqual(self.state(),self.old)
        put(path,dict(item,resolved=True))
        self.assertEqual(self.cli("plan")["state"],"planned")

    def test_worker_changes_during_publish(self):
        self.prepare(("a",))
        self.fragment("a",0,"first")
        replace = io._replace_checked
        fragment = self.work/"a.task.json"
        def race(*args):
            replace(*args)
            fragment.write_bytes(fragment.read_bytes()+b" ")
        with patch.object(io,"_replace_checked",side_effect=race):
            self.assertEqual(flow.run(self.args("apply"))["code"],"commit_rolled_back")
        self.assertEqual(self.state(),self.old)
        self.assertFalse(self.receipt.exists())


if __name__=="__main__":
    unittest.main()
