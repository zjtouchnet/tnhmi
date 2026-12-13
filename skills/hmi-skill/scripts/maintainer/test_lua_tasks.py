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
import file_recovery

def digest(raw): return hashlib.sha256(raw).hexdigest()
def save(path, value): path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

class LuaTaskTests(unittest.TestCase):
    def setUp(self):
        self.host = Path(os.environ["TN_HMI_LUA_PATH"])
        self.root = Path(tempfile.mkdtemp(prefix="hmi-lua-file-unit-"))
        self.project = self.root / "project"; self.project.mkdir()
        (self.project / "pages").mkdir(); (self.project / "device").mkdir()
        save(self.project / "project.tnp", dict(schemaVersion=1,projectId="file-fixture",homePageId="home",paths=dict(pages="pages",devices="device"),credential="DO_NOT_SUMMARIZE"))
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

    def test_scalar_plan_and_apply_recompute_history_warning_without_exposing_settings(self):
        project = self.project / "project.tnp"
        manifest = json.loads(project.read_bytes())
        manifest["history"] = dict(groups=[dict(storage=dict(directory="data/private-store"),
                                               points=[dict(deviceId="0",pointId="1001")])])
        save(project,manifest)
        device = self.project / "device/local_hmi.json"
        save(device,dict(deviceId="0",points=[dict(pointId="1001",segment="LW",address="2")]))
        proposal = self.plan(dict(files=[dict(path="device/local_hmi.json",expectedSha256=digest(device.read_bytes()),
            changes=[dict(path=["points",0,"address"],expected="2",value="12")])]))
        self.assertIn("pointId='1001' LW/2 -> LW/12",proposal["warnings"][0])
        self.assertNotIn("private-store", json.dumps(proposal))
        self.assertNotIn("DO_NOT_SUMMARIZE", json.dumps(proposal))
        path = Path(proposal["path"])
        plan = json.loads(path.read_bytes())
        plan["warnings"] = ["forged"]
        save(path,plan)
        result = self.apply(dict(proposal,sha256=digest(path.read_bytes())))
        self.assertEqual(result["warnings"],proposal["warnings"])
        self.assertEqual(json.loads((self.root/"commit.json").read_bytes())["warnings"],result["warnings"])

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

    def test_command_feedback_uses_independent_source_and_does_not_retry(self):
        params = self.root/"feedback.json"
        inputs = dict(buttonId="dispatch",statusId="state",commandPointId="721",commandValue="9",
                      feedbackPointId="834",expectedValue="17",failureValue="99",timeoutMs=1250,language="zh-CN")
        save(params,inputs)
        result = self.cli("template","--name","command-feedback","--params",params)
        self.assertEqual(result["buttonCallback"],"onClickdispatch")
        self.assertEqual(result["lifecycleCalls"],{"userTimer":"pollFeedback_dispatch()"})
        script = self.root/"feedback.lua"
        script.write_text(result["lua"]+r"""
local now, sample, errorText, reject, calls, label = 0, "0", "", false, 0
ui, cutil = {}, {}
function cutil:getCurrentTimeMillis() return now end
function ui:readByID(id) assert(id == "834"); return sample end
function ui:writeByID(id,value)
  assert(id == "721" and value == "9")
  calls = calls + 1
  errorText = reject and "rejected" or ""
  return not reject
end
function ui:luaError() return errorText end
function ui:set(id,value) assert(id == "state"); label = value end
local function tick(ms, value, expected, attempts)
  now, sample = ms, value
  pollFeedback_dispatch()
  assert(label == expected and calls == attempts, label)
end
sample=""; onClickdispatch(); assert(label=="反馈不可用，未下发" and calls==0)
sample="17"; onClickdispatch(); assert(label=="反馈已是目标值，未下发" and calls==0)
sample="0"; reject=true; onClickdispatch(); assert(label=="命令写入未确认" and calls==1)
tick(10,"17","命令写入未确认",1)
sample="0"; reject=false; errorText=""; onClickdispatch(); onClickdispatch()
tick(110,"9","命令已提交，等待反馈",2)
errorText="bad sample"; tick(200,"17","反馈读取失败，继续等待",2)
errorText=""; tick(400,"17","已收到目标反馈",2)
sample="0"; onClickdispatch()
tick(600,"99","收到失败反馈",3)
sample="0"; onClickdispatch()
tick(1849,"","反馈读取失败，继续等待",4)
tick(1850,"0","反馈超时，需复核",4)
onClickdispatch(); tick(2000,"17","超时后收到目标反馈",4)
sample="0"; onClickdispatch(); tick(1900,"17","计时异常，需复核",5)
""",encoding="utf-8")
        run = subprocess.run([str(self.host),str(script)],capture_output=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stderr.decode("utf-8","replace"))
        for changes in [dict(timeoutMs=None),dict(timeoutMs=0),dict(timeoutMs=1.5),
                        dict(feedbackPointId="721"),dict(failureValue="17"),dict(expectedValue=" ")]:
            save(params,dict(inputs,**changes))
            self.assertFalse(self.cli("template","--name","command-feedback","--params",params,code=2)["ok"])

    def test_pump_sample_reports_command_readback_only(self):
        root = SKILL/"assets/examples/pump-station-business/pages"
        page = json.loads((root/"home.tui").read_bytes())
        status = next(w for w in page["widgets"] if w["widgetId"]=="run_state_label")
        self.assertEqual(status["props"]["text"],"命令回读：待刷新")
        script = self.root/"pump.lua"
        script.write_text(r"""
local command, label, handlers = "1", "", {}
ui={}
function ui:setClickEvent(id,fn) handlers[id]=fn end
function ui:set(id,value) label=value end
function ui:read(d,s,a,t,n) return a=="0" and "85" or command end
"""+(root/"home.lua").read_text(encoding="utf-8-sig")+r"""
_G[handlers.refresh_status](); assert(label=="命令回读：启动 · 压力 85")
command="0"; _G[handlers.pump_switch](); assert(label=="命令回读：停止 · 压力 85")
command="2"; _G[handlers.pump_switch](); assert(label=="命令回读：未知 · 压力 85")
""",encoding="utf-8")
        run = subprocess.run([str(self.host),str(script)],capture_output=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stderr.decode("utf-8","replace"))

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

    def test_picture_value_converts_zero_and_preserves_previous_value_on_bad_read(self):
        params=self.root/"single.json"
        save(params,dict(functionName="refresh_level",pictureId="tank",pointId="1002",
                         buttonId="refresh",factor=0.01,min=0,max=1))
        result=self.cli("template","--name","refresh-picture-value","--params",params)
        self.assertEqual(result["buttonCallback"],"onClickrefresh")
        test=self.root/"single.lua"
        test.write_text(result["lua"] + """
local sample, reason, shown = "25", "", nil
ui = {}
function ui:readByID(id) assert(id == "1002"); return sample end
function ui:luaError() return reason end
function ui:set(cid, value) assert(cid == "tank"); shown = tonumber(value); return true end
assert(onClickrefresh() and shown == 0.25)
sample = "0"
assert(onClickrefresh() and shown == 0)
sample, reason = "25", "offline"
assert(not onClickrefresh() and shown == 0)
sample, reason = "125", ""
assert(not onClickrefresh() and shown == 0)
""",encoding="utf-8")
        subprocess.run([str(self.host),str(test)],check=True,capture_output=True,timeout=10)

    def test_picture_table_keeps_series_distinct_and_sends_only_complete_batches(self):
        params=self.root/"table.json"
        values=dict(functionName="refresh_chart",pictureId="chart",
                    columns=["label","实测","设定"],
                    rows=[dict(label="初始",values=[2,4]),
                          dict(label="当前",pointIds=["1002","1003"])])
        save(params,values)
        result=self.cli("template","--name","refresh-picture-table","--params",params)
        self.assertIn("CUILuaUtil.setHelpValue",result["requiredNativeApis"])
        test=self.root/"table.lua"
        test.write_text(result["lua"] + """
local samples = {["1002"]="3", ["1003"]="5"}
local shown, calls = nil, 0
CSelectHelp = {}
function CSelectHelp:new_local()
  local data = {rows={}}
  function data:addFieldMult(columns) self.columns = columns end
  function data:addStringLine3(a,b,c) self.rows[#self.rows+1] = {a,b,c} end
  return data
end
ui = {}
function ui:readByID(id) return samples[id] end
function ui:luaError() return "" end
function ui:setHelpValue(cid, data)
  assert(cid == "chart")
  assert(data.columns == "label,实测,设定")
  calls = calls + 1
  shown = data.rows
  return true
end
assert(refresh_chart() and shown[1][2] == "2" and shown[1][3] == "4")
assert(shown[2][2] == "3" and shown[2][3] == "5")
samples["1002"] = "7"
assert(refresh_chart() and shown[2][2] == "7" and shown[2][3] == "5")
samples["1003"] = "8"
assert(refresh_chart() and shown[2][2] == "7" and shown[2][3] == "8")
samples["1002"] = ""
assert(not refresh_chart() and calls == 3 and shown[2][2] == "7")
""",encoding="utf-8")
        subprocess.run([str(self.host),str(test)],check=True,capture_output=True,timeout=10)
        save(params,dict(values,rows=[dict(label="当前",pointIds=["1002"])]))
        invalid=self.cli("template","--name","refresh-picture-table","--params",params,code=2)
        self.assertEqual(invalid["error"]["code"],"invalid_parameter")

    def test_query_grid_keeps_latest_successful_page_and_returns_stable_keys(self):
        params = self.root / "query-params.json"
        config = dict(functionName="recordsPage", gridId="records_grid", fetchFunction="fetchRecords",
                      keyFields=["record_key", "part"], pageSize=2, onStateFunction="queryState")
        save(params, config)
        result = self.cli("template", "--name", "query-grid", "--params", params)
        self.assertIn("CLuaGridUtil.FromSelectHelp", result["requiredNativeApis"])
        self.assertIn("CLuaGridUtil.deleteAllRow", result["requiredNativeApis"])
        script = self.root / "query-behavior.lua"
        script.write_text(result["lua"] + """
local jobs, status, details = {}, nil, nil
local shown, selected = {}, -1
local fills, cancelled = 0, 0
local grid = {
  deleteAllRow = function() shown, selected = {}, -1 end,
  FromSelectHelp = function(self, rows) shown, selected = rows.values, -1; fills = fills + 1; return true end,
  setWnd = function(self, page, id) assert(page == "home" and id == "records_grid") end,
  rowCount = function() return #shown end,
  getSelectedRow = function() return selected end,
  getValue = function(self, row, field) return shown[row + 1][field] end,
}
ui = {getDialogName = function() return "home" end}
function CLuaGridUtil() return grid end
function fetchRecords(request, done) jobs[#jobs + 1] = {request=request, done=done} end
function queryState(state, info)
  if state == "cancelled" then cancelled = cancelled + 1 end
  status, details = state, info
end
local function page(values, includeKey)
  return {values=values, size=function(self) return #self.values end,
    includeKey=includeKey,
    getIndexByName=function(self, field)
      if field == "part" then return 1 end
      return self.includeKey and 0 or -1
    end}
end
function CSelectHelp()
  local rows = page({}, false)
  function rows:copy(source) self.values, self.includeKey = source.values, source.includeKey end
  return rows
end
local pair = page({{record_key="001",part="0"},{record_key="002",part="5"}}, true)
local last = page({{record_key="9007199254740993",part="2"}}, true)
assert(recordsPage("search", {tag="old"}))
assert(status == "loading" and not recordsPage("next"))
assert(recordsPage("search", {tag="fresh"}))
jobs[1].done(pair, true)
assert(fills == 0)
jobs[2].done(pair, true)
jobs[2].done(last, false)
assert(status == "ready" and details.start == 0 and details.count == 2 and fills == 1)
assert(not recordsPage("selectedKey"))
selected = 0
local key = recordsPage("selectedKey")
assert(key.record_key == "001" and key.part == "0")
assert(recordsPage("next") and jobs[3].request.start == 2 and jobs[3].request.filters.tag == "fresh")
jobs[3].done(last, false)
assert(details.hasPrevious and not details.hasMore and not recordsPage("next"))
selected = 0
assert(recordsPage("selectedKey").record_key == "9007199254740993")
assert(recordsPage("search", {tag="error"}))
jobs[4].done(nil, nil, "timeout")
assert(status == "error" and details.reason == "timeout" and #shown == 1 and fills == 2)
assert(recordsPage("previous") and jobs[5].request.start == 0 and jobs[5].request.filters.tag == "fresh")
jobs[5].done(page({}, false), false)
assert(details.reason == "query_key_field_missing" and fills == 2)
assert(recordsPage("refresh") and jobs[6].request.start == 2)
assert(recordsPage("cancel") and status == "cancelled")
assert(details.start == 2 and details.count == 1 and details.hasPrevious and not details.hasMore)
assert(recordsPage("cancel") and cancelled == 1)
jobs[6].done(pair, true)
assert(fills == 2 and recordsPage("selectedKey").part == "2")
assert(recordsPage("refresh"))
jobs[4].done(nil, nil, "permission_denied")
assert(status == "loading" and #shown == 1)
jobs[7].done(nil, nil, "permission_denied")
assert(status == "error" and details.reason == "permission_denied" and details.gridCleared)
assert(#shown == 0 and not recordsPage("selectedKey") and not recordsPage("refresh"))
assert(recordsPage("search", {}))
jobs[8].done(page({}, true), false)
assert(status == "empty" and details.count == 0 and fills == 3 and not recordsPage("selectedKey"))
assert(recordsPage("search", {}))
jobs[9].done(pair, true)
assert(recordsPage("next") and recordsPage("reset"))
jobs[10].done(last, false)
assert(status == "idle" and #shown == 0 and not recordsPage("next"))
assert(recordsPage("search", {}))
jobs[11].done(pair, true)
selected = 0
grid.deleteAllRow = function() error("unavailable") end
assert(recordsPage("refresh"))
jobs[12].done(nil, nil, "permission_denied")
assert(details.reason == "permission_denied" and details.gridCleared == false)
local ok, reason = recordsPage("selectedKey")
assert(not ok and reason == "query_not_loaded" and not recordsPage("refresh"))
ok, reason = recordsPage("reset")
assert(not ok and reason == "query_grid_clear_failed" and status == "error")
""", encoding="utf-8")
        subprocess.run([str(self.host), str(script)], check=True, capture_output=True, timeout=10)
        save(params, dict(config, keyFields=["id", "ID"]))
        invalid = self.cli("template", "--name", "query-grid", "--params", params, code=2)
        self.assertEqual(invalid["error"]["code"], "invalid_parameter")

    def test_stale_later_file_prevents_every_write(self):
        receipt=self.plan(); before=self.page.read_bytes(); self.lua.write_bytes(self.lua.read_bytes()+b"-- external edit\r\n")
        r=self.apply(receipt,code=2);self.assertEqual(r["error"]["code"],"stale_source");self.assertEqual(self.page.read_bytes(),before)

    def test_batch_plan_is_bound_to_one_manifest_and_its_revision(self):
        receipt = self.plan()
        path = Path(receipt["path"])
        plan = json.loads(path.read_bytes())
        entry = self.project / "project.tnp"
        other = self.project / "peer.TNP"
        original = entry.read_bytes()
        other.write_bytes(original)
        self.assertEqual(plan["projectKey"], hmi_tasks.project_key(entry))
        self.assertEqual(plan["manifestSha256"], digest(original))
        self.assertEqual(plan["projectId"], "file-fixture")
        before = self.page.read_bytes(), self.lua.read_bytes()
        commit = self.root / "commit.json"
        def reject(target, code):
            result = self.cli("apply", "--project", target, "--plan", path,
                              "--plan-sha256", digest(path.read_bytes()), "--receipt", commit, code=2)
            self.assertEqual(result["error"]["code"], code)
            self.assertEqual((self.page.read_bytes(), self.lua.read_bytes()), before)
            self.assertFalse(commit.exists())
        reject(self.project, "ambiguous_manifest")
        reject(other, "wrong_project")
        save(entry, dict(json.loads(original), projectId="replacement"))
        reject(entry, "wrong_project")
        save(entry, dict(json.loads(original), schemaVersion=42))
        reject(entry, "invalid_manifest")
        save(entry, dict(json.loads(original), displayName="Manual change"))
        reject(entry, "stale_project")
        entry.write_bytes(original)
        save(path, {k:v for k,v in plan.items() if k not in ("projectId","projectKey","manifestSha256")})
        reject(entry, "invalid_plan")
        save(path, plan)
        self.cli("apply", "--project", entry, "--plan", path, "--plan-sha256", digest(path.read_bytes()),
                 "--receipt", commit)
        self.assertEqual(json.loads(self.page.read_bytes())["widgets"][2]["props"]["text"], "新文字")
        self.assertIn(b"return 2", self.lua.read_bytes())

    def test_manifest_changed_after_staging_prevents_the_first_write(self):
        receipt = self.plan()
        args = SimpleNamespace(project=self.project, plan=receipt["path"], plan_sha256=receipt["sha256"],
                               receipt=self.root/"commit.json", lua=str(self.host))
        entry = self.project/"project.tnp"
        changed = entry.read_bytes() + b"\n"
        before = self.page.read_bytes(), self.lua.read_bytes()
        seal = file_recovery.Guard.seal
        def edit_during_staging(guard, *values):
            seal(guard, *values)
            entry.write_bytes(changed)
        with mock.patch.object(file_recovery.Guard, "seal", edit_during_staging):
            with self.assertRaises(hmi_tasks.TaskError) as failure:
                hmi_tasks.apply_plan(args)
        self.assertEqual(failure.exception.code, "stale_project")
        self.assertEqual(entry.read_bytes(), changed)
        self.assertEqual((self.page.read_bytes(), self.lua.read_bytes()), before)
        self.assertFalse(args.receipt.exists())
        self.assertFalse((self.project/".hmi-task.lock").exists())
        self.assertEqual(list(self.project.rglob(".hmi-stage-*")), [])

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
