"""Read real sample sources, then exercise ambiguous and stale evidence in private copies."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
EXAMPLES = SCRIPTS.parent/"assets/examples"
sys.path.insert(0,str(SCRIPTS))
import hmi
from project_references import references
from project_trace import trace


class TraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()/"project"
        shutil.copytree(EXAMPLES/"pump-station-business",self.project)
        self.ui = self.project/"pages/home.tui"
        self.lua = self.ui.with_suffix(".lua")
        self.page = hmi.read_json(self.ui)
        self.widgets = {w["widgetId"]:w for w in self.page["widgets"]}

    def inspect(self,cid="refresh_status",project=None,**options):
        opts = dict(widget=cid,page="home",limit=100,offset=0)
        opts.update(options)
        return trace(hmi.project_sources(project or self.project),SimpleNamespace(**opts))

    def save(self):
        self.ui.write_text(json.dumps(self.page),encoding="utf-8")

    def script(self,text):
        self.lua.write_text(text,encoding="utf-8")

    def test_local_helper_calls_resolve_both_different_addresses(self):
        def snapshot():
            return {f:f.read_bytes() for f in self.project.rglob("*") if f.is_file()}
        before = snapshot()
        result = self.inspect()
        self.assertEqual(before,snapshot())
        self.assertEqual(result["needsReview"],0)
        rows = result["matches"]
        self.assertEqual([row["pointId"] for row in rows if row["kind"]=="point"],["1002","1001"])
        self.assertEqual(rows[-1]["widgetId"],"run_state_label")
        self.assertEqual(rows[1]["handler"],"onRefreshStatus")
        self.assertEqual(rows[-1]["function"],"updateRunState")
        for path,digest in result["sources"].items():
            self.assertEqual(hashlib.sha256(before[self.project/path]).hexdigest(),digest)
        for secret in ("192.0.2.10","operator","状态：","-- 循环泵站"):
            self.assertNotIn(secret,json.dumps(result,ensure_ascii=False))

    def test_native_command_does_not_claim_a_successful_process_feedback(self):
        other = self.ui.with_name("foreign.tui")
        other.write_text("invalid unrelated source",encoding="utf-8")
        rows = self.inspect("start_pump")["matches"]
        self.assertEqual([r["kind"] for r in rows],["control","event","action","point","sameAddressReader"])
        self.assertEqual(rows[-2]["direction"],"write")
        self.assertEqual(rows[-2]["pointId"],"1002")
        self.assertEqual(rows[-1]["widgetId"],"pump_switch")
        self.assertEqual(rows[-1]["pointId"],"1002")
        self.widgets["start_pump"]["props"]["interactions"]["events"][0]["enabled"] = False
        self.save()
        self.assertEqual([r["kind"] for r in self.inspect("start_pump")["matches"]],["control","event"])

    def test_click_dispatch_and_inherited_switch_write_address(self):
        self.widgets["pump_switch"]["props"]["writeDevice"]["address"] = "10"
        self.save()
        result = self.inspect("pump_switch")
        write = next(row for row in result["matches"] if row.get("direction")=="write")
        self.assertTrue(write["usesReadAddress"])
        self.assertEqual(write["pointId"],"1002")
        self.assertEqual(next(r for r in result["matches"] if r["kind"]=="callback")["event"],"click")
        self.script(self.lua.read_text(encoding="utf-8").replace('setClickEvent("pump_switch"','setValueChangeEvent("pump_switch"'))
        rows = self.inspect("pump_switch")["matches"]
        self.assertIn("switchDispatchesClick",[r.get("reason") for r in rows])
        self.assertFalse(any(r["kind"]=="controlUpdate" for r in rows))

    def test_explicit_registration_overrides_convention_and_preserves_target_scope(self):
        self.script("""
function onClickrefresh_status() ui:set('other','do not use') end
function shared()
    -- ui:readByID('1006')
    local ignored = [[ ui:writeByID('1005',1) ]]
    ui:set("run_state_label",ui:get("pump_switch"))
