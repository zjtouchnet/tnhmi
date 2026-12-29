"""Portable, isolated regression for the new-project path."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_builder as pb
import project_objects
import draft_parts
import file_round
import hmi_tasks as io
import shared_lua_plan


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name).resolve() / "new"
        self.spec = dict(name="Line", displayName="Line", size=[1280, 800],
                         points=[[1001, "T", "INT16", 0], [2001, "C", "UINT32", 1, 2],
                                 [3001, "State", "BOOL", 0]],
                         pages=[dict(page=dict(ui_code=k, displayName=k),
                                     design=dict(metrics=[["t", "Temperature", ["0", "1001"]]]))
                                for k in ("home", "detail")])

    def reject(self, message):
        with self.assertRaisesRegex(ValueError, message):
            pb.create(self.spec, self.dest)
        self.assertEqual(list(self.dest.parent.iterdir()), [])

    def test_single_scan_signed_mapping_and_native_navigation(self):
        with patch.object(project_objects, "Snapshot", wraps=project_objects.Snapshot) as snapshot:
            report = pb.create(self.spec, self.dest)
            self.assertEqual(snapshot.call_count, 1)
        self.assertTrue(report["success"])
        self.assertFalse(report["businessVerified"])
        self.assertEqual(report["points"], 4)
        self.assertEqual(pb.read(self.dest/"project.tnp")["homePageId"], "home")
        points = pb.read(self.dest/"device/local_hmi.json")["points"]
        self.assertEqual([(p["segment"], p["address"]) for p in points],
                         [("LW", "0"), ("LW", "1"), ("LW", "3"), ("LB", "0")])
        for code, other in (("home", "detail"), ("detail", "home")):
            page = pb.read(self.dest/"pages"/(code+".tui"))
            self.assertEqual(page["pageHeight"], 800)
            widgets = {w["widgetId"]:w for w in page["widgets"]}
            self.assertEqual(widgets["t"]["props"]["readDevice"]["type"], "INT16")
            self.assertEqual(widgets["nav_"+other]["props"]["target.ref"], other)
            self.assertEqual(widgets["nav_"+code]["widgetType"], "label")

    def test_native_explicit_and_compact_pages_share_lua(self):
        self.spec.update(navigation=False, sharedLua="local n = 1")
        self.spec["pages"][0].update(lua="function onClickgo() n=n+1 end",
                                     lifecycleScripts={"init":"n=2"})
        self.spec["pages"][0]["design"]["actions"] = [["go", "Run"]]
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="Details"),
                                     widgets=[dict(type="label", id="readout", props=dict(text="A"))])
        report = pb.create(self.spec, self.dest)
        self.assertIn(report["luaSyntax"], ["unavailable", "passed"])
        self.assertEqual((self.dest/"pages/detail.lua").read_text("utf8"), "local n = 1\n")
        page = pb.read(self.dest/"pages/home.tui")
        self.assertIn(b"n=2", base64.b64decode(page["lifecycle"]["initScriptBase64"]))
        self.assertTrue(page["lifecycle"]["enable_init_script"])
        self.assertFalse(any(w["widgetId"].startswith("nav_") for w in page["widgets"]))

    def cycle_fixture(self):
        self.spec["points"] = self.spec["points"][:3] + [[3002, "Running", "BOOL", 1]]
        self.spec["pages"][0]["design"]["actions"] = [["go", "Go"], ["halt", "Halt"]]
        self.spec["cycle"] = dict(clock=2001, ready=3001, fields=dict(v=1001, run=3002, n=2002),
                                  actions=dict(go="guarded", halt=dict(run=False)))
        self.spec["sharedLua"] = """function advance(s,dt)
  if s.run then s.v=s.v+dt; s.n=s.n+dt end
end
function cmd_go(s) s.run=true end
"""

    def test_check_local_literal_fields_including_stale_initializers(self):
        self.spec.update(cycle=dict(localPoints=[["level","Level","INT16"]]),
                         sharedLua="function advance(s,dt) s.level=s.level+dt end\n")
        self.spec.pop("points")
        for item in self.spec["pages"]:
            item["design"]["metrics"][0][2] = "level"
        valid = self.spec["sharedLua"] + '-- s.obsolete\nlocal desc="s.old"\n--[[ s.gone ]]\n'
        self.spec["sharedLua"] = valid + 'function initialize(s) s.dropped=false s["typo"]=0 end'
        with self.assertRaisesRegex(ValueError, "s.dropped at line 5.*s.typo at line 5"):
            pb.create(self.spec, self.dest, check_local=True)
        self.assertFalse(self.dest.exists())
        self.spec["sharedLua"] = valid + 'function initialize(s) s["level"]=0 end'
        self.assertTrue(pb.create(self.spec, self.dest, check_local=True)["success"])

    def test_check_local_is_explicit(self):
        self.cycle_fixture()
        with self.assertRaisesRegex(ValueError, "localPoints"):
            pb.create(self.spec, self.dest, check_local=True)
        self.spec["sharedLua"] += "local s={extra=true}; local flag=s.extra"
        self.assertTrue(pb.create(self.spec, self.dest)["success"])

    def test_cycle_pages_and_fault_handling(self):
        self.cycle_fixture()
        report = pb.create(self.spec, self.dest, required_independent=["halt"], required_actions=["go"])
        self.assertFalse(report["businessVerified"])
        self.assertEqual(report["actionPages"], {"go": "home", "halt": "home"})
        source = (self.dest/"pages/home.lua").read_text("utf8")
        self.assertTrue(source.startswith(self.spec["sharedLua"]))
        self.assertEqual(source, (self.dest/"pages/detail.lua").read_text("utf8"))
        for name in ("home", "detail"):
            hooks = pb.read(self.dest/"pages"/(name+".tui"))["lifecycle"]
            self.assertTrue(hooks["enable_init_script"] and hooks["enable_user_timer"])
            self.assertIn(b"hmiCycleTick()", base64.b64decode(hooks["userTimerScriptBase64"]))
        if not pb.lua_executable(None):
            self.skipTest("Lua interpreter not available")
        # This fixture uses only a local dictionary and a controlled clock.
        harness = """
local t,bad,reject = 1,nil,nil
local regs = {LW0="0",LW1="0",LW3="0",LB0="0",LB1="0"}
local os = {time=function() return t end}
local ui = {}
function ui:read(dev,seg,addr)
  assert(dev=="0")
  if bad==seg..addr then return "" end
  return regs[seg..addr]
end
function ui:write(dev,seg,addr,value)
  assert(dev=="0")
  if reject==seg..addr then return false end
  regs[seg..addr]=value;return true
end
""" + source + """
hmiCycleTick(); assert(regs.LB0=="1")
onClickgo();t=5;hmiCycleTick();hmiCycleTick()
assert(regs.LW0=="4" and regs.LW3=="4")
bad="LB0";t=9;onClickhalt();onClickgo()
assert(regs.LB1=="0" and regs.LW0=="4")
bad=nil;onClickgo();t=10;hmiCycleTick()
assert(regs.LW0=="5" and regs.LW3=="5")
reject="LW3";t=11;assert(not pcall(hmiCycleTick))
assert(regs.LW0=="5" and regs.LW3=="5")
reject=nil;regs.LW0="32767";t=12;assert(not pcall(onClickhalt))
assert(regs.LW0=="32767" and regs.LB1=="0")
for room=0,17 do
  for a=0,7 do
    for b=0,7 do
      local state={x=3,y=4,z=7,total=14}
      local full=cycleAccumulate(state,"total",{"x","y","z"},{a,b,2},14+room)
      assert(full==(a+b+2>=room) and state.total==14+math.min(room,a+b+2))
      assert(state.total==state.x+state.y+state.z)
      assert(state.x>=3 and state.x<=3+a and state.y>=4 and state.y<=4+b and state.z>=7 and state.z<=9)
      assert(state.x%1==0 and state.y%1==0 and state.z%1==0)
    end
  end
end
local state={x=4294967294,y=0,total=4294967294}
assert(cycleAccumulate(state,"total",{"x","y"},{6,4},4294967295))
assert(state.x+state.y==4294967295)
assert(not pcall(cycleAccumulate,state,"total",{"x","x"},{0,1},4294967295))
assert(not pcall(cycleAccumulate,state,"total",{"x","y"},{1.1,0},4294967295))
"""
        result = subprocess.run([pb.lua_executable(None), "-"], input=harness.encode(), timeout=10,
                                capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def timeline_fixture(self):
        self.cycle_fixture()
        self.spec["points"].append([3003,"Dry","BOOL",2])
        self.spec["cycle"].update(seconds=[7,13])
        self.spec["cycle"]["fields"]["dry"] = 3003
        self.spec["sharedLua"] = """function advance(s,dt)
  local p,n,i=cycleStep(s.v,dt)
  s.v=p
  s.run=i==1
  s.dry=i==2
end
function cmd_go(s) s.run=true end
"""
        panel = self.spec["pages"][1]["design"]
        panel["timeline"] = ["t","first","second"]
        panel["metrics"] = [["t","Time / s",["0","1001"]],["first","Heat",["0","3002"]],
                            ["second","Dry",["0","3003"]],["total","Done",["0","2002"]]]
        return panel

    def test_timeline_uses_same_durations_as_controller(self):
        self.timeline_fixture()
        for w,h in ((800,480),(1280,1024),(1920,1080)):
            self.spec["size"] = [w,h]
            out = self.dest.with_name("timed"+str(w))
            pb.create(self.spec,out)
            widgets = {w["widgetId"]:w for w in pb.read(out/"pages/detail.tui")["widgets"]}
            bar = widgets["time_progress"]["props"]
            self.assertEqual(bar["maximum"],20)
            self.assertEqual(bar["readDevice"],widgets["t"]["props"]["readDevice"])
            self.assertEqual(widgets["second_span"]["props"]["text"],"7 – 20 s")
            self.assertEqual(widgets["second"]["props"]["readDevice"]["address"],"2")
        try:
            host = io.lua_executable(None)
        except io.TaskError:
            self.skipTest("Requires the packaged Lua host")
        source = (out/"pages/detail.lua").read_text("utf8")
        subprocess.run([host,"-"], input=(source+"""
local p,n,i=cycleStep(6,1)
assert(p==7 and n==0 and i==2)
p,n,i=cycleStep(18,85,3)
assert(p==0 and n==3 and i==0)
""").encode(),check=True,timeout=10)

    def test_timeline_requires_consistent_feedback(self):
        panel = self.timeline_fixture()
        self.spec["cycle"]["seconds"] = [5,0]
        self.reject("positive integer")
        self.spec["cycle"]["seconds"] = [2,3,4]
        self.reject("one BOOL")
        self.spec["cycle"]["seconds"] = [2,3]
        panel["metrics"][2][2] = ["0","3002"]
        self.reject("distinct BOOL")

    def test_all_bad_independent_actions_reported_together(self):
        self.cycle_fixture()
        self.spec["cycle"]["actions"] = {"go":{"3002":True},"halt":{"notDeclared":False}}
        self.spec["sharedLua"] = "function advance(s,dt) s.v=s.v+dt end"
        self.reject("BOOL assignments.*go, halt.*Declared BOOL fields: run")

    def test_consumption_matches_independent_second_by_second_oracle(self):
        if not pb.lua_executable(None):
            self.skipTest("Requires packaged Lua 5.1")
        library = Path(pb.__file__).parent / "lua/cycle_consume.lua"
        harness = """
local keys = {"a","b","c"}
local runs = 0
for reserve=0,3 do
 for margin=0,13 do
  for seconds=0,8 do
   for fast=0,3 do
    for slow=0,2 do
     for _,limit in ipairs({16,33}) do
      local rates = {fast,slow,1}
      local s = {stock=reserve+margin,a=2,b=1,c=3,total=6}
      local want = {stock=s.stock,a=2,b=1,c=3,total=6}
      for t=1,seconds do
        for i,k in ipairs(keys) do
          local n = math.min(want.stock-reserve,limit-want.total,rates[i])
          want[k],want.stock,want.total = want[k]+n,want.stock-n,want.total+n
        end
      end
      local empty,full = cycleConsume(s,"stock",reserve,"total",keys,rates,seconds,limit)
      assert(empty==(want.stock==reserve) and full==(want.total==limit))
      for k,v in pairs(want) do assert(s[k]==v,k) end
      runs = runs+1
     end
    end
   end
  end
 end
end
assert(runs==12096)
local s={stock=4294967295,a=0,b=0,c=0,total=0}
local function take(rates)
 return cycleConsume(s,"stock",0,"total",keys,rates,4294967295,4294967295)
end
assert(not take({0,0,0}) and s.total==0)
assert(not pcall(take,{1,-1,2}) and s.stock==4294967295 and s.a==0)
assert(not pcall(take,{1,1.1,2}) and s.stock==4294967295 and s.a==0)
assert(take({4294967294,4294967294,3}) and s.stock==0 and s.a==4294967294 and s.b==1 and s.c==0)
"""
        subprocess.run([pb.lua_executable(None), "-"], input=library.read_bytes()+harness.encode(),
                       capture_output=True, timeout=20, check=True)

    def test_consume_helper_is_opt_in_and_preserves_existing_functions(self):
        self.cycle_fixture()
        body = self.spec["sharedLua"]
        for index, (prefix, count) in enumerate((("-- cycleConsume(s)",0),
                                                ("function cycleConsume(s) return false end",0),
                                                ("local function debit(s) cycleConsume(s) end",1))):
            self.spec["sharedLua"] = prefix + "\n" + body
            dest = self.dest.with_name("draft"+str(index))
            pb.create(self.spec, dest)
            for path in (dest / "pages").glob("*.lua"):
                self.assertEqual(path.read_text("utf8").count("function cycleConsume(s,stock"),count)

    def test_cycle_helper_requires_configuration_but_allows_own_library(self):
        self.cycle_fixture()
        self.spec["sharedLua"] = "function advance(s,dt) cycleStep(s.v,dt) end\nfunction cmd_go(s) s.run=true end"
        self.reject(r"cycleStep requires cycle.seconds")
        self.spec["sharedLua"] = "local function cycleStep(v,dt) return v+dt end\n"+self.spec["sharedLua"]
        pb.create(self.spec,self.dest)

    def batch_fixture(self):
        self.timeline_fixture()
        self.spec["points"].extend([[3004,"Hold","BOOL",3],[3005,"Active","BOOL",4],
                                    [4001,"Plan","UINT16",5,2]])
        cycle = self.spec["cycle"]
        cycle.update(batch=9,fields=dict(active=3005,locked=3004,elapsed=1001,count=2002,
                                        remaining=4002,target=4001,heat=3002,dry=3003))
        cycle["actions"]["halt"] = {"active":False,"heat":False,"dry":False}
        self.spec["sharedLua"] = """function advance(s,dt) cycleBatch(s,dt) end
