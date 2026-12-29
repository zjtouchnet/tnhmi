"""Exercise the opt-in local group on emitted Lua, including cross-page events."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_builder as pb


class LocalInterlockTests(unittest.TestCase):
    def test_gallery_hint_uses_pair_slots_without_changing_business_rules(self):
        design = self.spec["pages"][0]["design"]
        design["pairPictures"] = {"a": {"subject": "Unit"}, "b": "ok.png"}
        error = ValueError("No verified static image. Review subject")
        hints = pb._repair_hints(self.spec, error)
        self.assertEqual(len(hints), 1)
        self.assertIn("pages[0].design.pairPictures[a]", hints[0])
        for wrong in ("[b]", "row[1]", "Interlock", "null"):
            self.assertNotIn(wrong, hints[0])
        self.spec["pages"][1]["design"]["stages"] = [["a", {"subject": "Unit"}]]
        self.assertIn("row[1]", pb._repair_hints(self.spec, error)[1])
        with self.assertRaises(ValueError) as caught:
            pb.check_pair_pictures(self.spec)
        self.assertIn("--require-pair-pictures", pb._repair_hints(self.spec, caught.exception)[0])

    def test_missing_pictures_also_reports_invalid_share_summary(self):
        self.spec["pages"].append(dict(design=dict(shareTotal="total", share=[["A","a"], ["B","b"]],
            metrics=[["total","Total","sum"], ["part","Part %","count"]])))
        with self.assertRaises(ValueError) as caught:
            pb.check_pair_pictures(self.spec)
        hints = pb._repair_hints(self.spec, caught.exception)
        self.assertIn("--require-pair-pictures", hints[0])
        self.assertIn("pages[2].design.metrics", hints[1])
        self.assertNotIn("Interlock", " ".join(hints))

    def test_lua_syntax_hint_points_to_source_not_comments_or_urls(self):
        err = ValueError("Lua syntax check failed at production.lua:28")
        self.spec["sharedLua"] = 'local s = "a//b" -- comment //'
        self.assertNotIn("math.floor", pb._repair_hints(self.spec, err)[0])
        self.spec["sharedLua"] += "\nlocal x = 7 // 3\nlocal y = 9//5"
        hints = pb._repair_hints(self.spec, err)
        self.assertIn("lines 2, 3", hints[0])
        self.assertIn("math.floor", hints[0])
        self.assertNotIn("Interlock", " ".join(hints))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name).resolve() / "plant"
        self.spec = dict(name="Group", displayName="Group", size=[1280,800],
            cycle=dict(localPoints=[[f,f,"BOOL"] for f in ("a","b","active","locked","ack","block")]
                       + [["left","Available","UINT16"]], interlock="parallel",
                       actions=dict(trigger="guarded", clear="guarded", fill="stopped")),
            pages=[dict(page=dict(ui_code="home",displayName="Home"),design=dict(
                pairs=[["One","a",["goA","Start"],["offA","Stop"]],
                       ["Two","b",["goB","Start"],["offB","Stop"]]],
                metrics=[["lockLamp","Locked","locked"]])),
                dict(page=dict(ui_code="event",displayName="Event"),design=dict(
                    metrics=[["flag","Active","active"],["ackLamp","Confirmed","ack"]],
                    actions=[[k,k] for k in ("trigger","clear","fill","confirm","reset")]))],
            sharedLua="""
function initialize(s) s.left=3 end
function alarmActive(s) return s.block or s.left==0 end
function resetAllowed(s) return s.left>=3 end
function cmd_trigger(s) s.block=true end
function cmd_clear(s) s.block=false end
function cmd_fill(s) s.left=s.left+1 end
function advance(s,dt)
  if s.a or s.b then s.left=math.max(0,s.left-dt) end