end
ui:setClickEventMany("refresh_status, stop_pump","shared")
""")
        result = self.inspect()
        self.assertEqual(result["needsReview"],0)
        self.assertEqual([r["kind"] for r in result["matches"]],["control","callback","function","controlUpdate","controlRead"])
        self.assertEqual(result["matches"][1]["handler"],"shared")
        self.assertEqual(result["matches"][-1]["widgetId"],"pump_switch")
        self.assertFalse(any(p.startswith("device/") for p in result["sources"]))

    def test_many_requires_every_member_and_prevents_a_dangling_callback(self):
        from widget_round import check_removals
        self.script('function shared() ui:set("run_state_label","ok") end\n'
                    'ui:setClickEventMany("start_pump, refresh_status, removed", "shared")')
        result = self.inspect()
        self.assertEqual(result["matches"][-1]["reason"],"incompleteRegistrationGroup")
        opts = SimpleNamespace(page="home",widget="refresh_status",device=None,point=None,offset=0,limit=24)
        rows = references(hmi.project_sources(self.project),opts)["matches"]
        self.assertEqual(rows[-1]["method"],"setClickEventMany")
        with self.assertRaisesRegex(ValueError,"setClickEventMany"):
            check_removals(self.ui.read_bytes(),self.lua.read_bytes(),["refresh_status"])

    def test_grid_cell_and_context_menu_conventions_match_runtime(self):
        self.script('function onGridCellValueChangerefresh_status() end\n'
                    'function onRightMenuClickrefresh_status() end')
        self.assertEqual({r["event"] for r in self.inspect()["matches"] if r["kind"]=="callback"},
                         {"cellChanged","rightClick"})

    def test_static_write_signature_and_id_read(self):
        self.script("""
function onClickrefresh_status()
    ui:write("0","LW","0","99","UINT16",1)
    ui:write("0","LW","0",ui:get("pump_switch"),"UINT16",1)
    ui:readByID("1002")
end
""")
        opts = SimpleNamespace(page=None,widget=None,device=None,point="1001",offset=0,limit=100)
        matches = references(hmi.project_sources(self.project),opts)["matches"]
        self.assertFalse(next(r for r in matches if r.get("line")==3)["needsReview"])
        rows = self.inspect()["matches"]
        self.assertEqual([(r["pointId"],r["direction"]) for r in rows if r["kind"]=="point"],
                         [("1001","write"),("1001","write"),("1002","read")])

    def test_ambiguous_points_never_pick_first_candidate(self):
        path = self.project/"device/local_hmi.json"
        device = hmi.read_json(path)
        device["points"].append(dict(device["points"][0],pointId="9001"))
        path.write_text(json.dumps(device),encoding="utf-8")
        result = self.inspect()
        self.assertEqual(result["needsReview"],1)
        self.assertEqual(next(r for r in result["matches"] if r.get("reason")=="ambiguousPoint")["candidates"],2)
        self.assertFalse(any(r.get("pointId")=="1001" for r in result["matches"]))

    def test_untrusted_lua_is_not_executed_and_unknowns_stay_visible(self):
        self.script("""
local function work(p)
    p = dynamic()
    ui:writeByID(p,1)
    work(p)
end
function onClickrefresh_status()
    error('must not execute')
    work("1001")
    ui:set(prefix .. "run_state_label","hidden")