function cmd_go(s) cycleBatch(s,0,true) end
"""
        return cycle

    def test_batch_display_contract_checks_field_ownership_before_save(self):
        cycle = self.batch_fixture()
        self.spec["points"].extend([[5101, "Status", "BOOL", 7], [5102, "Extra", "UINT16", 10]])
        self.spec["pages"][0]["design"]["metrics"].append(["lamp", "Status", ["0", "5101"]])
        self.spec["pages"][1]["design"]["metrics"].append(["orphan", "Extra", ["0", "5102"]])
        with self.assertRaisesRegex(ValueError, r"home.lamp=5101.*detail.orphan=5102"):
            pb.create(self.spec, self.dest, check_batch=True)
        self.assertFalse(self.dest.exists())
        cycle["fields"]["active"] = 5101
        cycle["fields"]["extra"] = 5102
        self.spec["sharedLua"] += '\n-- s.extra = 9\nlocal demo = "s.extra = 9"\n'
        self.spec["sharedLua"] += 'function display(s) return s.extra == 9 end\n'
        with self.assertRaisesRegex(ValueError, "Missing Lua assignments.*extra"):
            pb.create(self.spec, self.dest, check_batch=True)
        self.assertFalse(self.dest.exists())
        # Existing callers may use an independent source. Report it without changing their files.
        report = pb.create(self.spec, self.dest)
        self.assertIn("extra", report["batchReview"][0])
        self.assertFalse(report["businessVerified"])

    def test_batch_share_reuses_mapped_points_and_requires_custom_assignments(self):
        cycle = self.batch_fixture()
        cycle["fields"].update(left=5101, right=5102)
        self.spec["points"].extend([[5101, "Left", "UINT16", 10], [5102, "Right", "UINT16", 11]])
        self.spec["pages"].append(dict(page=dict(ui_code="split", displayName="Split"), design=dict(
            metrics=[["allDone", "Pieces", ["0", "2002"]]], shareTotal="allDone",
            share=[["Left", ["0", "5101"]], ["Right", ["0", "5102"]]])))
        with self.assertRaisesRegex(ValueError, "Missing Lua assignments.*left, right"):
            pb.create(self.spec, self.dest, check_batch=True)
        self.spec["sharedLua"] = self.spec["sharedLua"].replace("cycleBatch(s,dt)",
            "cycleBatch(s,dt)\n  s.right = math.floor(s.count / 3)\n  s.left = s.count - s.right")
        report = pb.create(self.spec, self.dest, check_batch=True)
        self.assertNotIn("batchReview", report)
        self.assertFalse(report["businessVerified"])

    def test_internal_storage_after_arrays_and_unchanged_input(self):
        cycle = self.batch_fixture()
        cycle["internal"] = True
        del cycle["clock"], cycle["ready"], cycle["fields"]["active"]
        self.spec["points"].extend([[5010,"A","UINT32",30,3],[5020,"B","BOOL",25,4]])
        before = json.dumps(self.spec)
        report = pb.create(self.spec, self.dest)
        self.assertEqual(json.dumps(self.spec),before)
        self.assertEqual(report["internalPointIds"],dict(clock=5024,ready=5025,active=5026))
        rows = pb.read(self.dest/"device/local_hmi.json")["points"][-3:]
        self.assertEqual([(p["segment"],p["address"],p["dataType"]) for p in rows],
                         [("LW","36","UINT32"),("LB","29","BOOL"),("LB","30","BOOL")])
        self.assertIn("cycleBatch(state,0)",(self.dest/"pages/home.lua").read_text("utf8"))

    def test_internal_points_never_repair_stale_bindings(self):
        cycle = self.batch_fixture()
        cycle["internal"] = True
        self.reject("omit clock/ready")
        del cycle["clock"], cycle["ready"]
        _,_,ids = pb.cycle_device(self.spec)
        self.assertNotIn("active", ids)
        cycle["fields"]["active"] = ids["ready"]
        self.reject("never automatic")
        cycle["fields"]["active"] = 3005
        self.spec["pages"][0]["design"]["metrics"].append(["hidden","flag",["0",str(ids["ready"])]])
        self.reject("explicitly declared")

    def test_batch_guide_rejects_manual_counting_and_occupied_output(self):
        self.batch_fixture()
        self.spec["sharedLua"] = self.spec["sharedLua"].replace("cycleBatch(s,dt)", "cycleStep(s.elapsed,dt)")
        self.reject("Remove cycleStep and manual counting")
        self.dest.mkdir()
        existing = self.dest/"spec.json"
        existing.write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError, "unused child"):
            pb.create(self.spec, self.dest)
        self.assertEqual(existing.read_bytes(), b"preserve")
        self.assertEqual(list(self.dest.iterdir()), [existing])

    def test_batch_rejects_ambiguous_feedback_and_stale_points(self):
        c = self.batch_fixture()
        c["fields"]["heat"] = 9000
        c["fields"]["dry"] = 9001
        self.reject("heat=9000, dry=9001.*3002.*3003")
        c["fields"].update(heat=3002, dry=3002, active=c["ready"])
        self.reject("active=.* duplicates ready.*dry=3002 duplicates heat.*3003.*3005")
        c["fields"]["active"] = 3005
        c["fields"].update(heat=3002, dry=3003)
        c["batch"]=65536
        self.reject("sufficient range")
        c["batch"]=8
        for invalid in (dict(locked=False),dict(active=False),dict(heat=True),dict(active=True)):
            c["actions"]["halt"]=invalid
            self.reject("Batch stop")
        c["actions"]["halt"]=dict(active=False,heat=False,dry=False)
        self.spec["pages"][1]["design"]["metrics"][1][2] = ["0","3004"]
        self.reject("distinct feedback")

    def test_batch_actual_lua_start_pause_slow_resume_and_limit(self):
        self.batch_fixture()
        pb.create(self.spec,self.dest)
        if not pb.lua_executable(None):
            self.skipTest("Requires Lua")
        source = (self.dest/"pages/home.lua").read_text("utf8")
        harness = """
local clock, regs = 10, {}
local os, ui = {time=function() return clock end}, {}
function ui:read(dev,seg,addr) return regs[seg..addr] or '0' end
function ui:write(dev,seg,addr,v) regs[seg..addr]=v return true end
""" + source + """
hmiCycleTick()
assert(regs.LW5=='9' and regs.LW6=='9')
onClickgo()
assert(regs.LB1=='1' and regs.LB4=='1')
clock=17; hmiCycleTick()
assert(regs.LW0=='7' and regs.LB1=='0' and regs.LB2=='1')
onClickhalt(); clock=45; hmiCycleTick()
assert(regs.LW0=='7' and regs.LB1=='0' and regs.LB2=='0' and regs.LB4=='0')
onClickgo(); clock=98; hmiCycleTick()
assert(regs.LW0=='0' and regs.LW3=='3' and regs.LW6=='6' and regs.LB1=='1')
clock=400; onClickgo()
assert(regs.LW0=='0' and regs.LW3=='9' and regs.LW6=='0')
assert(regs.LB1=='0' and regs.LB2=='0' and regs.LB4=='0')
"""
        subprocess.run([pb.lua_executable(None),"-"], input=harness.encode(),check=True,timeout=10)

    def test_periodic_outcomes_use_completed_items_across_boundaries(self):
        cycle = self.batch_fixture()
        cycle["fields"].update(alpha=5101, beta=5102, gamma=5103)
        cycle.update(batch=11, outcomes=["alpha", "beta", "alpha", "gamma", "beta"])
        self.spec["points"].append([5101, "Bins", "UINT16", 10, 3])
        self.spec["pages"].append(dict(page=dict(ui_code="split", displayName="Split"), design=dict(
            share=[["A", ["0","5101"]], ["B", ["0","5102"]], ["C", ["0","5103"]]])))
        report = pb.create(self.spec, self.dest, check_batch=True)
        self.assertNotIn("batchReview", report)
        if not pb.lua_executable(None):
            self.skipTest("Requires Lua")
        source = (self.dest/"pages/home.lua").read_text("utf8")
        harness = """
local clock, regs = 10, {}
local os, ui = {time=function() return clock end}, {}
function ui:read(dev,seg,addr) return regs[seg..addr] or '0' end
function ui:write(dev,seg,addr,v) regs[seg..addr]=v return true end
""" + source + """
local function check(a,b,c)
 assert(tonumber(regs.LW10 or 0)==a and tonumber(regs.LW11 or 0)==b and tonumber(regs.LW12 or 0)==c)
 assert(tonumber(regs.LW3 or 0)==a+b+c)
end
hmiCycleTick(); onClickgo(); check(0,0,0)
clock=29; hmiCycleTick(); check(0,0,0)
clock=30; hmiCycleTick(); check(1,0,0)
clock=50; hmiCycleTick(); check(1,1,0)
clock=89; onClickhalt(); check(2,1,0)
clock=150; hmiCycleTick(); check(2,1,0)
onClickgo(); clock=151; hmiCycleTick(); check(2,1,1)
clock=171; hmiCycleTick(); check(2,2,1)
clock=511; hmiCycleTick(); onClickgo(); check(5,4,2)
"""
        subprocess.run([pb.lua_executable(None),"-"],input=harness.encode(),check=True,timeout=30)

    def test_periodic_outcomes_reject_invalid_sources(self):
        cycle = self.batch_fixture()
        cycle["fields"].update(left=5101, right=5102)
        self.spec["points"].append([5101, "Bins", "UINT16", 10, 2])
        for invalid in (None, "left", ["left"]*2, ["left", "right"]*33, ["left", None]):
            cycle["outcomes"] = invalid
            self.reject("cycle.outcomes")
        for invalid in ("missing", "active", "elapsed", "count", "heat", "remaining"):
            cycle["outcomes"] = ["left", invalid]
            self.reject("integer cycle.fields")
        del cycle["batch"]
        self.reject("outcomes requires cycle.batch")

    def test_batch_every_and_custom_writer(self):
        cycle = self.batch_fixture()
        cycle["fields"].update(regular=5101, rare=5102)
        self.spec["points"].append([5101, "Bins", "UINT16", 10, 2])
        cycle["outcomes"] = dict(every=3, regular="regular", special="rare")
        original = self.spec["sharedLua"]
        self.spec["sharedLua"] = original.replace("cycleBatch(s,dt)", "cycleBatch(s,dt); s.rare=0")
        with self.assertRaisesRegex(ValueError, "already computes.*rare"):
            pb.create(self.spec, self.dest, check_batch=True)
        self.assertFalse(self.dest.exists())
        self.spec["sharedLua"] = original
        for invalid in (dict(every=True), dict(every=1), dict(every=3.5), dict(every=2**32),
                        dict(extra=1), dict(special="regular")):
            cycle["outcomes"] = dict(dict(every=3, regular="regular", special="rare"), **invalid)
            self.reject("cycle.outcomes")
        cycle["outcomes"] = dict(every=3, regular="regular", special="rare")
        pb.create(self.spec, self.dest, check_batch=True)
        if not pb.lua_executable(None):
            self.skipTest("Requires Lua")
        code = (self.dest/"pages/home.lua").read_text("utf8") + """
local state = {count=0,elapsed=0}
cycleBatch(state,0,true)
for n=0,9 do
  assert(state.count==n and state.rare==math.floor(n/3) and state.regular+state.rare==n)
  cycleBatch(state,20)