end
""")

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError,pattern):
            pb.create(self.spec,self.dest,check_local=True)
        self.assertFalse(self.dest.exists())

    def test_structure_and_owners(self):
        cycle = self.spec["cycle"]
        cycle["interlock"]="bad"
        self.reject("interlock")
        cycle["interlock"]="exclusive"
        cycle["actions"]["confirm"]="guarded"
        self.reject("Reserve confirm")
        del cycle["actions"]["confirm"]
        cycle["actions"]["trigger"]={"locked":False}
        original = self.spec["sharedLua"]
        self.spec["sharedLua"]=original.replace("cmd_trigger", "other")
        self.reject("only stop")
        self.spec["sharedLua"]=original
        cycle["actions"]["trigger"]="guarded"
        self.spec["sharedLua"]+="function cmd_reset(s) s.block=false end"
        self.reject("owns")
        self.spec["pages"][1]["design"]["metrics"].pop()
        self.reject("active, locked and ack")

    def run_group(self,mode):
        self.spec["cycle"]["interlock"]=mode
        initial=json.dumps(self.spec)
        result=pb.create(self.spec,self.dest,check_local=True,
                         required_stops=["offA=a","offB=b"])
        self.assertTrue(result["success"])
        self.assertEqual(json.dumps(self.spec),initial)
        if not pb.lua_executable(None):
            self.skipTest("Requires Lua")
        harness="""
local t,reg,lost=1,{},false
local os,ui={time=function()return t end},{}
function ui:read(d,s,a) if lost and s=="LW" then return nil end return reg[s..a] or "0" end
function ui:write(d,s,a,v)reg[s..a]=v return true end
"""
        for page in ("home","event"):
            source=(self.dest/"pages"/(page+".lua")).read_text("utf8")
            self.assertNotIn("-- @",source)
            harness+="\n"+source+"\nlocal "+page+"Tick=hmiCycleTick\n"
        harness+="""
local function bits()
  local v=""
  for i=0,4 do v=v..(reg['LB'..i] or '0') end
  return v
end
homeTick(); onClickconfirm(); onClickreset(); assert(bits()=="00000")
onClickgoA(); onClickgoB(); assert(bits()=="@RUN@")
onClickfill(); assert(reg.LW0=="3")
onClicktrigger(); assert(bits()=="00110")
onClickconfirm(); onClicktrigger(); eventTick(); onClickreset(); assert(bits()=="00111")
onClickclear(); onClickgoA(); assert(bits()=="00011")
onClicktrigger(); assert(bits()=="00110")
onClickclear(); onClickreset(); assert(bits()=="00010")
onClickconfirm(); onClickreset(); assert(bits()=="00000")
onClickgoB(); lost=true; onClickoffB(); lost=false; assert(bits()=="00000")
onClickgoA(); t=15; onClickfill(); assert(bits()=="00010" and reg.LW0=="1")
onClickconfirm(); onClickreset(); homeTick(); assert(bits()=="00011")
onClickfill(); onClickfill(); onClickreset(); assert(bits()=="00000")
onClickgoA(); t=18; eventTick(); assert(bits()=="00110")
onClickconfirm(); t=22; homeTick(); assert(bits()=="00111")
onClickfill(); onClickfill(); onClickfill(); onClickreset(); assert(bits()=="00000")
"""
        harness=harness.replace("@RUN@", "11000" if mode=="parallel" else "10000")
        subprocess.run([pb.lua_executable(None),"-"],input=harness.encode(),timeout=10,check=True)

    def test_discard_partial_progress_preserves_completed_batches(self):
        cycle = self.spec["cycle"]
        cycle["localPoints"].extend([["pieces","Pieces","UINT32"],["elapsed","Elapsed","UINT16"]])
        self.spec["pages"][0]["design"]["pairs"][0].extend(["pieces","elapsed"])
        for invalid in ([], "elapsed", ["pieces"], ["a"], ["left"], ["unknown"], ["elapsed","elapsed"]):
            cycle["clearOnTrip"] = invalid
            self.reject("clearOnTrip")
        cycle["clearOnTrip"] = ["elapsed"]
        self.spec["sharedLua"] = self.spec["sharedLua"].replace(
            "s.left=3", "s.left=3; s.pieces=17; s.elapsed=0").replace(
            "s.left=math.max(0,s.left-dt)", "s.elapsed=s.elapsed+dt")
        pb.create(self.spec, self.dest, check_local=True)
        source = (self.dest/"pages/home.lua").read_text("utf8")
        device = json.loads((self.dest/"device/local_hmi.json").read_bytes())
        slots = {p["displayName"]: p["segment"]+p["address"] for p in device["points"]}
        harness = """