end
""")
        rows = self.inspect()["matches"]
        self.assertEqual({r["reason"] for r in rows if r["kind"]=="review"},
                         {"dynamicPoint","recursiveOrLargeCallGraph","unknownControl"})
        self.assertFalse(any("pointId" in r for r in rows))

    def test_bad_inputs_and_unsupported_script_never_give_false_matches(self):
        self.lua.write_bytes(b"\xff")
        self.assertEqual(self.inspect()["matches"][-1]["reason"],"luaEncoding")
        self.script('function onClickrefresh_status() ui:set("pump_switch",1)')
        self.assertEqual(self.inspect()["matches"][-1]["reason"],"luaStructure")
        self.script('local function onClickrefresh_status() ui:set("pump_switch",1) end')
        self.assertEqual(self.inspect()["matches"][-1]["reason"],"ambiguousOrLocalCallback")
        with self.assertRaises(ValueError):
            self.inspect("bogus")
        with self.assertRaises(ValueError):
            self.inspect(limit=101)
        folder = self.ui.parent/"nested"
        folder.mkdir()
        shutil.copyfile(self.ui,folder/self.ui.name)
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            self.inspect()

    def test_page_id_scope_and_pagination(self):
        p = EXAMPLES/"ui-authoring-workbench/project"
        result = self.inspect("btn_apply",p)
        self.assertEqual({r["widgetId"] for r in result["matches"] if r["kind"]=="controlRead"},{"input_value"})
        self.assertEqual({r["widgetId"] for r in result["matches"] if r["kind"]=="controlUpdate"},{"apply_status"})
        first = self.inspect("btn_apply",p,limit=2)
        self.assertEqual(first["matches"]+self.inspect("btn_apply",p,offset=first["nextOffset"])["matches"],
                         result["matches"])

    def test_chart_and_grid_binding_ids_and_recipe_definition(self):
        row = self.inspect("recipe_btn")["matches"][-1]
        self.assertEqual((row["kind"],row["recipeId"],row["command"]),("recipe","batch_recipe","1"))
        lcd = self.widgets["pressure_lcd"]
        for kind in ("grid","chart"):
            lcd["widgetType"] = kind
            collection = kind+"Bindings"
            lcd["props"] = {collection:[
                dict(id="running",binding=dict(readDevice=self.widgets["pump_switch"]["props"]["readDevice"])),
                dict(id="other",binding=dict(readDevice=dict(enabled=False)))]}
            self.save()
            result = self.inspect("pressure_lcd")
            self.assertEqual([(r["bindingId"],r["pointId"]) for r in result["matches"] if r["kind"]=="point"],
                             [("running","1002")])

    def bind(self,cid,variable,prop="value"):
        self.page.setdefault("bindings",[]).append(dict(controlId=cid,propertyName=prop,variableId=variable))
        self.save()

    def point_refs(self,point):
        opts = SimpleNamespace(page=None,widget=None,device=None,point=point,offset=0,limit=100)
        return references(hmi.project_sources(self.project),opts)["matches"]

    def test_last_read_overrides_only_its_own_property(self):
        self.bind("pressure_lcd","LW10")
        self.bind("pressure_lcd","EXTERNAL:0|LW|2|UINT16|1")
        self.bind("pressure_lcd","1003","visible")
        result = self.inspect("pressure_lcd")
        by_property = {r["propertyName"]:r["pointId"] for r in result["matches"] if r["kind"]=="point"}
        self.assertEqual(by_property,{"value":"1002","visible":"1003"})
        self.assertEqual(sum(r["kind"]=="supersededRead" for r in result["matches"]),2)
        old = next(r for r in self.point_refs("1001") if r.get("widgetId")=="pressure_lcd")
        self.assertEqual(old["supersededBy"],("bindings",0,"variableId"))
        self.assertTrue(old["needsReview"])
        self.assertTrue(any(r["kind"]=="pageBinding" and r.get("widgetId")=="pressure_lcd"
                            for r in self.point_refs("1002")))
        self.assertTrue(any(r.get("widgetId")=="pressure_lcd" and r["kind"]=="sameAddressReader"
                            for r in self.inspect("start_pump")["matches"]))
        checked = hmi.check(self.project/"project.tnp")
        self.assertTrue(checked["success"],checked["errors"])
        self.assertTrue(any("superseded by" in warning for warning in checked["warnings"]))

    def test_independent_switch_write_does_not_follow_display_override(self):
        self.bind("pump_switch","LW0")
        result = self.inspect("pump_switch")
        self.assertEqual([(r["direction"],r["pointId"]) for r in result["matches"]
                          if r["kind"]=="point" and r["path"]=="pages/home.tui"],
                         [("read","1001"),("write","1002")])
        self.assertFalse(any(r["kind"]=="sameAddressReader" for r in self.inspect("start_pump")["matches"]))

    def test_same_local_word_alias_retains_type_and_different_property_is_independent(self):
        from project_bindings import page_reads
        props = self.widgets["pressure_lcd"]["props"]
        props["readDevice"].update(type="REAL32",address="LW:0",propertyName="measured",
                                   targetProperty="ignored",bindingProperty="also_ignored")
        self.bind("pressure_lcd","LW000","measured")
        self.bind("pressure_lcd","LW000","value")
        rows = [r for r in page_reads(self.page) if r["controlId"]=="pressure_lcd"]
        self.assertEqual(rows[1]["sourceKind"],"typedAlias")
        self.assertEqual(rows[1]["node"]["type"],"REAL32")
        self.assertEqual(rows[2]["sourceKind"],"localWord")
        props["readDevice"]["length"] = 2
        self.assertFalse(any(r["sourceKind"]=="typedAlias" for r in page_reads(self.page)))

    def test_invalid_explicit_descriptor_never_falls_back_to_displaced_read(self):
        self.bind("pressure_lcd","EXTERNAL:0|LW|2|UINT16|2|15")
        result = self.inspect("pressure_lcd")
        self.assertFalse(any(r["kind"]=="point" for r in result["matches"]))
        self.assertEqual(result["matches"][-1]["sourceKind"],"invalidDescriptor")
        self.assertTrue(result["needsReview"])

    def test_local_bit_variables_and_override_defaults(self):
        from project_bindings import page_reads, default_properties
        self.assertEqual(default_properties()["pipe"],"pipe.enable_flow")
        self.bind("pressure_lcd","LB15")
        self.bind("pump_switch","RW_Bit8.13")
        self.bind("run_state_label","LW_Bit8.17")
        rows = {r["controlId"]:r for r in page_reads(self.page) if r["pathComponents"][0]=="bindings"}
        self.assertEqual(rows["pressure_lcd"]["node"]["address"],"15")
        self.assertEqual(rows["pump_switch"]["node"]["address"],"8.13")
        self.assertIsNone(rows["run_state_label"]["node"])

    def test_series_override_targets_id_not_ordinal_or_other_columns(self):
        lcd = self.widgets["pressure_lcd"]
        for kind in ("chart","grid"):
            lcd["widgetType"] = kind
            lcd["props"] = {kind+"Bindings":[
                dict(id=key,binding=dict(readDevice=dict(enabled=True,deviceId="0",segment="LW",
                                                      address=address,type="UINT16",length=1)))
                for key,address in [("first","2"),("second","0")]]}
            self.page["bindings"] = []
            self.bind("pressure_lcd","LW10",kind+".binding.second")
            rows = self.inspect("pressure_lcd")["matches"]
            self.assertEqual({r["propertyName"]:r["pointId"] for r in rows if r["kind"]=="point"},
                             {kind+".binding.first":"1002",kind+".binding.second":"1003"})
            self.assertEqual(next(r["bindingId"] for r in rows if r["kind"]=="supersededRead"),"second")

    def test_protected_call_reads_control_and_uses_local_grid(self):
        project = EXAMPLES/"external-service-config"
        rows = self.inspect("normalize_button",project)["matches"]
        self.assertIn("name_input",{r.get("widgetId") for r in rows if r["kind"]=="controlRead"})
        rows = self.inspect("reload_button",project)["matches"]
        self.assertIn("samples_grid",{r.get("widgetId") for r in rows if r["kind"]=="controlContext"})
        self.assertIn("selected_label",{r.get("widgetId") for r in rows if r["kind"]=="controlUpdate"})
        self.script('function onClickrefresh_status() local deferred=function() ui:set("pump_switch",0) end end')
        rows = self.inspect()["matches"]
        self.assertEqual(rows[-1]["reason"],"nestedFunction")
        self.assertFalse(any(r["kind"]=="controlUpdate" for r in rows))

    def test_action_tables_navigation_and_unresolved_targets(self):
        project = EXAMPLES/"ui-authoring-workbench/extended/project"
        rows = self.inspect("btn_open_overview",project)["matches"]
        self.assertEqual([r["targetPageId"] for r in rows if r["kind"]=="navigation"],["overview"])
        self.script("""