end
"""
        subprocess.run([pb.lua_executable(None),"-"],input=code.encode(),check=True,timeout=30)

    def test_batch_missing_metric_reports_page_and_all_local_ids(self):
        self.batch_fixture()
        panel = self.spec["pages"][1]["design"]
        panel["metrics"] = panel["metrics"][:1]
        self.reject("detail.*metrics.*first.*second.*BOOL")

    def named_example(self):
        cycle = self.batch_fixture()
        del self.spec["points"], cycle["fields"], cycle["ready"], cycle["clock"]
        cycle["localPoints"] = [[k,k,"BOOL"] for k in ("heat","active","locked","dry")]
        cycle["localPoints"] += [[k,k,"UINT32"] for k in ("target","count","remaining","elapsed")]
        self.spec["pages"][0]["design"]["metrics"] = [["c","Done","count"]]
        self.spec["pages"][1]["design"]["metrics"] = [
            ["t","Time","elapsed"], ["first","Heat","heat"], ["second","Dry","dry"]]
        self.spec["pages"].append(dict(page=dict(ui_code="split",displayName="Split"), design=dict(
            metrics=[["n","Plan","target"]], shareTotal="n", share=[["Done","count"],["Left","remaining"]])))
        return cycle

    def test_receipt_reads_saved_widgets_without_rereading_or_disclosing_lua(self):
        self.named_example()
        original = pb.write_json
        def write(path, data):
            if path.name == "home.tui":
                data = json.loads(json.dumps(data))
                control = next(w for w in data["widgets"] if w["widgetId"]=="c")
                control["widgetId"] = "savedMetric"
            return original(path, data)
        with patch.object(pb, "write_json", side_effect=write):
            report = pb.create(self.spec, self.dest, receipt=True)
        receipt = report["staticReceipt"]
        self.assertFalse(report["businessVerified"])
        self.assertFalse(report["nativeValidationExecuted"])
        self.assertEqual(receipt["home"], "home")
        self.assertEqual(receipt["pairedLuaPages"], 3)
        self.assertEqual(receipt["omitted"], 0)
        by_id = {row["page"]:row for row in receipt["pages"]}
        self.assertEqual(by_id["home"]["localReads"]["savedMetric"], "LW2")
        self.assertEqual(set(by_id["home"]["links"]), {"detail", "split"})
        self.assertIn("onClickgo", by_id["home"]["luaCallbacks"])
        self.assertEqual(by_id["split"]["charts"], ["pie-chart"])
        self.assertEqual(by_id["split"]["sharePointIds"], ["1006","1007"])
        self.assertNotIn("function advance", json.dumps(receipt))

    def test_receipt_hints_group_local_draft_errors_without_changing_inputs(self):
        draft = dict(name="panel-1", cycle=dict(actions=dict(go={"guarded":True})),
                     pages=[dict(page=dict(ui_code="home"),
                                 design=dict(shareTotal="sum", metrics=[["sum","Total","x"]],
                                             share=[["X","x"],["Y","y"]]))])
        before = json.dumps(draft)
        hints = pb._repair_hints(draft)
        self.assertEqual(json.dumps(draft), before)
        self.assertEqual(len(hints), 3)
        self.assertIn("name:", hints[0])
        self.assertIn('"go":"guarded"', hints[1])
        self.assertIn("pages[0].design.metrics", hints[2])
        draft["name"] = "panel_1"
        draft["cycle"]["actions"]["go"] = "guarded"
        draft["pages"][0]["design"]["metrics"][0][-1] = "total"
        self.assertEqual(pb._repair_hints(draft), [])
        self.assertEqual(pb._repair_hints(None), [])
        self.assertEqual(len(pb._repair_hints(dict(name="ok", pages=[{"page":{}}]*20))),4)

    def test_receipt_gallery_hints_preserve_required_assets(self):
        self.unit_spec()
        hints = pb._repair_hints(self.spec, ValueError("No verified static image. Review subject"))
        self.assertIn("optional design.units", hints[0])
        self.assertIn("pages[0].design.units", hints[1])
        self.assertEqual(pb._repair_hints(self.spec, ValueError("different error")), [])
        self.assertEqual(pb._repair_hints({"name":"ok", "pages":[{"design":None}]}), [])

    def test_receipt_is_optional_and_bounded(self):
        self.assertNotIn("staticReceipt", pb.create(self.spec, self.dest))
        pages = [(None, dict(ui_code="p"+str(i), widgets=[])) for i in range(4000)]
        info = pb._receipt(pages, [], "p0")
        self.assertEqual(len(info["pages"]), 8)
        self.assertEqual(info["omitted"],3992)
        self.assertLess(len(json.dumps(info)),2304)

    def test_named_points_equivalent_to_explicit_shared_bindings(self):
        self.named_example()
        before = json.dumps(self.spec)
        explicit = pb.resolve_local_points(self.spec)
        self.assertEqual(explicit["points"][5], [1006,"count","UINT32",2])
        self.assertEqual(explicit["pages"][2]["design"]["share"][0][1], ["0","1006"])
        self.assertEqual(explicit["pages"][0]["design"]["metrics"][0][2], ["0","1006"])
        self.assertTrue(pb.create(self.spec, self.dest, check_batch=True)["success"])
        self.assertEqual(before, json.dumps(self.spec))
        other = self.dest.with_name("explicit")
        self.assertTrue(pb.create(explicit, other, check_batch=True)["success"])
        def files(folder):
            return {p.relative_to(folder):p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        self.assertEqual(files(self.dest),files(other))

    def test_named_points_reject_ambiguous_and_stale_references(self):
        cycle = self.named_example()
        self.spec["points"] = []
        self.reject("omit points")
        del self.spec["points"]
        cycle["localPoints"].append(["heat","Other","UINT16"])
        self.reject("Duplicate local field")
        cycle["localPoints"].pop()
        for ref in ("unknown", ["0","1006"], 1006):
            self.spec["pages"][2]["design"]["share"][0][1] = ref
            self.reject("split.share.*field name")

    def test_batch_colors_follow_stop_rules_not_captions(self):
        cycle = self.batch_fixture()
        self.spec["pages"][0]["design"]["actions"].append(["hold", "Reset"])
        cycle["actions"]["hold"] = dict(active=False, heat=False, dry=False, locked=True)
        for theme, expected in (("dark", ("#48341F", "#AD2637")),
                                ("light", ("#FFF1D4", "#B42334"))):
            self.spec["theme"] = theme
            dest = self.dest.with_name(theme)
            pb.create(self.spec, dest)
            native = pb.read(dest/"pages/home.tui")
            props = {w["widgetId"]:w["props"] for w in native["widgets"]}
            self.assertEqual(tuple(props[k]["backgroundColor"] for k in ("halt","hold")), expected)
            self.assertNotIn(props["go"]["backgroundColor"], expected)
            self.assertEqual(props["hold"]["textStyle"]["color"], "#FFFFFF")
            self.assertEqual(props["hold"]["text"], "Reset")

    def test_user_phase_helper_is_preserved(self):
        self.cycle_fixture()
        self.spec["sharedLua"] = ("function cyclePhase(t) return t end\n"
                                  + self.spec["sharedLua"].replace("s.v+dt", "s.v+cyclePhase(dt)"))
        pb.create(self.spec,self.dest)
        source = (self.dest/"pages/home.lua").read_text("utf8")
        self.assertEqual(source.count("function cyclePhase("), 1)
        self.assertIn(self.spec["sharedLua"], source)

    def test_phase_boundaries_slow_turn_and_invalid_inputs(self):
        self.cycle_fixture()
        self.spec["sharedLua"] = """function advance(s,dt)
  if s.run then s.v,s.n=cyclePhase(s.v,dt,{2,3,7}) end
end
function cmd_go(s) s.run=true end
"""
        pb.create(self.spec,self.dest)
        source = (self.dest/"pages/home.lua").read_text("utf8")
        try:
            host = io.lua_executable(None)
        except io.TaskError:
            self.skipTest("Requires the packaged Lua host")
        checks = """
local function check(pos,dt,x,y,z)
  local p,n,i=cyclePhase(pos,dt,{2,3,7})
  assert(p==x and n==y and i==z)
end
check(0,0,0,0,1)
check(1,1,2,0,2)
check(4,1,5,0,3)
check(11,1,0,1,1)
check(11,25,0,3,1)
check(0,4294967295,3,357913941,2)
for _,t in ipairs({{}, {0}, {-1}, {0.5}, {4294967295,1}}) do
  assert(not pcall(cyclePhase,0,0,t))
end
assert(not pcall(cyclePhase,12,0,{2,3,7}))
assert(not pcall(cyclePhase,1,-1,{2,3,7}))
assert(not pcall(cyclePhase,0,1,{2,3,7},-1))
for _,step in ipairs({1, 12, 36, 1107, 4294967295}) do
  local pos,done,i=cyclePhase(11,step,{2,3,7},1)
  assert(pos==0 and done==1 and i==0)