local t,reg=10,{}
os.time=function() return t end
ui={}
function ui:read(d,s,a) return reg[s..a] or "0" end
function ui:write(d,s,a,v) reg[s..a]=v; return true end
""" + source + """
hmiCycleTick(); onClickgoA(); t=14; onClickoffA()
assert(reg.@elapsed@=="4" and reg.@pieces@=="17")
t=20; hmiCycleTick(); assert(reg.@elapsed@=="4")
onClickgoA(); t=22; onClicktrigger()
assert(reg.@elapsed@=="0" and reg.@pieces@=="17")
reg.@elapsed@="2"; onClicktrigger(); assert(reg.@elapsed@=="2")
onClickclear(); onClicktrigger(); assert(reg.@elapsed@=="0" and reg.@pieces@=="17")
"""
        harness = harness.replace("@elapsed@", slots["Elapsed"]).replace("@pieces@", slots["Pieces"])
        subprocess.run([pb.lua_executable(None),"-"],input=harness.encode(),timeout=10,check=True)

    def test_periodic_owns_elapsed_and_count_only_on_complete_cycles(self):
        cycle = self.spec["cycle"]
        pairs = self.spec["pages"][0]["design"]["pairs"]
        for row, key in zip(pairs, ("a", "b")):
            row.extend([key+"Count", key+"Time"])
            cycle["localPoints"].extend([[key+"Count",key+"Count","UINT32"],[key+"Time",key+"Time","UINT16"]])
        cycle["localPoints"].append(["total","Total","UINT32"])
        cycle["clearOnTrip"] = ["aTime","bTime"]
        plan = cycle["periodic"] = {"total":"total","units":{"b":[5,3],"a":[4,2]}}
        self.reject("periodic owns advance")
        self.spec["sharedLua"] = self.spec["sharedLua"].split("function advance")[0]
        for invalid in ([0,1], [True,2], [1,-1], [10,65536], [3,2.5], "5,3"):
            plan["units"]["b"] = invalid
            self.reject("periodic")
        del plan["units"]["b"]
        self.reject("periodic")
        plan["units"]["b"] = [5,3]
        for invalid in ("aCount","left","missing"):
            plan["total"] = invalid
            self.reject("periodic")
        plan["total"] = "total"
        pb.create(self.spec, self.dest, check_local=True)
        device = json.loads((self.dest/"device/local_hmi.json").read_bytes())
        slots = {p["displayName"]: p["segment"]+p["address"] for p in device["points"]}
        harness = """
local t,reg=1,setmetatable({}, {__index=function() return "0" end})
os.time=function() return t end
ui={}
function ui:read(d,s,a) return reg[s..a] or "0" end
function ui:write(d,s,a,v) reg[s..a]=v return true end
"""
        for name in ("home","event"):
            harness += "\n"+(self.dest/"pages"/(name+".lua")).read_text("utf8")+"\nlocal "+name+"Tick=hmiCycleTick\n"
        harness += """
local function check(a,b,x,y)
  assert(tonumber(reg.@aCount@)==a and tonumber(reg.@bCount@)==b and tonumber(reg.@Total@)==a+b)
  assert(tonumber(reg.@aTime@)==x and tonumber(reg.@bTime@)==y)
