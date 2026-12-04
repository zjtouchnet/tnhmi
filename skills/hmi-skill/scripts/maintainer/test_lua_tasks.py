"""File-helper unit checks with the real static Lua host. No HMI app/model/case run."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace

SKILL = Path(__file__).resolve().parents[2]
TOOL = SKILL / "scripts/hmi_tasks.py"
sys.path.insert(0,str(SKILL / "scripts"))
import hmi_tasks

def digest(raw): return hashlib.sha256(raw).hexdigest()
def save(path, value): path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

class LuaTaskTests(unittest.TestCase):
    def setUp(self):
        self.host = Path(os.environ["TN_HMI_LUA_PATH"])
        self.root = Path(tempfile.mkdtemp(prefix="hmi-lua-file-unit-"))
        self.project = self.root / "project"; self.project.mkdir()
        (self.project / "pages").mkdir(); (self.project / "device").mkdir()
        save(self.project / "project.tnp", dict(projectId="file-fixture",homePageId="home",paths=dict(pages="pages",devices="device"),credential="DO_NOT_SUMMARIZE"))
        self.page = self.project / "pages/home.tui"
        save(self.page, dict(ui_code="home",pageWidth=800,pageHeight=480,widgets=[
            dict(widgetId="edit",widgetType="edit",props=dict(value="INPUT_SECRET")),
            dict(widgetId="tab",widgetType="tab",props=dict(value=[dict(id="child")])),
            dict(widgetId="title",widgetType="label",props=dict(text="旧文字",unknown=[None,True,18446744073709551615]))],
            unknown=dict(keep=True,empty=[])))
        save(self.project / "pages/child.tui",dict(ui_code="child",widgets=[]))
        self.lua = self.project / "pages/home.lua"
        self.lua.write_bytes(b"\xef\xbb\xbffunction existing()\r\n  return 1\r\nend\r\n")

    def tearDown(self):
        # Only the freshly-created owned unit directory, never a project passed to the helper.
        target = self.root.resolve()
        self.assertTrue(target.is_relative_to(Path(tempfile.gettempdir()).resolve()))
        self.assertFalse(self.root.is_symlink())
        for parent, dirs, files in os.walk(target, topdown=False):
            for name in files:
                file=Path(parent)/name; self.assertFalse(file.is_symlink()); file.unlink()
            for name in dirs:
                directory=Path(parent)/name; self.assertFalse(directory.is_symlink()); directory.rmdir()
        target.rmdir()

    def cli(self, command, *args, code=0):
        p=subprocess.run([sys.executable,str(TOOL),"--lua",str(self.host),command,*map(str,args)],capture_output=True,timeout=15)
        self.assertEqual(p.returncode,code,p.stderr.decode("utf-8","replace")+p.stdout.decode("utf-8","replace"))
        return json.loads(p.stdout.decode("utf-8"))

    def spec(self):
        return dict(files=[
            dict(path="pages/home.tui",expectedSha256=digest(self.page.read_bytes()),changes=[
                dict(path=["widgets",2,"props","text"],expected="旧文字",value="新文字")]),
            dict(path="pages/home.lua",expectedSha256=digest(self.lua.read_bytes()),replacements=[dict(old="return 1",new="return 2")])])

    def plan(self, spec=None, code=0):
        path=self.root/"spec.json"; save(path,spec or self.spec())
        return self.cli("plan","--project",self.project,"--spec",path,"--output",self.root/"plan.json",code=code)

    def apply(self, receipt, code=0):
        return self.cli("apply","--project",self.project,"--plan",receipt["path"],"--plan-sha256",receipt["sha256"],"--receipt",self.root/"commit.json",code=code)

    def test_summary_keeps_scope_parent_hosts_and_redacts_input_values(self):
        r=self.cli("summary","--project",self.project,"--pages","home","child","--limit-controls","1")
        self.assertEqual(r["luaVersion"],"Lua 5.1")
        self.assertNotIn("INPUT_SECRET",json.dumps(r)); self.assertNotIn("DO_NOT_SUMMARIZE",json.dumps(r))
        self.assertTrue(r["pages"][0]["controlsTruncated"])
        self.assertEqual(r["pages"][1]["parentHosts"],[dict(pageId="home",widgetId="tab")])
        self.assertEqual(r["pages"][0]["callbackCandidates"],["existing"])

    def test_real_lua_templates_compile_without_executing_native_apis(self):
        definition=self.cli("template","--name","navigate-page")
        self.assertIn("buttonId",definition["definition"]["required"])
        common=dict(deviceId="0",segment="LW",address="10",dataType="UINT16")
        params={"write-number":dict(common,buttonId="apply",inputId="edit",feedbackId="status",integer=True,min=0,max=100,language="zh-CN"),
                "navigate-page":dict(buttonId="next",targetPageId="child",feedbackId="status",language="en-US"),
                "refresh-number":dict(common,functionName="refresh",labelId="status",unit="%",precision=2)}
        for name,p in params.items():
            f=self.root/"params.json";save(f,p)
            r=self.cli("template","--name",name,"--params",f)
            self.assertTrue(r["ok"]);self.assertIn("function ",r["lua"])
            self.assertIn("not executed",r["validation"])
            if name=="navigate-page": self.assertIn("Navigation not accepted",r["lua"])
        self.assertIn(' .. " %"',r["lua"])

    def test_two_file_commit_preserves_unknown_types_big_integer_bom_and_line_endings(self):
        before=json.loads(self.page.read_text(encoding="utf-8")); receipt=self.plan(); self.apply(receipt)
        after=json.loads(self.page.read_text(encoding="utf-8")); self.assertEqual(after["widgets"][2]["props"]["text"],"新文字")
        self.assertEqual(after["unknown"],before["unknown"])
        self.assertEqual(after["widgets"][2]["props"]["unknown"],[None,True,18446744073709551615])
        self.assertEqual(list(after),list(before))
        self.assertEqual(self.lua.read_bytes(),b"\xef\xbb\xbffunction existing()\r\n  return 2\r\nend\r\n")
        self.assertFalse((self.project/".hmi-task.lock").exists())

    def test_picture_state_template_validates_real_state_ids_without_native_execution(self):
        params=dict(buttonId="cycle",pictureId="pump",feedbackId="status",values=["10","20","fault"],language="zh-CN")
        p=self.root/"picture-params.json";save(p,params)
        result=self.cli("template","--name","cycle-picture-state","--params",p)
        self.assertTrue(result["ok"]);self.assertEqual(result["entryFunction"],"onClickcycle")
        self.assertIn("Source syntax only",result["validation"])
        # These are public input-contract failures, not a simulated HMI operation.
        for values in (["0"],["0","0"],["0","pump.svg"],list(map(str,range(33)))):
            save(p,dict(params,values=values))
            result=self.cli("template","--name","cycle-picture-state","--params",p,code=2)
            self.assertEqual(result["error"]["code"],"invalid_parameter")

    def test_stale_later_file_prevents_every_write(self):
        receipt=self.plan(); before=self.page.read_bytes(); self.lua.write_bytes(self.lua.read_bytes()+b"-- external edit\r\n")
        r=self.apply(receipt,code=2);self.assertEqual(r["error"]["code"],"stale_source");self.assertEqual(self.page.read_bytes(),before)

    def test_identity_type_and_outside_paths_rejected_without_output(self):
        for path,old,new,code in [(["widgets",2,"widgetId"],"title","changed","identity_protected"),
                                 (["unknown","keep"],True,1,"type_change_blocked")]:
            spec=self.spec();spec["files"][0]["changes"]=[dict(path=path,expected=old,value=new)]
            r=self.plan(spec,code=2);self.assertEqual(r["error"]["code"],code)
            self.assertFalse((self.root/"plan.json").exists())
        spec=self.spec();spec["files"][0]["path"]="../else.json"
        r=self.plan(spec,code=2);self.assertEqual(r["error"]["code"],"invalid_target")

    def test_guarded_append_retains_existing_handler_and_refuses_duplicate(self):
        spec=dict(files=[dict(path="pages/home.lua",expectedSha256=digest(self.lua.read_bytes()),
                  append="function onClickapply() return true end\n",functionsAbsent=["onClickapply"])])
        receipt=self.plan(spec);self.apply(receipt)
        self.assertIn(b"function existing()",self.lua.read_bytes())
        (self.root/"plan.json").unlink();spec["files"][0]["expectedSha256"]=digest(self.lua.read_bytes())
        r=self.plan(spec,code=2);self.assertEqual(r["error"]["code"],"callback_exists")

    def test_modified_plan_cannot_bypass_lua_semantics_by_rehashing(self):
        receipt=self.plan();path=Path(receipt["path"]);plan=json.loads(path.read_text(encoding="utf-8"))
        plan["files"][0]["content"]='{"ui_code":"changed","widgets":[]}'
        plan["files"][0]["newSha256"]=digest(plan["files"][0]["content"].encode("utf-8"))
        save(path,plan);receipt["sha256"]=digest(path.read_bytes());before=self.page.read_bytes()
        r=self.apply(receipt,code=2);self.assertEqual(r["error"]["code"],"plan_changed");self.assertEqual(self.page.read_bytes(),before)

    def test_interrupted_commit_restores_prior_file_without_partial_bytes(self):
        receipt=self.plan(); before=self.page.read_bytes(); lua_before=self.lua.read_bytes()
        args=SimpleNamespace(project=self.project,plan=receipt["path"],plan_sha256=receipt["sha256"],receipt=self.root/"commit.json",lua=str(self.host))
        replace=os.replace; calls=0
        def interrupt(source,target):
            nonlocal calls
            calls+=1
            if calls==2: raise OSError("injected second-file write failure")
            return replace(source,target)
        with mock.patch.object(hmi_tasks.os,"replace",side_effect=interrupt):
            with self.assertRaises(hmi_tasks.TaskError) as error: hmi_tasks.apply_plan(args)
        self.assertEqual(error.exception.code,"commit_rolled_back")
        self.assertEqual(self.page.read_bytes(),before);self.assertEqual(self.lua.read_bytes(),lua_before)
        self.assertFalse((self.project/".hmi-task.lock").exists())
        self.assertEqual(list(self.project.rglob(".hmi-stage-*")),[])
        self.assertEqual(list(self.project.rglob(".hmi-restore-*")),[])

    def test_interrupted_commit_retains_concurrent_edit_and_recovery_original(self):
        receipt=self.plan(); before=self.page.read_bytes()
        args=SimpleNamespace(project=self.project,plan=receipt["path"],plan_sha256=receipt["sha256"],receipt=self.root/"commit.json",lua=str(self.host))
        replace=os.replace;calls=0;external=b'{"externalChange":true}\n'
        def interrupt(source,target):
            nonlocal calls
            calls+=1
            if calls==2:
                self.page.write_bytes(external)
                raise OSError("injected external edit and second-file failure")
            return replace(source,target)
        with mock.patch.object(hmi_tasks.os,"replace",side_effect=interrupt):
            with self.assertRaises(hmi_tasks.TaskError) as error: hmi_tasks.apply_plan(args)
        self.assertEqual(error.exception.code,"partial_commit");self.assertEqual(self.page.read_bytes(),external)
        recovery=json.loads((self.root/"commit.json").read_text(encoding="utf-8"))
        self.assertFalse(recovery["automaticReplay"])
        self.assertEqual(recovery["originals"][0]["utf8"],before.decode("utf-8"))
        summary=self.cli("recovery","--receipt",self.root/"commit.json")
        self.assertIn(str(self.page),summary["fileRecovery"]["retained"])
        self.assertNotIn("originals",summary["fileRecovery"])
        self.assertFalse((self.project/".hmi-task.lock").exists())

    def test_output_cannot_pollute_native_page_directory(self):
        spec=self.root/"spec.json";save(spec,self.spec())
        r=self.cli("plan","--project",self.project,"--spec",spec,"--output",self.project/"pages/proposal.json",code=2)
        self.assertEqual(r["error"]["code"],"invalid_output")
        self.assertFalse((self.project/"pages/proposal.json").exists())

    def test_invalid_plan_and_missing_receipt_parent_are_structured_and_do_not_write(self):
        bad=self.root/"bad.json";save(bad,[])
        r=self.cli("apply","--project",self.project,"--plan",bad,"--plan-sha256",digest(bad.read_bytes()),"--receipt",self.root/"receipt.json",code=2)
        self.assertEqual(r["error"]["code"],"invalid_plan")
        before=self.page.read_bytes();receipt=self.plan()
        r=self.cli("apply","--project",self.project,"--plan",receipt["path"],"--plan-sha256",receipt["sha256"],"--receipt",self.root/"missing/receipt.json",code=2)
        self.assertEqual(r["error"]["code"],"invalid_output");self.assertEqual(self.page.read_bytes(),before)

    def test_recovery_never_replays_delivered_or_uncertain_steps(self):
        f=self.root/"receipt.json";save(f,dict(verification=dict(steps=[
            dict(outcome="passed",widgetId="a"),dict(outcome="failed",commandId="delivered",widgetId="b"),
            dict(outcome="incomplete",code="masked_text_expectation",widgetId="c"),dict(outcome="incomplete",code="unknown",widgetId="d")])))
        r=self.cli("recovery","--receipt",f);self.assertFalse(r["automaticReplay"])
        self.assertEqual([s["status"] for s in r["steps"]],["observed_passed","delivered_do_not_replay","rejected_before_dispatch","uncertain_read_status_first"])

if __name__=="__main__": unittest.main()