end
local p,n,i=cyclePhase(1,1,{2,3,7},0)
assert(p==0 and n==0 and i==0)
p,n,i=cyclePhase(11,3,{2,3,7},2)
assert(p==2 and n==1 and i==2)
"""
        subprocess.run([host,"-"],input=(source+checks).encode(), check=True, timeout=10)

    def test_cycle_contract_errors_before_save(self):
        for k, v, msg in (("clock", 1001, "distinct"), ("ready", 3008, "distinct"),
                          ("fields", {"x": 2002}, "BOOL assignments"),
                          ("actions", {"go": "guarded"}, "every design action"),
                          ("actions", {"go": "guarded", "halt": {"v": False}}, "BOOL assignments")):
            self.cycle_fixture()
            self.spec["cycle"][k] = v
            self.reject(msg)
        self.cycle_fixture()
        self.spec["pages"][1]["lifecycleScripts"] = {}
        self.reject("cycle owns lifecycle")
        del self.spec["pages"][1]["lifecycleScripts"]
        with self.assertRaisesRegex(ValueError, "Require independent"):
            pb.create(self.spec, self.dest, required_independent=["go"])
        self.spec["sharedLua"] = "function advance(s,dt) return end"
        self.reject("cmd_go")

    def test_named_cycle_repair_round_preserves_overrides_and_checkpoint(self):
        self.pair_spec()
        root = self.dest.parent
        spec, old, new, plan, receipt = (root/n for n in ("spec.json","a.lua","b.lua","plan.json","r.json"))
        old.write_text(self.spec.pop("sharedLua"), encoding="utf8")
        new.write_text(old.read_text("utf8").replace("s.sum=s.sum","s.sum=s.sum+dt"), encoding="utf8")
        pb.write_json(spec, self.spec)
        pb.create(pb.input_spec(spec, old), self.dest, check_local=True)
        script = self.dest/"pages/detail.lua"
        suffix = b"-- retained manual suffix"+(b"\r\n" if b"\r\n" in script.read_bytes() else b"\n")
        script.write_bytes(script.read_bytes()+suffix)
        ui = script.with_suffix(".tui")
        manual = pb.read(ui)
        manual["displayName"] = "Manual"
        pb.write_json(ui, manual)
        snapshot = lambda: {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}
        initial = snapshot()
        args = self.dest, spec, old, new, plan
        status = lambda: shared_lua_plan.prepare(*args, check_local=True, status_receipt=receipt)
        proposal = shared_lua_plan.prepare(*args, check_local=True)
        self.assertEqual(proposal["state"], "prepared")
        checked = status()
        self.assertEqual(checked["state"], "planned")
        self.assertTrue(checked["checkpointVerified"])
        self.assertFalse(checked["planWritten"])
        self.assertFalse(receipt.exists())
        self.assertEqual(snapshot(), initial)
        other = root/"unrelated"
        other.mkdir()
        (other/"project.tnp").write_bytes(b"invalid but unrelated")
        workspace = lambda: shared_lua_plan.prepare(root, *args[1:], status_receipt=receipt)
        self.assertEqual(workspace()["state"], "planned")
        with self.assertRaises(ValueError):
            shared_lua_plan.prepare(root, spec, old, new, root/"other.json")
        self.assertFalse((root/"other.json").exists())
        lock = self.dest/".hmi-task.lock"
        lock.write_bytes(b"active")
        with self.assertRaisesRegex(ValueError, "write pending"):
            status()
        lock.unlink()
        journal = receipt.with_name("r.json.recovery.json")
        journal.write_bytes(b"pending")
        with self.assertRaisesRegex(ValueError, "Pending journal"):
            status()
        journal.unlink()
        cmd = SimpleNamespace(project=self.dest, command="apply", changes_file=plan, receipt=receipt)
        self.assertTrue(file_round.edit_round(cmd, pb.hmi.check)["success"])
        current = snapshot()
        self.assertEqual({p.suffix for p in current if current[p]!=initial[p]}, {".lua"})
        self.assertTrue(script.read_bytes().endswith(suffix))
        self.assertEqual(status()["state"], "applied")
        self.assertEqual(workspace(), status())
        self.assertEqual(status()["planHash"], proposal["planHash"])
        saved = receipt.read_bytes()
        record = pb.read(receipt)
        record["files"][0]["after"] = "a"*64
        pb.write_json(receipt, record)
        with self.assertRaisesRegex(ValueError, "file evidence"):
            status()
        receipt.write_bytes(saved)
        modified = new.read_bytes()
        new.write_bytes(modified+b"-- stale input")
        with self.assertRaises(ValueError):
            status()
        new.write_bytes(modified)
        script.write_bytes(initial[script])
        with self.assertRaises(ValueError):
            status()
        self.assertEqual(script.read_bytes(), initial[script])
        script.write_bytes(current[script])
        ui.write_bytes(current[ui]+b"\n")
        with self.assertRaisesRegex(ValueError, "Project changed"):
            status()
        process = subprocess.run([sys.executable, "-B", shared_lua_plan.__file__, self.dest,
                                  "--spec", spec, "--before", old, "--after", new,
                                  "--output", plan, "--status-receipt", receipt],
                                 capture_output=True, timeout=30)
        self.assertEqual(process.returncode, 1)
        verdict = json.loads(process.stdout)
        self.assertEqual(verdict["state"], "review")
        self.assertIsNone(verdict["saved"])
        for key in ("success", "retryable", "checkpointVerified", "planWritten", "automaticReplay"):
            self.assertFalse(verdict[key])
        self.assertFalse(verdict["runtimeVerified"])
        self.assertEqual(verdict["acceptance"]["verified"], [])
        self.assertIn("discrepancy", verdict["acceptance"]["remaining"][0])
        self.assertIn("project revision differs", verdict["error"])
        self.assertEqual(receipt.read_bytes(), saved)
        ui.write_bytes(current[ui])
        cmd.command = "undo"
        self.assertTrue(file_round.edit_round(cmd, pb.hmi.check)["success"])
        self.assertEqual(status()["state"], "undone")
        self.assertEqual(workspace(), status())
        original_plan = plan.read_bytes()
        wrong = pb.read(plan)
        wrong["projectKey"] = "0"*64
        pb.write_json(plan, wrong)
        with self.assertRaisesRegex(ValueError, "No matching"):
            workspace()
        plan.write_bytes(original_plan)
        script.write_bytes(current[script])
        with self.assertRaises(ValueError):
            status()
        script.write_bytes(initial[script])
        self.assertEqual(initial,snapshot())
        self.assertFalse(status()["automaticReplay"])

    def test_named_cycle_edit_rejects_point_drift_and_unknown_fields(self):
        self.pair_spec()
        spec, old, new, out = (self.dest.parent/n for n in ("spec.json","a.lua","b.lua","plan.json"))
        old.write_text(self.spec.pop("sharedLua"),encoding="utf8")
        pb.write_json(spec, self.spec)
        pb.create(pb.input_spec(spec, old), self.dest)
        args = self.dest, spec, old, new, out
        new.write_text(old.read_text("utf8").replace("s.sum=s.sum","s.sum=s.missing"),encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Undeclared state"):
            shared_lua_plan.prepare(*args, check_local=True)
        with self.assertRaisesRegex(ValueError, "Undeclared state"):
            shared_lua_plan.prepare(*args, check_local=None)
        self.spec["cycle"]["localPoints"].reverse()
        pb.write_json(spec, self.spec)
        with self.assertRaisesRegex(ValueError, "Local point definitions changed"):
            shared_lua_plan.prepare(*args, check_local=True)
        self.assertFalse(out.exists())

    def test_cycle_shared_edit_rejects_diverged_io(self):
        self.cycle_fixture()
        spec, old, new, out = (self.dest.parent/n for n in ("spec.json","a.lua","b.lua","plan.json"))
        old.write_text(self.spec.pop("sharedLua"), encoding="utf8")
        new.write_text(old.read_text("utf8").replace("v+dt", "v+2*dt"), encoding="utf8")
        pb.write_json(spec, self.spec)
        pb.create(pb.input_spec(spec, old), self.dest)
        path = self.dest/"pages/detail.lua"
        original = path.read_bytes()
        path.write_bytes(original.replace(b"pcall(f.get)", b"pcall(f.get,1)"))
        args = self.dest, spec, old, new, out
        self.assertEqual(shared_lua_plan.prepare(*args)["conflicts"], ["detail"])
        self.assertFalse(out.exists())
        path.write_bytes(original)
        self.assertEqual(shared_lua_plan.prepare(*args)["state"], "prepared")

    def test_overlapping_long_point_rejected(self):
        self.spec["points"].append([4001, "X", "UINT16", 4])
        self.reject("Overlapping")

    def test_explicit_page_activates_hooks_without_overwriting_user_flags(self):
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="Details",
                                               lifecycle=dict(enable_init_script=False)),
                                     widgets=[dict(id="n", type="label", props=dict(text="A"))],
                                     lifecycleScripts={"init":"local a=1", "userTimer":"local n=1"})
        pb.create(self.spec, self.dest)
        flags = pb.read(self.dest/"pages/detail.tui")["lifecycle"]
        self.assertFalse(flags["enable_init_script"])
        self.assertTrue(flags["enable_user_timer"])
        self.assertEqual(flags["user_timer_interval_ms"], 500)

    def test_explicit_control_errors_locate_page_and_field(self):
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="D"),
                                     widgets=[dict(widgetId="wrong",widgetType="label")])
        self.reject(r"detail: widgets\[0\] needs id and type")

    def test_chart_inherits_theme_but_respects_existing_style(self):
        self.spec["theme"] = "light"
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="D"),
            widgets=[dict(id="pie", type="pie-chart", x=10, y=10, width=480, height=400),
                     dict(id="line", type="line-chart", x=520, y=10, width=480, height=400,
                          props={"themeStyle":"21","backgroundColor":"#112233"})])
        pb.create(self.spec, self.dest)
        page = pb.read(self.dest/"pages/detail.tui")
        fields = {w["widgetId"]:w["props"] for w in page["widgets"]}
        self.assertEqual(page["backgroundColor"], "#EBF2F8")
        self.assertEqual(str(fields["pie"]["themeStyle"]), "25")
        self.assertEqual(fields["line"]["backgroundColor"], "#112233")
        self.assertEqual(str(fields["line"]["themeStyle"]), "21")

    def test_preserve_adjacent_status_lamps_as_a_band(self):
        self.spec["size"] = [1024, 600]
        self.spec["points"][-1].append(4)
        ids = [1001, 2001, 2002, 3001, 3002, 3003, 3004]
        self.spec["pages"][0]["design"]["metrics"] = [
            ["v"+str(i), "Value", ["0", str(pid)]] for i, pid in enumerate(ids)]
        pb.create(self.spec, self.dest)
        ws = {w["widgetId"]: w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        boxes = [ws[f"v{i}_panel"] for i in range(len(ids))]
        self.assertEqual(len({box["y"] for box in boxes}), 2)
        for group in (boxes[:3], boxes[3:]):
            self.assertEqual(len({box["y"] for box in group}), 1)
            self.assertTrue(all(a["x"]+a["width"] < b["x"] for a,b in zip(group,group[1:])))

    def test_six_actions_keep_distinct_targets(self):
        page = self.spec["pages"][0]
        page["design"]["actions"] = [["b"+str(i), "Go"] for i in range(6)]
        page["lua"] = "\n".join("function onClickb"+str(i)+"() end" for i in range(6))
        pb.create(self.spec, self.dest)
        buttons = sorted((w["x"], w["width"]) for w in pb.read(self.dest/"pages/home.tui")["widgets"]
                         if w["widgetType"] == "button" and not w["widgetId"].startswith("nav_"))
        self.assertEqual(len(buttons),6)
        self.assertTrue(all(x+w <= nx for (x,w),(nx,_) in zip(buttons,buttons[1:])))

    def test_dark_pie_requires_all_runtime_transparency_fields(self):
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="D"),
            widgets=[dict(id="pie", type="pie-chart", x=10, y=10, width=480, height=400)])
        pb.create(self.spec, self.dest)
        props = pb.read(self.dest/"pages/detail.tui")["widgets"][0]["props"]
        self.assertEqual(props["backgroundColor"], "transparent")
        self.assertEqual(props["fill"]["mode"], "none")
        self.assertTrue(props["alwaysDrawPlotArea"])

    def test_duplicate_block_ids_rejected(self):
        self.spec["points"].append([2002, "X", "INT16", 9])
        self.reject("Repeated")

    def test_unknown_binding_on_last_page_leaves_nothing(self):
        self.spec["pages"][1]["design"]["metrics"][0][2][1] = "9999"
        self.reject("detail:")

    def test_invalid_page_paths(self):
        for value in ("Home", "aux", "../outside", "C:bad"):
            self.spec["pages"][1]["page"]["ui_code"] = value
            self.reject("Duplicate|Reserved|identifiers")

    def test_actions_cannot_silently_lose_callbacks(self):
        self.spec["pages"][1]["design"]["actions"] = [["go", "Run"]]
        for text in ("-- function onClickgo() end", "local function onClickgo() end",
                     "function onClickgo() end\nfunction onClickgo() end"):
            self.spec["pages"][1]["lua"] = text
            self.reject("onClickgo")

    def test_independent_action_contract(self):
        first, second = self.spec["pages"]
        first["design"]["actions"] = [["go","Go"]]
        first["lua"] = "function onClickgo() local v = 1 end"
        def generate():
            return pb.create(self.spec, self.dest, required_actions=["go","confirm"])
        with self.assertRaisesRegex(ValueError, "Missing .*confirm"):
            generate()
        second["design"]["actions"] = [["confirm","Confirm"]]
        second["lua"] = "function onClickconfirm() -- empty\nend"
        with self.assertRaisesRegex(ValueError, "Empty action"):
            generate()
        second["lua"] = "function onClickconfirm() local v = true end"
        first["design"]["actions"].append(["confirm","Repeated"])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            generate()
        first["design"]["actions"].pop()
        report = generate()
        self.assertEqual(report["actionPages"], {"go":"home", "confirm":"detail"})
        self.assertFalse(report["businessVerified"])

    def test_editable_source_instead_of_inline_lua(self):
        path = self.dest.parent/"intent.json"
        logic = self.dest.parent/"logic.lua"
        logic.write_text("-- 运行\nfunction reset() end\n", "utf-8-sig")
        self.spec["pages"][0]["lua"] = "function tick() end"
        pb.write_json(path, self.spec)
        pb.create(pb.input_spec(path, logic), self.dest)
        self.assertEqual((self.dest/"pages/home.lua").read_text("utf8"),
                         "-- 运行\nfunction reset() end\n\nfunction tick() end\n")
        self.assertNotIn("logic.lua", (self.dest/"pages/detail.lua").read_text("utf8"))
        pb.write_json(path, dict(self.spec, sharedLua="function reset() end"))
        with self.assertRaisesRegex(ValueError, "never both"):
            pb.input_spec(path, logic)

    def unit_spec(self):
        self.spec["points"].append([3002, "Ready", "BOOL", 1])
        self.spec["pages"][0]["design"] = dict(
            metrics=[["a", "Output A", ["0","2001"]], ["b", "Output B", ["0","2002"]],
                     ["rA", "Active", ["0","3001"]], ["rB", "Ready", ["0","3002"]],
                     ["sum", "Total", ["0","1001"]]],
            actions=[["arm","Arm"], ["stop","Stop"], ["reset","Reset"]],
            units=[["East",None,"a","rA",["arm"]],["West",None,"b","rB",["stop"]]])
        self.spec["sharedLua"] = "\n".join("function onClick"+k+"() return true end"
                                           for k in ("arm","stop","reset"))
        return self.spec["pages"][0]["design"]

    def test_pinned_metric_bindings_on_multiple_pages(self):
        def create(*refs):
            return pb.create(self.spec, self.dest, required_metrics=refs)
        for bad in ["home.t=2001", "home.T=1001", "absent.t=1001", "detail.t=", "home.t=01"]:
            with self.assertRaises(ValueError):
                create(bad)
            self.assertFalse(self.dest.exists())
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            create("detail.t=1001", "detail.t=2002")
        apply = pb.Builder.apply
        def swapped(builder, delta):
            native = apply(builder, delta)
            next(w for w in native["widgets"] if w["widgetId"] == "t")["props"]["readDevice"]["address"] = "1"
            return native
        with patch.object(pb.Builder, "apply", swapped):
            with self.assertRaisesRegex(ValueError, "Native metric binding"):
                create("home.t=1001")
            self.assertFalse(self.dest.exists())
        self.assertEqual(create("home.t=1001", "detail.t=1001")["verifiedMetricCount"], 2)

    def test_instrument_groups_preserve_values_and_reject_invalid_ranges(self):
        design = self.spec["pages"][0]["design"]
        design["metrics"] += [["run","Running",["0","3001"]],["n","Count",["0","2001"]]]
        for bad in ({"run":[0,1]}, {"t":[10,10]}, {"t":[False,10]}, {"unknown":[0,10]}):
            design["scales"] = bad
            self.reject("Scales|scale limits")
        design["scales"] = {"t":[0,100]}
        pb.create(self.spec, self.dest)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        self.assertEqual(ws["t_scale"]["props"]["readDevice"], ws["t"]["props"]["readDevice"])
        self.assertEqual(ws["t_scale"]["widgetType"], "pro_h")
        self.assertEqual(ws["run"]["widgetType"], "bit_lamp")
        self.assertNotIn("n_scale", ws)
        self.assertGreater(ws["run_panel"]["y"], ws["n_panel"]["y"])
        self.assertEqual(ws["t_max"]["props"]["text"], "100")
        self.assertGreaterEqual(ws["t_scale"]["x"], ws["t"]["x"]+ws["t"]["width"])
        self.assertGreater(ws["n_panel"]["y"], ws["t_panel"]["y"])

    def test_sparse_draft_advice_skips_equipment_sequence(self):
        item = dict(page=dict(ui_code="cmd"), design=dict(metrics=[["v","Rate","speed"]],
                                                          actions=[["on","Run"]]))
        other = dict(item, page=dict(ui_code="monitor"))
        fields = dict(speed="UINT16", ready="BOOL")
        notes = pb._layout_review([item,other], fields)
        self.assertTrue(any("visible feedback" in n for n in notes))
        self.assertTrue(any("similar structure" in n for n in notes))
        item["design"]["stages"] = [["a","a.png","One","First"],["b","b.png","Two","Last"]]
        self.assertFalse(pb._layout_review([item],fields))

    def test_business_canvas_has_native_bindings_and_independent_positions(self):
        d = self.spec["pages"][0]["design"]
        d.update(metrics=[["t","Temperature",["0","1001"]],["lamp","Fault",["0","3001"]]],
                 scales={"t":[0,100]}, canvas=[["t",0,0,45,65], ["@Drive",50,0,50,15],
                                                 ["lamp",55,25,39,30,"danger"],["@-",0,86,95,1]])
        pb.create(self.spec,self.dest)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        self.assertNotIn("t_panel",ws)
        self.assertLess(ws["t"]["x"],ws["lamp"]["x"])
        self.assertEqual(ws["t"]["props"]["readDevice"],ws["t_scale"]["props"]["readDevice"])
        self.assertEqual(ws["lamp"]["widgetType"],"bit_lamp")
        self.assertIn("#FF453A",json.dumps(ws["lamp"]))

    def test_canvas_fits_partial_draft_without_changing_adjacency(self):
        from business_canvas import regions
        rows = [["first",5,10,15,10],["next",20,10,20,10],["end",5,20,35,18]]
        slots = dict((k,r) for k,_,r in regions(rows,{"first","next","end"},(0,0,1000,600)))
        self.assertEqual(slots["first"][0]+slots["first"][2],slots["next"][0])
        self.assertEqual(slots["first"][1]+slots["first"][3],slots["end"][1])
        self.assertGreater(slots["end"][2],800)
        self.assertGreater(slots["end"][1]+slots["end"][3],530)
        boxes = {k:r for k,_,r in regions([["@Overview",1,0,98,8]]+rows,
                                          {"first","next","end"},(0,0,1000,600))}
        self.assertEqual(boxes["@Overview"][2],980)
        self.assertEqual(boxes["end"][2],slots["end"][2])
        self.assertLessEqual(boxes["@Overview"][3],boxes["first"][1])

    def test_canvas_rejects_unsafe_layout(self):
        d = self.spec["pages"][0]["design"]
        for bad, why in (([["t",0,0,101,10]],"inside"),([["@One",0,0,30,30]],"Missing"),
                         ([["t",0,0,55,55],["@Title",10,10,30,30]],"overlap"),
                         ([["t",0,0,55,55],["t",60,0,30,30]],"repeated")):
            d.update(canvas=bad)
            self.reject(why)

    def test_canvas_stage_caption_and_button_follow_author(self):
        from auto_design import build
        page = dict(pageWidth=1600, pageHeight=900, displayName="Infeed")
        design = dict(stages=[["unit","unit.png","Stage","Run"]], stageSignals={"unit":"running"},
                      actions=[["push","Run"]],canvas=[["unit",30,0,70,90],["push",0,0,28,10,"primary"]])
        controls = {v["id"]:v for v in build(dict(page=page,design=design),
                    lambda ref,feedback:dict(type="BOOL"),bottom=60)["widgets"]}
        self.assertLess(controls["push"]["x"],controls["unit"]["x"])
        self.assertEqual(controls["unit_lamp"]["type"],"bit_lamp")
        self.assertNotIn("footer",controls)
        design["canvas"][1][4]=3
        with self.assertRaisesRegex(ValueError,"enlarge"):
            build(dict(page=page,design=design),lambda ref,feedback:dict(type="BOOL"))

    def test_station_and_stage_artwork(self):
        from auto_design import build
        from picture_lookup import coordinated_choices
        choices = {"A":["a_tnv1.svg","machine_motor_a.png"],"B":["machine_fan_b.png"],"C":[]}
        self.assertEqual(coordinated_choices(choices)["A"][0],"machine_motor_a.png")
        self.assertEqual(coordinated_choices(choices)["C"],[])
        page = dict(pageWidth=1280, pageHeight=800, displayName="Line")
        def layout(**design):
            resolve = lambda ref, feedback: dict(type=ref, bitStart=-1)
            return {v["id"]:v for v in build(dict(page=page, design=design),resolve,bottom=60)["widgets"]}
        data = [["v","Speed","INT16"],["s","Ready","BOOL"]]
        a = layout(metrics=data)
        b = layout(metrics=data, station=["drive","machine_motor_a.png","Drive"])
        self.assertEqual(b, layout(metrics=data, station=[["drive","machine_motor_a.png","Drive"]]))
        self.assertEqual(a["v"]["props"]["readDevice"], b["v"]["props"]["readDevice"])
        self.assertLess(a["v_panel"]["x"], b["v_panel"]["x"])
        self.assertLessEqual(b["drive"]["x"]+b["drive"]["width"], b["s_panel"]["x"])
        with self.assertRaisesRegex(ValueError,"station"):
            layout(metrics=data, station=["drive","../other.png","Drive"])
        c = layout(stages=[["m","a_tnv1.svg","A","Motor"],["f","machine_fan_b.png","B","Fan"]])
        self.assertEqual(c["m"]["props"]["imageSource"],"a_tnv1.svg")
        self.assertEqual(c["m_mount"]["props"], c["f_mount"]["props"])

    def test_process_feedback_uses_only_declared_stage_and_boolean(self):
        from auto_design import build
        design = dict(stages=[["feed","feed.png","Feed","Filling"],["out","out.png","Outlet","Idle"]],
                      stageSignals={"feed":"running"})
        spec = dict(cycle={"localPoints":[["running","Run","BOOL"],["temp","T","INT16"]]},
                    pages=[dict(page=dict(ui_code="main", pageWidth=800, pageHeight=480, displayName="Plant"),
                                design=design)])
        def render():
            page = pb.resolve_local_points(spec)["pages"][0]
            def resolve(ref, *, feedback):
                self.assertTrue(feedback)
                return dict(type="BOOL" if ref[1] == "1001" else "INT16", address="0")
            return {w["id"]: w for w in build(page, resolve)["widgets"]}
        widgets = render()
        lamp = widgets["feed_lamp"]
        self.assertEqual(lamp["type"], "bit_lamp")
        self.assertEqual(lamp["props"]["readDevice"]["type"], "BOOL")
        self.assertLessEqual(lamp["x"]+lamp["width"], widgets["feed_note"]["x"])
        self.assertNotIn("out_lamp", widgets)
        self.assertEqual(design["stageSignals"], {"feed":"running"})
        for stage, field in [("bad","running"), ("feed","temp"), ("feed","missing")]:
            design["stageSignals"] = {stage:field}
            with self.assertRaisesRegex(ValueError, "stageSignals"):
                render()

    def test_process_checks_are_opt_in_and_fail_before_project_creation(self):
        from process_replay import replay
        spec = dict(cycle=dict(localPoints=[["x","Units","INT16"],["run","Run","BOOL"]],
                               actions={"begin":"guarded"}), sharedLua="""
            function initialize(s) s.x=0 s.run=false end
            function cmd_begin(s) s.run=true end
            function advance(s,dt) if s.run then s.x=s.x+math.floor(dt/3) end end""")
        steps = [[0,{"run":False}],["begin",{"run":True}],[6,{"x":2}],[0,{"x":0}]]
        path = self.dest.parent/"steps.json"
        path.write_text(json.dumps(steps), "utf-8")
        try:
            pb.lua_executable(None)
        except io.TaskError:
            self.skipTest("Lua host unavailable")
        self.assertEqual(replay(spec, path)["assertions"], 4)
        for extra, message in [([[1,{}],[2,{}]], "5, 6"), ([[2,{"x":1}]], "step 5"),
                               ([[1,{"run":0}]], "expected type"), ([["oops",{"x":1}]],"guarded")]:
            path.write_text(json.dumps(steps+extra), "utf-8")
            with self.assertRaisesRegex(ValueError, message):
                replay(spec, path)
        self.assertFalse(self.dest.exists())

    def test_long_stage_line_takes_full_width_unless_docked(self):
        from auto_design import build
        page = dict(pageWidth=1600, pageHeight=900, displayName="Line")
        design = dict(stages=[["unit"+str(i),"unit.png","Stage","State"] for i in range(5)],
                      metrics=[["rate","Actual","rate"]])
        def layout():
            return build(dict(page=page, design=design), None, bottom=60)
        full = layout()
        design["dock"] = "side"
        side = layout()
        def picture_width(delta):
            return next(w["width"] for w in delta["widgets"] if w["id"]=="unit0")
        self.assertGreater(picture_width(full), picture_width(side))
        self.assertLess(full["metrics"][0]["box"][3], side["metrics"][0]["box"][3])

    def test_stage_metrics_wrap_only_when_needed(self):
        from auto_design import build
        from page_compose import metrics
        stages = [["step"+str(i), "unit.png", "Step", "Info"] for i in range(3)]
        for dock, width, height, count, columns in (
                ("side", 1280, 800, 6, 1), ("side", 1280, 800, 8, 2),
                ("top", 800, 600, 8, 4), ("top", 1280, 800, 8, 8)):
            with self.subTest(dock=dock, width=width, count=count):
                items = [["m"+str(i), "Reading", ["0", "1001"]] for i in range(count)]
                page = dict(pageWidth=width, pageHeight=height, displayName="Line")
                design = dict(stages=stages, dock=dock, metrics=items)
                resolve = lambda ref: dict(type="INT16")
                grid, = build(dict(page=page, design=design), resolve, bottom=61)["metrics"]
                self.assertEqual(grid["columns"], columns)
                cards = [w for w in metrics(grid, resolve) if w["type"] == "rect"]
                self.assertEqual([c["id"] for c in cards], [item[0]+"_panel" for item in items])
                for i, c in enumerate(cards):
                    self.assertLessEqual(c["x"]+c["width"], width)
                    self.assertLessEqual(c["y"]+c["height"], height-61)
                    for prev in cards[:i]:
                        self.assertTrue(prev["x"]+prev["width"] <= c["x"] or
                                        prev["y"]+prev["height"] <= c["y"])

    def test_static_subjects_batch_across_pages(self):
        from picture_lookup import native_helper_path
        if not native_helper_path():
            self.skipTest("Requires installed system gallery for final project validation")
        images = {"Tank":"storage_feeding_air_receiver_tanka.png",
                  "Generator":"electrical_power_diesel_generator_seta.png"}
        explicit = "storage_feeding_air_receiver_tankb.png"
        design = self.unit_spec()
        design["units"][0][1] = {"subject": "Tank"}
        design["units"][1][1] = explicit
        self.spec["pages"][1]["design"]["stages"] = [
            ["first", {"subject":"Tank"}, "In", "Buffer"],
            ["second", {"subject":"Generator"}, "Out", "Drive"]]
        original = json.dumps(self.spec)
        rows = [dict(query=term, id=str(i), status="matched", items=[dict(
            aiSubject="设备 / "+term, shortFileName=images[term], complete=True, sourceLibrary="system",
            reviewRequired=False, presetReadRequired=False, isMultiState=False,
            fileCount=1, recommendedWidgetType="picture")]) for i, term in enumerate(["Tank","Generator"])]
        with patch("picture_lookup.Lookup._canonical_native", return_value=rows) as query:
            report = pb.create(self.spec, self.dest)
        self.assertEqual(query.call_count, 1)
        self.assertEqual([v["query"] for v in query.call_args.args[0]], ["Tank","Generator"])
        self.assertEqual(json.dumps(self.spec), original)
        self.assertEqual(report["resolvedPictures"], images)
        for page, other in [("home",explicit),("detail",images["Generator"])]:
            ws = pb.read(self.dest/("pages/"+page+".tui"))["widgets"]
            self.assertCountEqual([w["props"]["imageSource"] for w in ws if w["widgetType"]=="picture"],
                                  [images["Tank"], other])

    def test_stage_image_errors_precede_gallery_lookup(self):
        self.unit_spec()["units"][0][1] = {"subject": "Tank"}
        design = self.spec["pages"][1]["design"]
        design["stages"] = [["first", None, "In", "Buffer"], ["second", "", "Out", "Drive"]]
        with patch("picture_lookup.Lookup._canonical_native") as query:
            self.reject(r'detail\.first, detail\.second.*subject.*Do not use null')
            design["stages"][0] = []
            self.reject(r'detail: stages need.*subject')
            query.assert_not_called()

    def test_unverified_subject_preserves_empty_destination(self):
        row = self.unit_spec()["units"][0]
        with patch("picture_lookup.Lookup._canonical_native") as query:
            for value in [{}, {"subject":""}, {"subject":"Tank","value":30}]:
                row[1] = value
                self.reject("static picture subject")
            query.assert_not_called()
            row[1] = {"subject":"Tank"}
            hit = dict(aiSubject="Tank", shortFileName="tank.svg", complete=True, sourceLibrary="system",
                       reviewRequired=False, presetReadRequired=False, isMultiState=False,
                       fileCount=1, recommendedWidgetType="picture")
            result = dict(query="Tank", id="0", status="matched", items=[hit])
            for change in [dict(aiSubject="Tank Truck"),dict(reviewRequired=True),dict(isMultiState=True),
                           dict(fileCount=2),dict(stateGroup={"states":[0,1]}),dict(presetReadRequired=True),
                           dict(shortFileName="../tank.svg"),dict(sourceLibrary="user"),dict(complete=False)]:
                query.return_value = [dict(result, items=[dict(hit, **change)])]
                self.reject("No verified static image")
            query.return_value = [dict(result, status="needs-review")]
            self.reject("No verified static image")
            query.return_value = [dict(result, id="1")]
            self.reject("does not match request")
            query.side_effect = subprocess.TimeoutExpired("gallery", 10)
            self.reject("timed out")

    def pair_spec(self):
        self.spec.pop("points")
        self.spec["cycle"] = dict(localPoints=[["left", "Left active", "BOOL"],
            ["right", "Right active", "BOOL"], ["sum", "Sum", "UINT16"]],
            actions={"allOff":{"left":False, "right":False}})
        self.spec["sharedLua"] = ("function advance(s,dt) s.sum=s.sum end\n"
                                  "function cmd_goL(s) s.left=true end\n"
                                  "function cmd_goR(s) s.right=true end\n")
        self.spec["pages"][1]["design"]["metrics"][0][2] = "sum"
        design = dict(metrics=[["total","Sum","sum"]], actions=[["allOff","Stop both"]],
                      pairs=[["Left","left",["goL","On"],["haltL","Off"]],
                             ["Right","right",["goR","On"],["haltR","Off"]]])
        self.spec["pages"][0]["design"] = design
        return design

    def numeric_pairs(self):
        design = self.pair_spec()
        for i, row in enumerate(design["pairs"]):
            key = "qty"+str(i)
            self.spec["cycle"]["localPoints"].append([key,key,"UINT32"])
            row.append(key)
        return design

    def test_row_layout_preserves_buttons_counters_and_scripts(self):
        design = self.numeric_pairs()
        cards = self.dest.parent/"cards"
        pb.create(self.spec, cards, check_local=True)
        design["unitLayout"] = "rows"
        pb.create(self.spec, self.dest, check_local=True)
        def controls(root):
            return {w["widgetId"]:w for w in pb.read(root/"pages/home.tui")["widgets"]}
        old, new = controls(cards), controls(self.dest)
        self.assertEqual(set(old), set(new))
        self.assertEqual((cards/"pages/home.lua").read_bytes(),(self.dest/"pages/home.lua").read_bytes())
        self.assertEqual((cards/"device/local_hmi.json").read_bytes(),(self.dest/"device/local_hmi.json").read_bytes())
        self.assertEqual(new["goL"]["x"],new["goR"]["x"])
        self.assertLess(new["goL"]["y"],new["goR"]["y"])
        for key in ("left","right","qty0","qty1","total"):
            self.assertEqual(new[key]["props"]["readDevice"],old[key]["props"]["readDevice"])
        for key in ("goL","goR","haltL","haltR","allOff"):
            self.assertEqual(old[key]["props"],new[key]["props"])

    def test_row_layout_and_picture_validation(self):
        design = self.numeric_pairs()
        design["unitLayout"] = "invalid"
        self.reject("unitLayout")
        design["unitLayout"] = "rows"
        for source in (None, "../img.png", ["bad"], {"subject": ""}):
            design["pairPictures"] = {"left":source}
            self.reject("pairPictures|static picture subject")
        design["pairPictures"] = {"sum":"ok.svg"}
        self.reject("Unknown pairPictures")
        design["pairPictures"] = {"left":"ok.svg"}
        design["pairs"][0].pop()
        self.reject("numeric reading")

    def test_pair_pictures_follow_field_not_position(self):
        from picture_lookup import native_helper_path
        if not native_helper_path():
            self.skipTest("Requires installed system gallery")
        design = self.numeric_pairs()
        source = "storage_feeding_air_receiver_tanka.png"
        design.update(pairPictures={"left":{"subject":"Tank"}}, unitLayout="rows")
        design["pairs"].reverse()
        before = json.dumps(self.spec)
        with patch("picture_lookup.resolve_subjects", return_value={"Tank":source}) as resolve:
            pb.create(self.spec, self.dest, check_local=True)
        self.assertEqual(resolve.call_count, 1)
        self.assertEqual(json.dumps(self.spec), before)
        widgets = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        self.assertNotIn("unit_0_image",widgets)
        self.assertEqual(widgets["unit_1_image"]["props"]["imageSource"], source)
        self.assertGreater(widgets["unit_1_image"]["y"], widgets["goR"]["y"])

    def test_row_pairs_keep_both_readings_with_their_owner(self):
        design = self.numeric_pairs()
        design["unitLayout"] = "rows"
        for i, row in enumerate(design["pairs"]):
            self.spec["cycle"]["localPoints"].append(["time"+str(i),"Duration","UINT16"])
            row.append("time"+str(i))
        self.spec["cycle"]["localPoints"].append(["trip","Trip","BOOL"])
        design["metrics"] = [["alert","Trip","trip"]]
        del design["actions"]
        self.spec["cycle"]["actions"] = {}
        design["pairs"].reverse()
        before = json.dumps(self.spec)
        pb.create(self.spec, self.dest, check_local=True)
        self.assertEqual(before, json.dumps(self.spec))
        def widgets(root):
            return {v["widgetId"]: v for v in pb.read(root/"pages/home.tui")["widgets"]}
        ws = widgets(self.dest)
        self.assertLess(ws["alert"]["y"], ws["unit_0_panel"]["y"])
        self.assertEqual(ws["goR"]["x"], ws["haltR"]["x"])
        for i in range(2):
            panel = ws["unit_"+str(1-i)+"_panel"]
            for field in ("qty"+str(i), "time"+str(i)):
                self.assertEqual(ws[field]["widgetType"], "lcd")
                for pos, extent in (("x","width"), ("y","height")):
                    self.assertLessEqual(panel[pos], ws[field][pos])
                    self.assertLessEqual(ws[field][pos]+ws[field][extent], panel[pos]+panel[extent])
        design["section"] = "Shift A " + " extended heading"*3
        reference = self.dest.with_name("side")
        pb.create(self.spec, reference, check_local=True)
        side = widgets(reference)
        self.assertIn("section", side)
        self.assertGreaterEqual(side["time1"]["x"], side["unit_summary"]["x"])
        self.assertEqual(set(ws), set(side)-{"section"})
        for key in ("time0", "qty1", "time1", "left", "alert"):
            self.assertEqual(ws[key]["props"]["readDevice"], side[key]["props"]["readDevice"])
        self.assertEqual((self.dest/"pages/home.lua").read_bytes(), (reference/"pages/home.lua").read_bytes())

    def test_small_rows_do_not_lose_feedback_or_cover_the_section(self):
        from auto_design import build
        def resolve(ref, **kwargs):
            return dict(type=ref, bitStart=-1)
        data = dict(page=dict(pageWidth=800, pageHeight=480, displayName="机台操作"),
                    design=dict(unitLayout="rows", section="一号线", units=[], actions=[],
                                metrics=[["trip","当前异常","BOOL"],["lock","运行锁定","BOOL"]]))
        design = data["design"]
        for key in ("x", "y", "z"):
            design["metrics"].extend([[key,"运行","BOOL"],[key+"Q","件数","UINT32"],[key+"T","秒数","UINT16"]])
            design["actions"].extend([[key+"Go","启动"],[key+"Stop","暂停"]])
            design["units"].append([key,"unit.png",key+"Q",key,[key+"Go",key+"Stop"],key+"T"])
        widgets = build(data, resolve, bottom=56)["widgets"]
        controls = [v for v in widgets if v["type"] != "rect"]
        self.assertEqual(sum(v["type"]=="lcd" for v in controls), 6)
        self.assertEqual(sum(v["type"]=="bit_lamp" for v in controls), 5)
        for i, a in enumerate(controls):
            for b in controls[:i]:
                self.assertTrue(any(a[axis]+a[extent] <= b[axis] or b[axis]+b[extent] <= a[axis]
                                    for axis, extent in (("x","width"),("y","height"))), (a["id"], b["id"]))

    def test_row_secondary_is_explicit_and_unique(self):
        from auto_design import build
        def resolve(ref, **kwargs):
            return dict(type=ref, bitStart=-1)
        data = dict(page=dict(pageWidth=1366,pageHeight=768,displayName="Readings"),
                    design=dict(unitLayout="rows", units=[], metrics=[]))
        design = data["design"]
        for k in ("left", "right"):
            design["metrics"].extend([[k,k,"BOOL"], [k+"Qty","Qty","UINT32"], [k+"T","Time","UINT16"]])
            design["units"].append([k,"unit.png",k+"Qty",k,[],k+"T"])
        design["metrics"].reverse()
        ws = {w["id"]:w for w in build(data, resolve)["widgets"]}
        self.assertEqual(ws["leftT"]["y"], ws["leftQty"]["y"])
        self.assertGreater(ws["unit_0_image"]["width"], 300)
        for bad in ("rightT", "leftQty", "left", "unknown"):
            design["units"][0][-1] = bad
            with self.assertRaisesRegex(ValueError, "unused numeric ID"):
                build(data, resolve)

    def test_second_pair_reading_is_bound_once_in_summary(self):
        design = self.pair_spec()
        self.spec["size"] = [1366,768]
        for i, row in enumerate(design["pairs"]):
            for key in ("qty"+str(i), "time"+str(i)):
                caption = "Duration" if key.startswith("time") else key
                self.spec["cycle"]["localPoints"].append([key,caption,"UINT16"])
                row.append(key)
        original = json.loads(json.dumps(self.spec))
        pb.check_pair_readings(self.spec)
        pb.create(self.spec, self.dest, check_local=True)
        self.assertEqual(original, self.spec)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        addresses = set()
        for i in range(2):
            panel = ws["unit_"+str(i)+"_panel"]
            for key, box in (("qty"+str(i),panel),("time"+str(i),ws["unit_summary"])):
                self.assertEqual(ws[key]["widgetType"],"lcd")
                addresses.add(ws[key]["props"]["readDevice"]["address"])
                for axis, extent in (("x","width"),("y","height")):
                    self.assertGreaterEqual(ws[key][axis], box[axis])
                    self.assertLessEqual(ws[key][axis]+ws[key][extent], box[axis]+box[extent])
        self.assertEqual(len(addresses), 4)
        for i, name in enumerate(("Left", "Right")):
            self.assertEqual(ws[f"time{i}_caption"]["props"]["text"], name + " · Duration")
        design["metrics"].append(["duplicate","Extra","time1"])
        with self.assertRaisesRegex(ValueError,"duplicate=time1"):
            pb.check_pair_readings(self.spec)

    def test_invalid_second_pair_reading_rejected(self):
        design = self.pair_spec()
        design["pairs"][0].extend(["sum","left"])
        for key in ("sum","left","missing"):
            design["pairs"][0][-1] = key
            self.reject("distinct numeric")

    def test_pair_lamps_and_stops_remain_together(self):
        self.pair_spec()
        original = json.dumps(self.spec)
        self.spec["size"] = [800,480]
        report = pb.create(self.spec, self.dest, required_stops=["haltL=left","haltR=right"],
                           required_metrics=["home.left=1001","home.right=1002"],
                           check_local=True, receipt=True)
        self.assertEqual(report["individualStops"], {"haltL":"left","haltR":"right"})
        self.assertEqual(report["actionPages"], {"haltL":"home","haltR":"home"})
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        for i, ids in enumerate([("left","goL","haltL"), ("right","goR","haltR")]):
            box = ws[f"unit_{i}_panel"]
            for key in ids:
                for axis, extent in (("x","width"),("y","height")):
                    self.assertLessEqual(box[axis], ws[key][axis])
                    self.assertLessEqual(ws[key][axis]+ws[key][extent],box[axis]+box[extent])
            self.assertEqual(ws[ids[0]]["widgetType"], "bit_lamp")
        self.assertGreater(ws["allOff"]["x"], ws["haltR"]["x"])
        self.spec["size"] = [1280,800]
        self.assertEqual(json.dumps(self.spec), original)

    def test_pair_action_diagnostics_distinguish_automatic_from_explicit(self):
        self.pair_spec()
        actions = self.spec["cycle"]["actions"]
        actions.clear()
        actions["unknown"] = "guarded"
        with self.assertRaisesRegex(ValueError, "Missing rules: allOff[.] No matching button: unknown") as cm:
            pb.create(self.spec, self.dest)
        self.assertNotIn("goL", str(cm.exception))
        self.assertIn("non-pair", " ".join(pb._repair_hints(self.spec, cm.exception)))
        actions.update(goL="guarded", haltR={"right":False})
        self.reject("Pair owns these IDs: goL, haltR")

    def test_missing_pair_starts_reported_together(self):
        self.pair_spec()
        self.spec["sharedLua"] = "function advance(s,dt) s.sum=s.sum end"
        self.reject("cmd_goL, cmd_goR")

    def test_pair_assignment_conflicts_reported_in_one_pass(self):
        self.pair_spec()
        self.spec["sharedLua"] += ("function cmd_haltR(s) s.right=false end\n"
                                    "function cmd_allOff(s) s.left=false end\n"
                                    "function cmd_haltL(s) s.left=false end\n")
        self.reject("Remove cmd_allOff, cmd_haltL, cmd_haltR")

    def test_mixed_pair_repair_reports_both_bad_shapes(self):
        design = self.pair_spec()
        design["pairs"][0].pop()
        self.spec["cycle"]["actions"] = [["allOff","Stop both"]]
        hints = " ".join(pb._repair_hints(self.spec))
        self.assertIn("cycle", hints)
        self.assertIn("[stopID,title]", hints)
        self.spec["cycle"]["actions"] = {"x":["Title","guarded"],"y":["Y","guarded"]}
        self.assertIn("x, y", " ".join(pb._repair_hints(self.spec)))
        hints = pb._repair_hints(None, ValueError("Duplicate JSON key: actions"))
        self.assertIn("cycle.actions", hints[0])

    def test_pair_summary_fits_six_only_with_room(self):
        design = self.pair_spec()
        for i in range(5):
            field = "status"+str(i)
            self.spec["cycle"]["localPoints"].append([field,field,"BOOL"])
            design["metrics"].append([field,field,field])
        self.spec["size"] = [800,480]
        self.reject("Summary fits")
        self.spec["size"] = [1366,768]
        pb.create(self.spec, self.dest)
        widgets = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        for a, b in zip(["total","status0","status1","status2","status3","status4"],
                        ["status0","status1","status2","status3","status4","allOff"]):
            self.assertLessEqual(widgets[a]["y"]+widgets[a]["height"], widgets[b]["y"])

    def test_pair_local_readings_keep_feedback_and_button_ownership(self):
        design = self.pair_spec()
        self.spec["size"] = [1366,768]
        for index, row in enumerate(design["pairs"]):
            field = "count"+str(index)
            self.spec["cycle"]["localPoints"].append([field, "Count", "UINT32"])
            row.append(field)
        original = json.dumps(self.spec)
        pb.create(self.spec, self.dest, required_stops=["haltL=left","haltR=right"],
                  required_metrics=["home.count0=1004","home.count1=1005"], check_local=True)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        for i, key in enumerate(["count0","count1"]):
            self.assertEqual(ws[key]["widgetType"], "lcd")
            box = ws["unit_"+str(i)+"_panel"]
            for axis, extent in (("x","width"), ("y","height")):
                self.assertLessEqual(box[axis], ws[key][axis])
                self.assertLessEqual(ws[key][axis]+ws[key][extent], box[axis]+box[extent])
        self.assertEqual(json.dumps(self.spec), original)

    def test_pair_header_rebalances_before_shortening_lamp_caption(self):
        self.pair_spec()
        self.spec["size"] = [1024,768]
        rows = self.spec["cycle"]["localPoints"]
        rows[1][1] = "标准件线运行"
        rows.append(["count","累计件数","UINT32"])
        design = self.spec["pages"][0]["design"]
        design["pairs"][1][0] = "标准件线"
        design["pairs"][1].append("count")
        hint = pb._repair_hints(self.spec, ValueError("home: Shorten caption or enlarge region: right_caption"))
        self.assertIn("cycle.localPoints[1][1]", " ".join(hint))
        pb.create(self.spec, self.dest)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        self.assertEqual(ws["right_caption"]["props"]["text"], rows[1][1])
        self.assertGreaterEqual(ws["right_caption"]["props"]["textStyle"]["size"], 9)
        self.assertLessEqual(ws["unit_1_name"]["x"]+ws["unit_1_name"]["width"], ws["right"]["x"])

    def test_numeric_pair_headers_share_font_and_lamp_axes(self):
        design = self.pair_spec()
        self.spec["size"] = [1366,768]
        rows = self.spec["cycle"]["localPoints"]
        design["actions"].clear()
        self.spec["cycle"]["actions"].clear()
        rows[0][1], rows[1][1] = "一号运行", "第二单元运行"
        rows.append(["aux", "备用运行", "BOOL"])
        design["pairs"][0][0], design["pairs"][1][0] = "一号", "第二单元"
        design["pairs"].append(["备用","aux",["goAux","On"],["stopAux","Off"]])
        self.spec["sharedLua"] += "function cmd_goAux(s) s.aux=true end\n"
        for i, row in enumerate(design["pairs"]):
            row.append("out"+str(i))
            rows.append([row[-1], "累计", "UINT32"])
        pb.create(self.spec, self.dest)
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        sizes, offsets = set(), set()
        for i, row in enumerate(design["pairs"]):
            base = "unit_"+str(i)
            sizes.add(ws[base+"_name"]["props"]["textStyle"]["size"])
            offsets.add(ws[row[1]]["x"]-ws[base+"_panel"]["x"])
        self.assertEqual(len(sizes), 1)
        self.assertGreaterEqual(min(sizes), 15)
        self.assertEqual(len(offsets), 1)

    def test_opt_in_pair_reading_check_is_page_local(self):
        design = self.pair_spec()
        design["pairs"][0].append("sum")
        design["metrics"].append(["repeatLamp", "Left", "left"])
        with self.assertRaisesRegex(ValueError, "home.total=sum, home.repeatLamp=left"):
            pb.check_pair_readings(self.spec)
        # Existing layouts with intentional duplicates are still supported.
        self.spec["size"] = [1366,768]
        pb.create(self.spec, self.dest)
        design["metrics"].clear()
        self.spec["pages"][1]["design"]["metrics"].append(["otherLamp", "Left", "left"])
        pb.check_pair_readings(self.spec)

    def test_pair_numeric_reading_requires_unique_explicit_field(self):
        design = self.pair_spec()
        self.spec["cycle"]["localPoints"].append(["count", "Count", "UINT32"])
        design["pairs"][0].append("count")
        design["pairs"][1].append("count")
        for field in ("count","left","unknown"):
            design["pairs"][1][-1] = field
            self.reject("distinct numeric")
        self.assertFalse(self.dest.exists())

    def test_pair_rejects_shared_wrong_or_missing_stop(self):
        design = self.pair_spec()
        for target in ["allOff=left","haltL=right","missing=left"]:
            with self.assertRaisesRegex(ValueError, "individual stop"):
                pb.create(self.spec, self.dest, required_stops=[target])
            self.assertFalse(self.dest.exists())
        design["pairs"][1][1] = "left"
        self.reject("distinct running BOOL")
        design["pairs"][1][1] = "sum"
        self.reject("distinct running BOOL")
        design["pairs"][1][1] = "right"
        self.spec["cycle"]["actions"]["haltR"] = {"left":False}
        self.reject("Pair owns")
        self.assertFalse(self.dest.exists())

    def test_stop_contract_reports_shape_without_omitting_requirement(self):
        self.cycle_fixture()
        self.spec["cycle"]["actions"] = [{"halt":"Stop"}]
        with self.assertRaisesRegex(ValueError, 'Keep --require-stop.*"halt": .*"run": false'):
            pb.create(self.spec, self.dest, required_stops=["halt=run"])
        self.assertFalse(self.dest.exists())

    def test_reset_only_preserves_lock_until_declared_action(self):
        self.cycle_fixture()
        cycle = self.spec["cycle"]
        cycle["actions"]["halt"] = "guarded"
        cycle["resetOnly"] = {"run":"halt"}
        initial = self.spec["sharedLua"] + """