end
homeTick(); t=25; eventTick(); check(0,0,0,0)
onClickgoA(); t=28; onClickoffA(); t=200; homeTick(); check(0,0,3,0)
onClickgoA(); onClickgoB(); t=201; eventTick(); homeTick(); check(2,0,0,1)
t=216; onClickgoB(); check(8,9,3,1)
onClicktrigger(); check(8,9,0,0)
t=221; onClickconfirm(); onClickclear(); onClickreset(); check(8,9,0,0)
onClickgoB(); t=1221; homeTick(); check(8,609,0,0)
reg.@bCount@="4294967286"; t=1226; homeTick(); check(8,4294967287,0,0)
"""
        for field, address in slots.items():
            harness = harness.replace("@"+field+"@", address)
        subprocess.run([pb.lua_executable(None),"-"],input=harness.encode(),timeout=10,check=True)

    def test_require_equipment_image_for_each_pair(self):
        design = self.spec["pages"][0]["design"]
        for key, pair in enumerate(design["pairs"]):
            pair.append("v"+str(key))
        for invalid in ({}, {"a":"one.svg"}, {"a":"one.svg","b":None}):
            design["pairPictures"] = invalid
            with self.assertRaisesRegex(ValueError, "pairPictures"):
                pb.check_pair_pictures(self.spec)
        design["pairPictures"] = {"a":"one.svg","b":{"subject":"two"}}
        pb.check_pair_pictures(self.spec)
        with self.assertRaisesRegex(ValueError, "pairs"):
            pb.check_pair_pictures({"pages":[{"design":{}}]})

    def test_requested_mode_cannot_be_changed_by_the_draft(self):
        path = self.dest.parent/"spec.json"
        path.write_bytes(json.dumps(self.spec).encode())
        args = [sys.executable,"-B",pb.__file__,self.dest,"--spec",path,"--require-interlock"]
        result = subprocess.run(args+["exclusive"],capture_output=True,timeout=20)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("interlock=exclusive",json.loads(result.stdout)["error"])
        self.assertFalse(self.dest.exists())
        subprocess.run(args+["parallel"],capture_output=True,timeout=20,check=True)

    def test_reject_circular_event_source_and_user_overrides(self):
        source=self.spec["sharedLua"]
        for field in ("s.locked", "s.active", 's["ack"]'):
            self.spec["sharedLua"]=source.replace("s.block or s.left==0",field)
            self.reject("alarmActive cannot read")
        for field in ("s.locked","s.ack","s.active","s.a"):
            self.spec["sharedLua"]=source.replace("s.block=true",field+"=false")
            self.reject("Interlock manages")

    def test_one_rejection_lists_generated_handlers_and_all_managed_writes(self):
        self.spec["sharedLua"] += """