function onClickrefresh_status()
  ui:executeAction('variable.write',{target={deviceId='0',segment='LW',address='2',type='UINT16',length=1},
      ['write.algorithm']={config={value='secret text'}}})
  ui:executeAction('page.navigate',{target='home' .. calculate()})
  ui:executeAction('variable.write','wrong')
end
""")
        rows = self.inspect()["matches"]
        self.assertEqual([r['pointId'] for r in rows if r["kind"]=="point"],["1002"])
        self.assertFalse(any(r["kind"]=="navigation" for r in rows))
        self.assertEqual(sum(r.get("reason")=="checkActionParameters" for r in rows),2)
        self.assertNotIn("secret text",json.dumps(rows))

    def test_forward_and_reverse_action_references_agree(self):
        self.script("""function onClickrefresh_status()
  ui:executeAction('variable.write',{['target']={deviceId='0';segment='LW';address=2;type='UINT16';length=1}})
  ui:executeAction('variable.write',{target={deviceId='0',segment='LW',address=lookup()}})
  ui:executeAction('page.navigate',{target='home'})
  ui:executeAction('page.navigate',{target='missing page name'})
  ui:executeAction(action_name,args)
end""")
        def matches(rows):
            return [(row['line'],row['needsReview']) for row in rows if row.get('method')=="executeAction"]
        self.assertEqual(matches(self.point_refs("1002")),[(2,False),(3,True),(6,True)])
        self.assertEqual(matches(self.point_refs("1001")),[(3,True),(6,True)])
        opts = SimpleNamespace(page=None,widget=None,device="0",point=None,offset=0,limit=100)
        self.assertEqual(matches(references(hmi.project_sources(self.project),opts)["matches"]),
                         [(2,False),(3,True),(6,True)])
        opts.device,opts.page = None,"home"
        self.assertEqual(matches(references(hmi.project_sources(self.project),opts)["matches"]),
                         [(4,False),(6,True)])
        rows = self.inspect()["matches"]
        self.assertEqual([row["targetPageId"] for row in rows if row["kind"]=="navigation"],["home"])
        self.assertTrue(any(row.get("reason")=="unknownPage" for row in rows))
        self.assertNotIn("missing page name",json.dumps(rows))

    def test_unregistered_local_address_identified_without_exposing_dynamic_data(self):
        project = EXAMPLES/"lua-action-bridge"
        for cid in ("btn_action_probe","bound_value"):
            rows = self.inspect(cid,project,page="lua_action_bridge_probe")["matches"]
            self.assertEqual([r["localAddress"] for r in rows if r.get("reason")=="unregisteredPoint"],["LW60"])
        self.script("""function onClickrefresh_status()
            ui:read(0,"LW","sensitive body","UINT16",1)
        end""")
        rows = self.inspect()["matches"]
        self.assertEqual(rows[-1]["reason"],"unregisteredPoint")
        self.assertNotIn("localAddress",rows[-1])
        self.assertNotIn("sensitive body",json.dumps(rows))

    def test_same_cid_in_different_pages_keeps_each_script_and_destination_hash(self):
        other = self.ui.with_name("details.tui")
        other.write_text(json.dumps(dict(self.page, ui_code="details")), encoding="utf-8")
        other.with_suffix(".lua").write_text('function onClickrefresh_status() ui:readByID("1001") end', encoding="utf-8")
        self.script('function onClickrefresh_status()\n'
                    '  ui:executeAction("page.navigate", {target="details"})\n'
                    '  ui:readByID("1002")\nend')
        result = self.inspect()
        target = next(r for r in result["matches"] if r["kind"] == "navigation")
        self.assertEqual((target["path"], target["definition"]), ("pages/home.lua", "pages/details.tui"))
        self.assertEqual(result["sources"][target["definition"]], hashlib.sha256(other.read_bytes()).hexdigest())
        self.assertNotIn("pages/details.lua", result["sources"])
        self.assertEqual([r["pointId"] for r in result["matches"] if r["kind"] == "point"], ["1002"])
        child = self.inspect(page="details")
        self.assertEqual([r["pointId"] for r in child["matches"] if r["kind"] == "point"], ["1001"])
        self.assertNotIn("pages/home.lua", child["sources"])

    def test_external_edit_same_cids_labels_and_registers_are_scoped_by_page_and_device(self):
        folder = self.project/"device"
        twin = hmi.read_json(folder/"1001.json")
        twin["deviceId"] = "1002"
        twin["points"][0]["pointId"] = "3001"
        (folder/"1002.json").write_text(json.dumps(twin),encoding="utf-8")
        read = self.widgets["pressure_lcd"]["props"]["readDevice"]
        read.update(deviceId="1001",segment="4x",address="0")
        self.save()
        self.script('function onClickrefresh_status() ui:openDialog("details", a, b) ui:writeByID("2001",1) end')
        other = self.ui.with_name("details.tui")
        copy = hmi.read_json(self.ui)
        copy["ui_code"] = "details"
        lcd = next(w for w in copy["widgets"] if w["widgetId"]=="pressure_lcd")
        lcd["props"]["readDevice"]["deviceId"] = "1002"
        other.write_text(json.dumps(copy),encoding="utf-8")
        other.with_suffix(".lua").write_text('function onClickrefresh_status() ui:writeByID("3001",1) end',
                                             encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"duplicate names"):
            self.point_refs(twin["points"][0]["name"])
        for page,point in (("home","2001"),("details","3001")):
            rows = self.inspect(page=page)["matches"]
            self.assertEqual([(r["pointId"],r["path"]) for r in rows if r["kind"]=="point"],
                             [(point,f"pages/{page}.lua")])
            self.assertEqual([(r["widgetId"],r["definition"]) for r in rows if r["kind"]=="sameAddressReader"],
                             [("pressure_lcd",f"pages/{page}.tui")])
            self.assertEqual([r["pointId"] for r in self.inspect("pressure_lcd",page=page)["matches"]
                              if r["kind"]=="point"],[point])
        read["deviceId"] = "1002"
        self.save()
        self.assertFalse(any(r["kind"]=="sameAddressReader" for r in self.inspect()["matches"]))

    def test_disjoint_bits_agree_with_reverse_lookup_but_overlaps_are_ambiguous(self):
        path = self.project/"device/1001.json"
        device = hmi.read_json(path)
        base = device["points"][0]
        base.setdefault("fields",{})["bit_start"] = "2"
        second = dict(base,pointId="2002",fields=dict(base["fields"],bit_start="3"))
        device["points"].append(second)
        path.write_text(json.dumps(device),encoding="utf-8")
        read = self.widgets["pressure_lcd"]["props"]["readDevice"]
        read.update(deviceId="1001",segment="4x",address="0",bitStart=2)
        self.save()
        rows = self.inspect("pressure_lcd")["matches"]
        self.assertEqual([r["pointId"] for r in rows if r["kind"]=="point"],["2001"])
        self.assertTrue(any(r.get("widgetId")=="pressure_lcd" and not r["needsReview"]
                            for r in self.point_refs("2001")))
        self.assertFalse(any(r.get("widgetId")=="pressure_lcd" for r in self.point_refs("2002")))
        second["fields"]["bit_start"] = "1"
        second["length"] = 2
        path.write_text(json.dumps(device),encoding="utf-8")
        rows = self.inspect("pressure_lcd")["matches"]
        self.assertEqual(rows[-1]["reason"],"ambiguousPoint")

    def test_edit_and_picture_use_effective_write_target_after_partial_edits(self):
        widget = self.widgets["pressure_lcd"]
        read = widget["props"]["readDevice"]
        for kind,prop,independent,address,expected in (
                ("edit","value",False,"2","1001"), ("edit","value",True,"","1001"),
                ("edit","value",True,"2","1002"), ("picture","value",False,"2","1001"),
                ("picture","visible",False,"2","1002")):
            with self.subTest(kind=kind,prop=prop,independent=independent,address=address):
                widget["widgetType"] = kind
                read["propertyName"] = prop
                widget["props"]["writeDevice"] = dict(read,address=address,useDiffAddress=independent)
                self.save()
                rows = self.inspect("pressure_lcd")["matches"]
                self.assertEqual([r["pointId"] for r in rows if r["kind"]=="point" and r["direction"]=="write"],
                                 [expected])
        target = self.widgets["start_pump"]["props"]["interactions"]["events"][0]["steps"][0]["parameters"]["target"]
        target["pointId"] = "1001"  # stale ID left next to LW2
        self.save()
        rows = self.inspect("start_pump")["matches"]
        self.assertEqual(rows[-1]["reason"],"pointLayoutMismatch")
        self.assertFalse(any(r["kind"] in ("point","sameAddressReader") for r in rows))

    def test_new_duplicate_page_or_device_file_during_inspection_invalidates_evidence(self):
        for path in (self.project/"device/1001.json",self.ui):
            *other, source = hmi.project_sources(self.project)
            copy = path.with_name("other.json") if path.suffix==".json" else path.parent/"copy"/path.name
            def changing(candidate):
                result = source(candidate)
                if candidate==path and not copy.exists():
                    copy.parent.mkdir(exist_ok=True)
                    shutil.copyfile(path,copy)
                return result
            with self.assertRaisesRegex(ValueError,"inventory changed"):
                trace((*other,changing),SimpleNamespace(page="home",widget="refresh_status",limit=100,offset=0))

    def test_wrong_target_code_and_case_only_widget_collisions_are_not_resolved(self):
        other = self.ui.with_name("details.tui")
        other.write_text(json.dumps(dict(self.page, ui_code="renamed")), encoding="utf-8")
        steps = self.widgets["start_pump"]["props"]["interactions"]["events"][0]["steps"]
        steps[:] = [dict(actionType="page.navigate", parameters={"target":"details"})]
        self.save()
        rows = self.inspect("start_pump")["matches"]
        self.assertEqual(rows[-1]["reason"], "targetPageCodeMismatch")
        self.assertFalse(any(r["kind"] == "navigation" for r in rows))
        self.page["widgets"].append(dict(self.widgets["start_pump"], widgetId="START_PUMP"))
        self.save()
        with self.assertRaisesRegex(ValueError, "unique page-scoped"):
            self.inspect("start_pump")

    def test_dialog_and_current_page_code_are_not_foreign_controls(self):
        other = self.ui.with_name("details.tui")
        other.write_text(json.dumps(dict(self.page, ui_code="details")), encoding="utf-8")
        self.script('function onClickrefresh_status()\n'
                    '  grid:setWnd(ui:getDialogCode(), "run_state_label")\n'
                    '  ui:openDialog("details", inputs, outputs)\nend')
        rows = self.inspect()["matches"]
        self.assertEqual([(r["kind"],r.get("widgetId"),r.get("mode")) for r in rows[-2:]],
                         [("controlContext", "run_state_label", None), ("navigation", None, "dialog")])
        self.assertEqual(rows[-1]["targetPageId"], "details")

    def test_external_legacy_enable_flags_and_native_point_access(self):
        external = self.project / "device/1001.json"
        device = hmi.read_json(external)
        self.script('function onClickrefresh_status() ui:writeByID("2001", 1) end')
        device["points"][0]["accessMode"] = "readWrite"
        device["points"][0].setdefault("fields", {})["read_write_type"] = 0
        for flags, enabled, expected, review in ((0,False,False,"deviceDisabled"),
                                                 (9,False,True,"deviceEnableConflict"),
                                                 (9,True,True,None)):
            with self.subTest(flags=flags,enabled=enabled):
                device.update(enabled=enabled,featureFlags=flags)
                external.write_text(json.dumps(device),encoding="utf-8")
                result = self.inspect()
                point = next(r for r in result["matches"] if r["kind"] == "point")
                self.assertEqual((point["pointId"],point["deviceEnabled"],point["accessMode"]),
                                 ("2001",expected,"read"))
                reasons = {r["reason"] for r in result["matches"] if r["kind"] == "review"}
                self.assertEqual(reasons, {"checkPointAccess"} | ({review} if review else set()))

    def test_navigation_destination_changed_while_reading_rejects_old_hash(self):
        target = self.ui.with_name("details.tui")
        target.write_text(json.dumps(dict(self.page,ui_code="details")),encoding="utf-8")
        self.script('function onClickrefresh_status() ui:executeAction("page.navigate",{target="details"}) end')
        *other, source = hmi.project_sources(self.project)
        def changing(path):
            result = source(path)
            if path == target:
                target.write_text(json.dumps(dict(self.page,ui_code="edited")),encoding="utf-8")
            return result
        with self.assertRaisesRegex(ValueError,"changed"):
            trace((*other,changing),SimpleNamespace(page="home",widget="refresh_status",limit=100,offset=0))

    def test_inconsistent_read_and_in_progress_save_rejected(self):
        *other, source = hmi.project_sources(self.project)
        def changing(path):
            result = source(path)
            if path==self.lua:
                self.script("-- later edit")
            return result
        with self.assertRaisesRegex(ValueError,"changed"):
            trace((*other,changing),SimpleNamespace(page="home",widget="refresh_status",limit=100,offset=0))
        (self.project/".hmi-task.lock").write_text("busy",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"save in progress"):
            self.inspect()


if __name__=="__main__":
    unittest.main()