function initialize(s) s.run=false end
function cmd_halt(s)
  if s.n>2 then s.run=false end
end
-- s.run = false
local function same(s) return math.max(s.run,s.n) end
"""
        for expr in ("s.run=false", 's["run"]=false', "s.run = true and false",
                     "s.run,s.n=false,2", "s.n,s.run=2,false", "s[k]=false"):
            self.spec["sharedLua"] = initial.replace("s.run=true",expr)
            self.reject("resetOnly")
        self.spec["sharedLua"] = initial.replace("then s.run=false", "then s.run=true")
        self.reject("must clear")
        self.spec["sharedLua"] = initial
        self.assertTrue(pb.create(self.spec, self.dest)["success"])

    def test_reset_only_forbids_independent_bypass_and_unknown_ids(self):
        self.cycle_fixture()
        for field, key in (("n","go"),("run","halt"),("typo","go"),("run","go")):
            self.spec["cycle"]["resetOnly"] = {field:key}
            self.reject("resetOnly")

    def test_pair_strict_stop_never_accepts_integer_zero(self):
        self.cycle_fixture()
        self.spec["cycle"]["actions"]["halt"] = {"run":0}
        with self.assertRaisesRegex(ValueError, "individual stop"):
            pb.create(self.spec, self.dest, required_stops=["halt=run"])
        self.assertFalse(self.dest.exists())

    def test_units_preserve_ownership_and_ids(self):
        design = self.unit_spec()
        design["units"][0][0] = "一号设备 · 主机"
        self.spec["theme"] = "light"
        self.spec["size"] = [800,480]
        report = pb.create(self.spec, self.dest, required_actions=["arm","stop","reset"])
        self.assertEqual(report["actionPages"], {k:"home" for k in ("arm","stop","reset")})
        ws = {w["widgetId"]:w for w in pb.read(self.dest/"pages/home.tui")["widgets"]}
        for owner, ids in [("unit_0_panel", ("a","rA","arm")), ("unit_1_panel", ("b","rB","stop")),
                           ("unit_summary", ("sum","reset"))]:
            region = ws[owner]
            for key in ids:
                for pos, extent in (("x","width"), ("y","height")):
                    self.assertLessEqual(region[pos], ws[key][pos])
                    self.assertLessEqual(ws[key][pos]+ws[key][extent], region[pos]+region[extent])
        self.assertEqual(ws["rB"]["props"]["readDevice"]["address"], "1")
        self.assertEqual(ws["a"]["props"]["readDevice"]["address"], "1")
        self.assertEqual(ws["b"]["props"]["readDevice"]["address"], "3")

    def test_three_and_four_units_have_disjoint_controls(self):
        from auto_design import build
        def resolve(ref, **_):
            return dict(type="BOOL" if ref[1].startswith("r") else "UINT32", bitStart=-1)
        for count, width, height in ((3,1280,800), (4,1280,1024), (4,1920,1080)):
            names = "abcd"[:count]
            d = dict(metrics=[[k+i,k+i,["0",k+i]] for i in names for k in ("v","r")],
                     units=[[i, "device.png", "v"+i,"r"+i,["b"+i]] for i in names],
                     actions=[["b"+i, "Hold"] for i in names])
            page = dict(displayName="Fleet", pageWidth=width, pageHeight=height)
            ws = build(dict(page=page, design=d), resolve, bottom=60)["widgets"]
            visible = [w for w in ws if w["type"] != "rect"]
            for i, w in enumerate(visible):
                self.assertLessEqual(w["y"]+w["height"], height-60)
                for other in visible[:i]:
                    self.assertTrue(any(a[pos]+a[dim] <= b[pos] for a,b in ((w,other),(other,w))
                                        for pos,dim in (("x","width"),("y","height"))),
                                    (w["id"], other["id"]))

    def test_units_cannot_route_to_unrelated_widgets(self):
        units = self.unit_spec()["units"]
        units[1][-1] = ["arm"]
        self.reject("reused unit action")
        units[1][-1] = ["stop"]
        units[1][1] = "../outside.svg"
        self.reject("gallery filename")
        units[1][1] = None
        units[1][3] = "rA"
        self.reject("unused BOOL")
        units[1][3] = "sum"
        self.reject("unused BOOL")

    def test_share_bars_follow_all_five_native_sectors(self):
        self.spec["points"][1][-1] = 5
        self.spec["points"][0][2:] = ["UINT32",12]
        for item, theme in zip(self.spec["pages"], ("dark","light")):
            item["design"].update(theme=theme, shareTotal="t",
                share=[[str(i),["0",str(2001+i)]] for i in range(5)])
        pb.create(self.spec, self.dest)
        for page, style, palette in [
            ("home",22,"#5B9BD5 #ED7D31 #70AD47 #A5A5A5 #FFC000"),
            ("detail",25,"#0072C6 #FF8057 #3CB371 #A300C0 #A5A5A5")]:
            ws = {w["widgetId"]:w["props"] for w in pb.read(self.dest/("pages/"+page+".tui"))["widgets"]}
            self.assertEqual(ws["share_chart"]["themeStyle"],style)
            self.assertEqual([ws["share_bar"+str(i)]["fillColor"] for i in range(5)],palette.split())

    def test_share_total_rejects_conflicting_targets(self):
        d = self.spec["pages"][0]["design"]
        d.update(share=[["A",["0","2001"]],["B",["0","2002"]]], shareTotal="other")
        self.reject("single total metric")
        d["shareTotal"]="t"
        d["metrics"][0][-1]=["0","2001"]
        self.reject("independent sum")

    def test_share_total_consistency_and_integer_progress(self):
        d = self.spec["pages"][0]["design"]
        d.update(share=[["A",["0","2001"]],["B",["0","2002"]]], shareTotal="t")
        self.spec["points"][0][2:]=["UINT32",5]
        result = pb.create(self.spec, self.dest)
        if result["luaSyntax"] == "unavailable":
            self.skipTest("Requires packaged Lua 5.1")
        page = pb.read(self.dest/"pages/home.tui")
        script = base64.b64decode(page["lifecycle"]["userTimerScriptBase64"]).decode()
        harness = """