function cmd_goA(s) s.a=true end
function cmd_offA(s) s.a=false end
function cmd_confirm(s) s["ack"]=true; s.locked=true end
function cmd_reset(s) s.active=false; s.b=false end
"""
        with self.assertRaises(ValueError) as caught:
            pb.create(self.spec, self.dest, check_local=True)
        error = str(caught.exception)
        for key in ("a", "b", "active", "locked", "ack"):
            self.assertEqual(error.count("s."+key+" at line "), 1, error)
        for name in ("goA", "offA", "confirm", "reset"):
            self.assertIn("cmd_"+name, error)
        self.assertNotIn("cmd_trigger", error)
        self.assertFalse(self.dest.exists())

    def test_on_colors_do_not_modify_off_state(self):
        pb.create(self.spec,self.dest,check_local=True)
        controls=pb.read(self.dest/"pages/event.tui")["widgets"]
        for key,color in [("flag","#FF453A"),("ackLamp","#36A4FF")]:
            lamp=next(c for c in controls if c["widgetId"]==key)
            off,on=lamp["props"]["imageStates"]
            self.assertNotIn("color",off["pic_options"])
            self.assertEqual(on["pic_options"]["color"],color)

    def test_require_actual_feedback_on_the_command_page(self):
        checks = ["@pairs=active", "@confirm=@runs", "@reset=ack"]
        def build():
            return pb.create(self.spec, self.dest, check_local=True, required_metrics=checks)
        # An active indicator on another page and a latch here do not suffice.
        with self.assertRaisesRegex(ValueError, "home=active"):
            build()
        self.assertFalse(self.dest.exists())
        home, event = (page["design"] for page in self.spec["pages"])
        home["metrics"].append(["low","Low","active"])
        event["metrics"].append(["run1","One","a"])
        with self.assertRaisesRegex(ValueError, "event=b"):
            build()
        event["metrics"].append(["run2","Two","b"])
        self.assertTrue(build()["success"])

    def test_roles_reject_unresolved_scope(self):
        for bad in ("@other=active","@pairs=missing","@confirm=", "@pairs=@all"):
            with self.assertRaises(ValueError):
                pb.create(self.spec, self.dest, required_metrics=[bad])
            self.assertFalse(self.dest.exists())

    def test_shortcuts_match_explicit_controls_byte_for_byte(self):
        op, alarm = (page["design"] for page in self.spec["pages"])
        op["groupStop"] = ["halt","Stop both"]
        alarm["eventPanel"] = True
        self.spec["pages"].reverse()
        before = json.dumps(self.spec)
        pb.create(self.spec, self.dest, check_local=True, required_actions=["halt"])
        self.assertEqual(json.dumps(self.spec), before)
        self.spec["cycle"]["actions"]["halt"] = {"a":False, "b":False}
        op["actions"] = [op.pop("groupStop")]
        del alarm["eventPanel"]
        alarm["metrics"].append(["lockedLamp","locked","locked"])
        reference = self.dest.parent/"explicit"
        pb.create(self.spec, reference, check_local=True, required_actions=["halt"])
        def files(root):
            return {p.relative_to(root):p.read_bytes() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(files(self.dest), files(reference))

    def test_control_panel_matches_explicit_buttons_and_role_checks(self):
        alarm = self.spec["pages"][1]["design"]
        alarm["eventPanel"] = "withControls"
        del alarm["actions"][-2:]
        self.spec["pages"].reverse()
        before = json.dumps(self.spec)
        gates = dict(check_local=True, required_metrics=["@confirm=@runs", "@reset=ack"],
                     required_actions=["confirm", "reset"])
        pb.create(self.spec, self.dest, **gates)
        self.assertEqual(before, json.dumps(self.spec))
        alarm["actions"].extend([["confirm", "确认"], ["reset", "复位"]])
        ref = self.dest.with_name("reference")
        with self.assertRaisesRegex(ValueError, "duplicate IDs"):
            pb.create(self.spec, ref, **gates)
        self.assertFalse(ref.exists())
        alarm["eventPanel"] = "withRuns"
        pb.create(self.spec, ref, **gates)
        def files(root):
            return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(files(ref), files(self.dest))

    def test_event_run_feedback_matches_explicit_bindings_in_both_orders(self):
        op, alarm = (page["design"] for page in self.spec["pages"])
        alarm["eventPanel"] = "withRuns"
        alarm["metrics"].append(["custom","Left","a"])
        for order in range(2):
            self.spec["pages"].reverse()
            before = json.dumps(self.spec)
            target = self.dest.with_name("auto"+str(order))
            pb.create(self.spec, target, check_local=True, required_metrics=["@confirm=@runs"])
            self.assertEqual(before, json.dumps(self.spec))
            other = json.loads(before)
            explicit = other["pages"][order]["design"]
            explicit["eventPanel"] = True
            explicit["metrics"].extend([["lockedLamp","locked","locked"], ["bLamp","b","b"]])
            reference = self.dest.with_name("explicit"+str(order))
            pb.create(other, reference, check_local=True, required_metrics=["@confirm=@runs"])
            def files(root):
                return {p.relative_to(root):p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(files(reference), files(target))

    def test_event_run_feedback_rejects_collisions_and_combined_page(self):
        op, alarm = (page["design"] for page in self.spec["pages"])
        alarm["eventPanel"] = "withRuns"
        alarm["metrics"].append(["aLamp","Wrong","block"])
        self.reject("duplicate IDs")
        del alarm["eventPanel"]
        op["eventPanel"] = "withRuns"
        self.reject("separate event page")
        hint = pb._repair_hints(self.spec, ValueError("Use withRuns or withControls on a separate event page"))
        self.assertIn("Do not duplicate", hint[0])
        self.assertNotIn("in design.actions", hint[0])

    def test_shortcuts_fail_closed(self):
        op, alarm = (page["design"] for page in self.spec["pages"])
        op["groupStop"] = ["goA","Stop"]
        self.reject("groupStop")
        op["groupStop"] = ["trigger","Stop"]
        self.reject("groupStop")
        op["groupStop"] = ["reset","Stop"]
        self.reject("groupStop")
        del op["groupStop"]
        alarm["eventPanel"] = 1
        self.reject("eventPanel")
        alarm["eventPanel"] = True
        alarm["metrics"].append(["lockedLamp","Wrong","block"])
        self.reject("duplicate IDs")
        alarm["metrics"].pop()
        del self.spec["cycle"]["interlock"]
        self.reject("require cycle.interlock")

    def test_exclusive(self):
        self.run_group("exclusive")

    def test_parallel(self):
        self.run_group("parallel")


if __name__ == "__main__":
    unittest.main()