local rows, labels, shown, calls = {}, {}, {}, 0
ui={read=function(self,d,s,a) return rows[a] end, setProp=function() return true end,
    show=function(self,id) shown[id]=true end, hide=function(self,id) shown[id]=false end,
    set=function(self,id,value)
      if id:find("share_bar") then assert(value==math.floor(value)) end
      labels[id]=value
    end}
function CLuaChartUtil()
  return {setWnd=function() return true end,redraw=function() end,
          setOption=function() calls=calls+1;return true end}
end
local function tick()
""" + script + """
end
rows={["1"]="18",["3"]="24",["5"]="42"}; tick()
assert(labels.share_bar0==429 and labels.share_bar1==571 and labels.share_total=="分项占比")
rows["5"]="41";tick();assert(labels.share_total=="分项与总量不符" and calls==1)
rows["5"]="";tick();assert(labels.share_total=="总量不可用" and calls==1)
rows["1"]="";tick();assert(not shown.share_bar0 and not shown.share_bar1 and not shown.share_chart)
rows["1"]="0";rows["3"]="0";rows["5"]="0";tick();assert(labels.share_total=="暂无样本")
rows["5"]="1";tick();assert(labels.share_total=="分项与总量不符")
rows["1"]="4000000000";rows["5"]="4000000001";tick();assert(labels.share_total=="分项与总量不符")
"""
        proc = subprocess.run([pb.lua_executable(None), "-"], input=harness.encode(), timeout=10, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_share_uses_independent_direct_sources(self):
        for ref in (["0","2001"], ["0","3001"], ["0","9999"]):
            self.spec["pages"][0]["design"] = dict(share=[["A",["0","2001"]],["B",ref]])
            self.reject("home:")

    def test_local_share_lcd_sample_precedes_chart_and_never_writes_points(self):
        from auto_design import share_script
        if not pb.lua_executable(None):
            self.skipTest("Requires packaged Lua 5.1")
        def binding(addr):
            return dict(deviceId="0", segment="LW", address=addr, type="UINT16")
        args = ([["A","1"], ["B","2"]], binding, dict(x=0,y=0,width=400,height=400))
        lcds = [("count",binding("1")), ("left",binding("2")), ("other",binding("3"))]
        script = share_script(*args, cycle_lcds=lcds)
        self.assertNotIn("tostring(values[1])", share_script(*args))
        harness = """
local a, b, n, drawn, display, rebound = 0, 12, 0, 0, {}, false
ui = {read=function(self,d,s,addr) if addr=="1" then return a else return b end end,
      getProp=function(self,id,prop)
        assert(prop=="readDevice")
        local addr = id=="count" and (rebound and "7" or "1") or "2"
        return '{"address":"'..addr..'","deviceId":"0","segment":"LW","type":"UINT16"}'
      end,
      show=function() end, hide=function() end, setProp=function() end,
      set=function(self,id,v)
        assert(id~="other")
        if id=="count" or id=="left" then n=n+1;display[id]=tonumber(v) end
      end}
function CLuaChartUtil()
  return {setWnd=function() return true end, setOption=function() return true end,
          redraw=function()
            assert(display.count==(rebound and 12 or a) and display.left==b)
            drawn=drawn+1
          end}
end
local function tick()
""" + script + """
end
tick();tick();assert(n==2 and drawn==1)
a,b=1,11;tick();assert(n==4 and drawn==2)
a=nil;tick();assert(n==4 and drawn==2)
a,b=12,0;tick();assert(n==6 and drawn==3)
rebound=true;a,b=4,8;tick();assert(n==7 and drawn==4)
"""
        subprocess.run([pb.lua_executable(None), "-"], input=harness.encode("utf8"),
                       capture_output=True, timeout=20, check=True)

    def test_local_timer_chart_reads_derived_points_once_after_settlement(self):
        from auto_design import share_script
        try:
            host = pb.lua_executable(None)
        except io.TaskError:
            self.skipTest("Requires packaged Lua 5.1")
        def bind(addr):
            return dict(deviceId="0", segment="LW", address=addr, type="REAL32")
        script = share_script([["A","0"], ["B","2"]], bind, dict(x=0,y=0,width=400,height=400),
                              local_timer=True, cycle_lcds=[("raw",bind("0")), ("pct",bind("4")),
                              ("rebound",bind("4")), ("remote",dict(bind("6"),deviceId="1"))])
        harness = """
local a,reads,drawn=2,0,0
local display={}
ui={read=function(_,device,segment,addr)
  assert(device=="0")
  reads=reads+1
  return ({["0"]=a,["2"]=8,["4"]=a/(a+8)*100})[addr]
end, getProp=function(_,id)
  local addr=({raw="0",pct="4",rebound="8"})[id]
  return '{"address":"'..addr..'","deviceId":"0","segment":"LW","type":"REAL32"}'
end, set=function(_,id,v)
  assert(id~="remote" and id~="rebound")
  display[id]=tonumber(v)
end, setProp=function() end,show=function() end,hide=function() end}
function CLuaChartUtil()
  return {setWnd=function() return true end,setOption=function() return true end,redraw=function()
    assert(display.raw==a and display.pct==a/(a+8)*100)
    drawn=drawn+1
  end}
end
local function tick()
""" + script + """
end
tick();assert(reads==3 and drawn==1)
tick();assert(reads==5 and drawn==1)
a=8;tick();assert(reads==8 and drawn==2)
"""
        subprocess.run([host,"-"], input=harness.encode(), check=True, timeout=10)

    def test_local_total_is_measured_before_redraw_and_respects_rebinding(self):
        from auto_design import share_script
        if not pb.lua_executable(None):
            self.skipTest("Requires packaged Lua 5.1")
        def binding(addr):
            return dict(deviceId="0", segment="LW", address=addr, type="UINT32")
        args = ([["One","1"], ["Two","3"]], binding, dict(x=0,y=0,width=450,height=440), "5")
        self.assertNotIn("ui:getProp", share_script(*args))
        script = share_script(*args, cycle_lcds=[("actual",binding("5"))])
        harness = """
local values, screen, note, draws, addr = {["1"]=6,["3"]=4,["5"]=10},9,nil,0,"5"
ui = {read=function(self,d,s,a) return values[a] end,
      getProp=function(self,id,p)
        assert(id=="actual" and p=="readDevice")
        return '{"address":"'..addr..'","deviceId":"0","segment":"LW","type":"UINT32"}'
      end,
      show=function() end, hide=function() end, setProp=function() end,
      set=function(self,id,v)
        if id=="actual" then screen=assert(tonumber(v)) end
        if id=="share_total" then note=v end
      end}
function CLuaChartUtil()
  return {setWnd=function() return true end, setOption=function() return true end,
          redraw=function()
            draws=draws+1
            if addr=="5" and values["5"] then assert(screen==values["5"]) end
          end}
end
local function tick()
""" + script + """
end
tick();tick();assert(screen==10 and draws==1)
values["1"]=7;values["5"]=21;tick();assert(screen==21 and note=="分项与总量不符")
values["1"]=8;values["5"]=nil;tick();assert(screen==21 and note=="总量不可用")
values["1"]=9;values["5"]=13;addr="9";screen=30;tick();assert(screen==30 and draws==4)
"""
        subprocess.run([pb.lua_executable(None), "-"], input=harness.encode("utf8"),
                       capture_output=True, timeout=20, check=True)

    def test_share_updates_once_and_hides_invalid_or_empty_samples(self):
        self.spec["pages"][0]["design"] = dict(share=[['A"1',["0","2001"]],["B",["0","2002"]]])
        result = pb.create(self.spec, self.dest)
        page = pb.read(self.dest/"pages/home.tui")
        chart = next(w for w in page["widgets"] if w["widgetId"]=="share_chart")
        self.assertEqual(chart["props"]["bcg.commandKey"],"pie-chart")
        self.assertEqual(chart["props"]["value"],[])
        if result["luaSyntax"] == "unavailable":
            self.skipTest("Requires packaged Lua 5.1")
        script = base64.b64decode(page["lifecycle"]["userTimerScriptBase64"]).decode("utf8")
        # Only run this controlled test fixture, never a project supplied by a user.
        harness = """
local rows,visible,last,calls,fail = {},false,"",0,false
local shown,caption,ink,position=false,"","",""
local size,bounds
ui = {read=function(self,d,s,a,t,n) assert(rows[a]~="fail");return rows[a] end,
      show=function(self,id) if id=="share_chart" then visible=true elseif id=="share_slice0" then shown=true end end,
      hide=function(self,id) if id=="share_chart" then visible=false elseif id=="share_slice0" then shown=false end end,
      setProp=function(self,id,key,value)
        if id=="share_slice0" then
          if key=="textColor" then ink=value elseif key=="x,y" then position=value
          elseif key=="f_size" then size=value elseif key=="width,height" then bounds=value end
        end
        return 1
      end,
      set=function(self,id,value) if id=="share_slice0" then caption=value end end}
function CLuaChartUtil()
  return {setWnd=function() return true end, redraw=function() end,
          setOption=function(self,key,v) last=v;calls=calls+1;return not fail end}
end
local function tick()
""" + script + """
end
rows={["1"]="0",["3"]="0"};tick();tick()
assert(not visible and shown and caption:find("分项合计为零") and ink=="#F2F8FF")
assert(size=="22" and bounds=="200,84")
local center=position
rows["1"]="3";rows["3"]="1";tick();tick();assert(visible and calls==1)
assert(ink=="#061322" and position~=center and not caption:find("暂无占比"))
rows["3"]="";tick();assert(not visible)
assert(shown and caption:find("分项读数无效") and position==center)
rows["3"]="-1";tick();assert(not visible)
rows["3"]="1";tick();assert(visible)
rows["1"]="fail";tick();assert(not visible)
rows["1"]="1e308";rows["3"]="1e308";tick();assert(not visible)
rows["1"]="3"
rows["3"]="1";fail=true;tick();assert(not visible)
assert(shown and caption:find("正在重试"))
fail=false;tick();assert(visible and calls==4)
assert(ink=="#061322" and not caption:find("正在重试"))
assert(size=="14" and bounds=="104,40")
io.write(last)
rows["1"]="0";rows["3"]="0";tick();assert(shown)
rows["1"]="1";rows["3"]="999";tick()
assert(visible and not shown and size=="14" and bounds=="104,40")
"""
        output = subprocess.run([pb.lua_executable(None), "-"], input=harness.encode("utf8"),
                                capture_output=True, timeout=20, check=True)
        self.assertEqual(json.loads(output.stdout), [{"x":'A"1',"y":3},{"x":"B","y":1}])

    def test_reports_all_action_metric_conflicts(self):
        design = self.spec["pages"][0]["design"]
        design["metrics"].append(["flag","State",["0","3001"]])
        design["actions"] = [["t","Start"],["flag","Ack"]]
        self.reject("duplicate IDs flag, t")

    def test_failed_syntax_never_publishes(self):
        self.spec["sharedLua"] = "function unclosed("
        with patch.object(pb, "check_lua", side_effect=ValueError("bad syntax")):
            self.reject("bad syntax")

    def test_batch_isolated_compilation(self):
        if pb.check_lua({"error('must not run')":"safe"}) == "unavailable":
            self.skipTest("Requires the packaged Lua host")
        self.spec["pages"][0]["lua"] = "return 3"
        self.spec["pages"][1]["lua"] = "-- second page\nif then"
        self.reject("detail.lua:2")
        with self.assertRaisesRegex(ValueError, "source text"):
            pb.check_lua({"\x1bLua":"binary"})
        self.assertEqual(pb.check_lua({b"": "empty", b"\xef\xbb\xbf": "bom"}), "passed")
        with self.assertRaisesRegex(ValueError, "late.lua:1"):
            pb.check_lua({b"": "empty", b"--"+b"x"*270000: "large", b"function missing(": "late.lua"})

    def test_small_panel_mixed_feedback_and_alarm_ack(self):
        self.spec["size"] = [800, 480]
        self.spec["points"].append([3002,"Alarm","BOOL",1,2])
        design = self.spec["pages"][0]["design"]
        design["metrics"].extend([["run","Run",["0","3001"]],["ack","Ack",["0","3003"]]])
        design["monitor"] = dict(feedback=["0","3001"], alarm=["0","3002"], ack=["0","3003"],
                                 on="On", off="Off", fault="Alarm", unknown="?", acknowledged="Seen")
        pb.create(self.spec, self.dest)
        page = pb.read(self.dest/"pages/home.tui")
        widgets = {w["widgetId"]:w for w in page["widgets"]}
        self.assertEqual(widgets["run"]["widgetType"], "bit_lamp")
        self.assertEqual(widgets["t"]["widgetType"], "lcd")
        self.assertEqual(widgets["run_panel"]["y"], widgets["ack_panel"]["y"])
        self.assertEqual(page["pageHeight"],480)
        if pb.lua_executable(None):
            script = base64.b64decode(page["lifecycle"]["userTimerScriptBase64"]).decode("utf8")
            harness = """
local rows, last = {}, ""
ui = {read=function(self,d,s,a) assert(rows[a]~="fail");return rows[a] end,
      set=function(self,id,v) if id=="state_label" then last=v end end,
      setProp=function() return 1 end}
local function tick()
""" + script + """
end
rows={["0"]=true,["1"]=false};tick();assert(last=="On")
rows["1"]="fail";tick();assert(last=="?")
rows["0"]="fail";rows["1"]=true;rows["2"]="fail";tick();assert(last=="Alarm")
rows["2"]="1";tick();assert(last=="Seen")
rows["0"]=false;rows["1"]=false;tick();assert(last=="Off")
"""
            proc = subprocess.run([pb.lua_executable(None), "-"], input=harness.encode("utf8"),
                                  capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_only_sealed_lua_and_original_spec_can_resume(self):
        root = self.dest.parent
        spec = root/"spec.json"
        pb.write_json(spec, self.spec)
        folder = root/"parts"
        arg = SimpleNamespace(folder=folder, source=[spec], init=["core.lua","events.lua"],
                              seal=None, sha256=None, check_lua=False)
        self.assertEqual(draft_parts.checkpoint(arg)["next"], "core.lua")
        arg.init = None
        (folder/"core.lua").write_text("local state=0", "utf8")
        arg.sha256 = draft_parts.checkpoint(arg)["sha256"]
        arg.seal = "core.lua"
        self.assertEqual(draft_parts.checkpoint(arg)["next"], "events.lua")
        with self.assertRaisesRegex(ValueError, "missing.*events.lua"):
            pb.input_spec(spec, shared_draft=folder)
        events = folder/"events.lua"
        events.write_text("function ready(", "utf8")
        with self.assertRaisesRegex(ValueError, "review.*events.lua"):
            pb.input_spec(spec, shared_draft=folder)
        arg.seal, arg.sha256, arg.check_lua = "events.lua", io.sha(events.read_bytes()), True
        with self.assertRaises(ValueError):
            draft_parts.checkpoint(arg)
        events.write_text("function ready() return state end", "utf8")
        arg.sha256, arg.check_lua = io.sha(events.read_bytes()), False
        self.assertEqual(draft_parts.checkpoint(arg)["state"], "drafts_sealed")
        result = pb.input_spec(spec, shared_draft=folder)
        self.assertEqual(result["sharedLua"], "local state=0\nfunction ready() return state end")
        pb.create(result, self.dest)
        pb.write_json(spec, dict(self.spec, theme="light"))
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            pb.input_spec(spec, shared_draft=folder)
        pb.write_json(spec, self.spec)
        events.write_text("return false", "utf8")
        with self.assertRaisesRegex(ValueError, "Changed checkpoint"):
            pb.input_spec(spec, shared_draft=folder)

    def shared_fixture(self):
        root = self.dest.parent
        self.spec["pages"][0]["lua"] = "function localAction() return true end"
        spec, old, new = (root/n for n in ("spec.json", "before.lua", "after.lua"))
        old.write_bytes(b"local shared=1\n")
        new.write_bytes(b"local shared=2\n")
        pb.write_json(spec, self.spec)
        pb.create(pb.input_spec(spec, old), self.dest)
        self.plan = root/"plan.json"
        self.inputs = self.dest, spec, old, new, self.plan
        self.args = SimpleNamespace(project=self.dest, command="apply", changes_file=self.plan,
                                    receipt=root/"receipt.json")
        return self.dest/"pages/home.lua"

    def test_recovery_journal_stays_byte_compatible(self):
        import hashlib
        from file_recovery import _journal_chunks
        for n in (1, 32, 33, 256):
            journal = dict(kind="hmi-file-journal-v1", receipt="目录/记录.json", files=[
                dict(original=None if not i else "QkM=", path=f"pages/p{i}.lua", mode=420)
                for i in range(n)])
            expected = json.dumps(journal, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            digest = hashlib.sha256()
            self.assertEqual(b"".join(_journal_chunks(journal, io, digest)), expected)
            self.assertEqual(digest.hexdigest(), io.sha(expected))
        with patch.object(io, "MAX_BYTES", 64):
            with self.assertRaises(io.TaskError):
                io._publish_chunks(self.dest, _journal_chunks(journal, io, hashlib.sha256()))
        self.assertEqual(list(self.dest.parent.iterdir()), [])

    def test_large_shared_round_scope_resume_and_undo(self):
        self.spec["navigation"] = False
        self.spec["pages"].extend(dict(page=dict(ui_code=f"u{i}", displayName=f"Unit {i}"),
                                       design=dict(metrics=[["t","T",["0","1001"]]])) for i in range(32))
        script = self.shared_fixture()
        script.write_bytes(b"\xef\xbb\xbf"+script.read_bytes().replace(b"true", b"false"))
        current = script.with_name("u1.lua")
        current.write_bytes(b"local shared=2\n")
        source = lambda: {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}
        before = source()
        result = shared_lua_plan.prepare(*self.inputs)
        self.assertEqual(result["alreadyCurrent"], ["u1"])
        plan = pb.read(self.plan)
        edit = plan["sharedLuaPrefix"]
        self.assertEqual(len(plan["files"]), 33)
        status = lambda: shared_lua_plan.prepare(*self.inputs, status_receipt=self.args.receipt)
        checked = status()
        self.assertEqual(checked["state"], "planned")
        self.assertTrue(checked["checkpointVerified"])
        self.assertFalse(checked["planWritten"])
        self.assertEqual(self.plan.read_bytes().count(b"local shared=2"), 1)
        raw = self.plan.read_bytes()
        for invalid in [dict(plan, revision=None),dict(plan, pointRelink=True),
                        dict(plan, sharedLuaPrefix=dict(edit, newText="")),
                        dict(plan, files=[dict(item, changes=[edit]) for item in plan["files"]]),
                        dict(plan, files=[dict(item, path="pages/home.tui") for item in plan["files"]]),
                        {k:v for k,v in plan.items() if k!="sharedLuaPrefix"}]:
            pb.write_json(self.plan, invalid)
            with self.assertRaises(ValueError):
                file_round.edit_round(self.args, pb.hmi.check)
        self.assertEqual(before, source())
        self.assertFalse(self.args.receipt.exists())
        self.plan.write_bytes(raw)
        replace = io.os.replace
        interrupted = []
        def interrupt(src, dst):
            if not interrupted and Path(dst) == script.with_name("u20.lua"):
                interrupted.append(dst)
                raise OSError("injected mid-family interruption")
            return replace(src, dst)
        with patch.object(io.os, "replace", side_effect=interrupt):
            with self.assertRaisesRegex(ValueError, "prior writes restored"):
                file_round.edit_round(self.args, pb.hmi.check)
        self.assertTrue(interrupted)
        self.assertEqual(before, source())
        self.assertFalse(self.args.receipt.exists())
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(script.read_bytes(), before[script].replace(b"shared=1", b"shared=2"))
        already = shared_lua_plan.prepare(*self.inputs)
        self.assertEqual(already["state"], "already_current")
        self.assertFalse(already["planWritten"])
        self.assertFalse(already["checkpointVerified"])
        self.assertEqual(shared_lua_plan.prepare(*self.inputs, status_receipt=self.args.receipt)["state"], "applied")
        self.args.command = "undo"
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(before, source())

    def test_shared_update_preserves_manual_edits_and_undo(self):
        script = self.shared_fixture()
        script.write_bytes(b"\xef\xbb\xbf"+script.read_bytes().replace(b"true", b"false"))
        page = script.with_suffix(".tui")
        ui = pb.read(page)
        ui["displayName"] = "Operator"
        pb.write_json(page, ui)
        originals = {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}
        self.assertEqual(shared_lua_plan.prepare(*self.inputs)["state"], "prepared")
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(script.read_bytes(), originals[script].replace(b"shared=1", b"shared=2"))
        self.assertEqual(page.read_bytes(), originals[page])
        already = shared_lua_plan.prepare(*self.inputs)
        self.assertEqual(already["state"], "already_current")
        self.assertFalse(already["planWritten"])
        self.assertFalse(already["checkpointVerified"])
        self.assertEqual(shared_lua_plan.prepare(*self.inputs, status_receipt=self.args.receipt)["state"], "applied")
        self.args.command = "undo"
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(originals, {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()})

    def test_function_round_preserves_manual_code_and_verified_undo(self):
        from lua_function import locate, validate
        old = "local function rate(n) if n > 0 then return n end return 0 end"
        new = old.replace("return n", "return n*2")
        note = "--[=[function rate(n) end]=]\nlocal label='function rate'\n"
        for other in (new+"\nrun()", new.replace("local ", ""), new.replace("(n)", "(v)")):
            with self.assertRaises(ValueError):
                validate("rate", old, other)
        for other in (old+"\n"+old, "if true then\n"+old+"\nend", old+"\nrate = nil"):
            with self.assertRaises(ValueError):
                locate(other, "rate")
        script = self.shared_fixture()
        _, spec, before, after, plan = self.inputs
        before.write_text(note+old+"\n", "utf8")
        after.write_text(new+"\n", "utf8")
        script.write_bytes(("\ufeff"+note+old+"\n-- local suffix\n").replace("\n","\r\n").encode())
        detail = script.with_name("detail.lua")
        detail.write_bytes((note.replace("label", "custom")+old+"\n").encode())
        originals = {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}
        self.assertTrue(shared_lua_plan.prepare(*self.inputs, function="rate")["planWritten"])
        status = lambda: shared_lua_plan.prepare(*self.inputs, status_receipt=self.args.receipt)
        self.assertEqual(status()["state"], "planned")
        self.assertEqual(plan.read_bytes().count(b"return n*2"), 1)
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(status()["state"], "applied")
        for path, data in originals.items():
            self.assertEqual(path.read_bytes(), data.replace(old.encode(),new.encode()))
        self.args.command = "undo"
        self.assertTrue(file_round.edit_round(self.args, pb.hmi.check)["success"])
        self.assertEqual(status()["state"], "undone")
        self.assertEqual(originals, {p:p.read_bytes() for p in self.dest.rglob("*") if p.is_file()})

    def test_function_override_blocks_whole_round(self):
        script = self.shared_fixture()
        _, spec, before, after, plan = self.inputs
        old = b"function rate() return 10 end\n"
        before.write_bytes(old)
        after.write_bytes(old.replace(b"10",b"20"))
        script.write_bytes(old)
        script.with_name("detail.lua").write_bytes(old.replace(b"10",b"99"))
        result = shared_lua_plan.prepare(*self.inputs, function="rate")
        self.assertEqual(result["conflicts"], ["detail"])
        self.assertFalse(plan.exists())
        self.assertEqual(script.read_bytes(), old)

    def test_shared_override_blocks_whole_round(self):
        script = self.shared_fixture()
        script.write_bytes(b"local shared=99\n")
        result = shared_lua_plan.prepare(*self.inputs)
        self.assertEqual(result["conflicts"], ["home"])
        self.assertFalse(self.plan.exists())
        self.assertEqual(script.read_bytes(), b"local shared=99\n")

    def test_shared_plan_rejects_stale_revision(self):
        script = self.shared_fixture()
        before = script.read_bytes()
        shared_lua_plan.prepare(*self.inputs)
        page = script.with_suffix(".tui")
        page.write_bytes(page.read_bytes()+b"\n")
        with self.assertRaises(ValueError):
            file_round.edit_round(self.args, pb.hmi.check)
        self.assertEqual(script.read_bytes(), before)
        self.assertFalse(self.args.receipt.exists())

    def test_no_overwrite(self):
        self.dest.mkdir()
        other = self.dest/"manual.lua"
        other.write_bytes(b"-- retained")
        with self.assertRaises(ValueError):
            pb.create(self.spec, self.dest)
        self.assertEqual(other.read_bytes(), b"-- retained")
        self.assertEqual(list(self.dest.iterdir()), [other])

    def test_no_overlapping_nav(self):
        self.spec["pages"][1] = dict(page=dict(ui_code="detail", displayName="Details"),
                                     widgets=[dict(type="button", id="near", y=735, height=40)])
        self.reject("Navigation overlaps")


if __name__ == "__main__":
    unittest.main()
