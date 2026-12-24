"""Exercise the opt-in compact input against the shipped catalog and starter."""
import base64
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import example_layout as layout
import hmi
import page_builder
import page_compose
import scene_create


class ComposeTests(unittest.TestCase):
    def test_rect_background_without_native_fill_is_reported_only_for_new_design(self):
        path = self.root / "pages/home.tui"
        page = json.loads(path.read_bytes())
        props = json.loads((SKILL / "catalogs/controls/authoritative/rect.json").read_bytes())["defaultProperties"]
        props["backgroundColor"] = "#0F2233"
        page["widgets"][0].update(widgetType="rect", props=props)
        path.write_text(json.dumps(page), encoding="utf8")
        manifest = self.root / "project.tnp"
        self.assertNotIn("rectFillReview", hmi.check(manifest))
        result = hmi.check(manifest, new_design=True)
        self.assertTrue(result["success"], result["errors"])
        self.assertEqual(result["rectFillReview"][0]["count"], 1)
        props["fill"]["color"] = props["backgroundColor"]
        path.write_text(json.dumps(page), encoding="utf8")
        self.assertNotIn("rectFillReview", hmi.check(manifest, new_design=True))


    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        shutil.copytree(SKILL / "assets/starter", self.root)
        self.spec = dict(page=dict(ui_code="test", displayName="Station", backgroundColor="#081828",
                                   pageWidth=900, pageHeight=620),
                         parts=[dict(id="m", image="hx_pump_flanged.png", bounds=[30,180,401,241], label="M"),
                                dict(id="t", image="hx_tank_flanged.png", bounds=[650,73,175,298], label="T")],
                         levels={"t":["0","1001"]},
                         routes=[dict(id="s", **{"from":["t",0]}, to=["m",1],feedback=["0","1001"]),
                                 dict(id="p", **{"from":["m",0]}, to=[345,90],feedback=["0","1001"])],
                         metrics=[dict(box=[10,470,880,130],columns=1,items=[["v","Level %",["0","1001"]]])])

    def test_read_only_reuse(self):
        before = copy.deepcopy(self.spec)
        spec,snap = page_compose.expand(self.spec,self.root)
        page = page_builder.Builder().apply(spec)
        snap.verify(snap.hashes)
        self.assertEqual(self.spec,before)
        controls = {w["widgetId"]: w for w in page["widgets"]}
        self.assertEqual(controls["v"]["props"]["displayStyle"],"text")
        self.assertEqual(controls["v"]["props"]["readDevice"],controls["t_level"]["props"]["readDevice"])
        self.assertFalse(layout.port_review([(Path("test.tui"),page)]))
        lua = base64.b64decode(page["lifecycle"]["userTimerScriptBase64"]).decode()
        self.assertEqual(lua.count("ui:read("),1)
        self.assertNotIn("ui:write(",lua)
        self.assertIn("pipe.enable_flow",lua)

    def test_bad_input_does_not_write(self):
        for delta in (dict(levels={"t":["0","99999"]}),dict(lifecycleScripts={"userTimer":"custom()"}),
                      dict(metrics=[dict(box=[0,0,880,580],columns=1,items=[["p","P",["0","1001"]]])]),
                      dict(routes=[{"id":"line","from":["t",0],"to":[850,290]}])):
            with self.assertRaises(ValueError):
                page_compose.expand({**self.spec,**delta},self.root)
        self.assertFalse((self.root/"pages/test.tui").exists())

    def test_elbow_and_reciprocal_link(self):
        self.spec["parts"][1].update(image="hx_exchanger_flanged.png",bounds=[0,80,269,439])
        self.spec["parts"][0]["bounds"]=[380,372,401,241]
        self.spec.update(levels={},metrics=[],routes=[{"id":"f","from":["m",0],"to":["t",1]}])
        spec,_ = page_compose.expand(self.spec,self.root)
        page = page_builder.Builder().apply(spec)
        parts = {w["widgetId"]:w["props"] for w in page["widgets"] if w["widgetType"]=="pipe"}
        self.assertEqual(parts["f_2"]["pipe.type"],"elbow_north")
        for name,props in parts.items():
            for endpoint,other in props["pipe.connections"].items():
                reverse=parts[other["peer_id"]]["pipe.connections"][other["peer_endpoint"]]
                self.assertEqual(reverse,dict(peer_id=name,peer_endpoint=endpoint))

    def test_route_cannot_cross_unrelated_equipment(self):
        valves = [dict(id=name,image="hx_valve_flanged.png",bounds=[x,100,123,148],label=name)
                  for name,x in zip("abc",(0,200,400))]
        route = {"id":"flow","from":["a",1],"to":["c",0]}
        spec = dict(page=self.spec["page"],parts=valves,routes=[route])
        with self.assertRaisesRegex(ValueError,"overlaps b"):
            page_compose.expand(spec,self.root)
        route["via"] = [[150,180],[150,310],[360,310],[360,180]]
        rendered,_ = page_compose.expand(spec,self.root)
        self.assertEqual(sum(w["type"]=="pipe" for w in rendered["widgets"]),9)

    def test_level_limits_and_non_numeric_signals(self):
        limits = {"point":["0","1001"],"minimum":25,"maximum":760}
        self.spec["levels"]["t"] = limits
        spec,_ = page_compose.expand(self.spec,self.root)
        page = page_builder.Builder().apply(spec)
        props = next(w["props"] for w in page["widgets"] if w["widgetId"]=="t_level")
        self.assertEqual((props["minimum"],props["maximum"]),(25,760))
        for value in (25,False,0,1.5):
            limits["maximum"] = value
            with self.assertRaises(ValueError):
                page_compose.expand(self.spec,self.root)
        limits["maximum"] = 760
        device = self.root/"device/local_hmi.json"
        doc = json.loads(device.read_bytes())
        doc["points"][0].update(segment="LB",dataType="BOOL")
        device.write_text(json.dumps(doc),encoding="utf8")
        with self.assertRaisesRegex(ValueError,"numeric points"):
            page_compose.expand(self.spec,self.root)
        self.spec.update(levels={},metrics=[])
        spec,_ = page_compose.expand(self.spec,self.root)
        self.assertTrue(spec["lifecycleScripts"]["userTimer"])

    def test_default_reads_and_isolation(self):
        b=page_builder.Builder()
        with patch.object(page_builder,"read",wraps=page_builder.read) as reads:
            x=b.widget(dict(id="x",type="lcd"))
            x["props"]["readDevice"]["address"]="changed"
            y=b.widget(dict(id="y",type="lcd"))
            self.assertNotEqual(y["props"]["readDevice"]["address"],"changed")
            self.assertEqual(reads.call_count,1)

    def test_assets_are_scoped(self):
        (self.root/"assets").mkdir(exist_ok=True)
        img=self.root/"assets/demo.png"
        img.touch()
        self.assertFalse(hmi.readable_background(self.root,"assets/demo.png"))
        img.write_bytes(b"data")
        self.assertTrue(hmi.readable_background(self.root,"assets/demo.png"))
        self.assertFalse(hmi.readable_background(self.root,"assets/../project.tnp"))

    def test_small_offsets_do_not_hide_reference(self):
        ref=layout.EXAMPLES/"control-pages/pages/fieldalarm.tui"
        page=json.loads(ref.read_bytes())
        for i,w in enumerate(page["widgets"]):
            if w["widgetType"] not in ("rect","event_view"):
                w["x"]+=2 if i%2 else -2
                w["y"]+=2 if i%4<2 else -2
        self.assertTrue(layout.review([(self.root/"other.tui",page)]))
        page["widgets"]=page["widgets"][:4]
        self.assertFalse(layout.review([(self.root/"other.tui",page)]))

    def test_auto_equipment_and_outlet(self):
        page = dict(self.spec["page"], pageWidth=1280, pageHeight=800)
        ref = ["0","1001"]
        row = dict(nodes=[["tank","tank","Buffer"], ["motor","pump","Transfer"], ["hx","exchanger","Exchange"]],
                   links=[["tank.out","motor.in",ref], ["motor.out","hx.upper",ref]],
                   outlet=["hx.lower","Destination",ref])
        spec = dict(page=page, design=dict(rows=[row], levels={"tank":ref},
                    metrics=[["level","Level %",ref]], gauge=["dial","gauge_industrial_pointer.svg",ref,"Pressure"],
                    actions=[["start","Start"]], monitor=dict(feedback=ref,alarm=ref,on="Running",off="Stopped",
                    fault='Trip "A"',unknown="Pending")), lifecycleScripts=dict(init="refresh()",userTimer="tick()"))
        before = copy.deepcopy(spec)
        built, snap = page_compose.expand(spec,self.root)
        native = page_builder.Builder().apply(built)
        snap.verify(snap.hashes)
        self.assertEqual(spec,before)
        controls = {w["widgetId"]: w for w in native["widgets"]}
        self.assertLess(controls["hx"]["x"],controls["motor"]["x"])
        self.assertLess(controls["motor"]["x"],controls["tank"]["x"])
        self.assertFalse(layout.port_review([(Path("flow.tui"),native)]))
        self.assertEqual(controls["dial"]["props"]["pic_options"]["svgParameters"]["tn-text"],"Pressure")
        self.assertEqual(controls["tank_level"]["props"]["readDevice"],controls["level"]["props"]["readDevice"])
        lua = built["lifecycleScripts"]["userTimer"]
        self.assertIn("tick()",lua)
        self.assertIn('Trip \\"A\\"',lua)
        self.assertNotIn("ui:write",lua)
        self.assertIn("refresh()",built["lifecycleScripts"]["init"])

    def test_design_close_uses_native_end_flag(self):
        spec = dict(page=self.spec["page"], design=dict(metrics=[["x","X",["0","1001"]]]),
                    lifecycleScripts={"close":"leavePage()"})
        expanded, _ = page_compose.expand(spec, self.root)
        flags = page_builder.Builder().apply(expanded)["lifecycle"]
        self.assertTrue(flags["enable_end_script"])
        self.assertNotIn("enable_close_script",flags)
        self.assertIn("leavePage()",base64.b64decode(flags["closeScriptBase64"]).decode())

    def test_auto_closed_loop_and_reverse(self):
        page = dict(self.spec["page"], pageWidth=1600, pageHeight=900)
        nodes = [["rd","radiator","Load"],["hx","exchanger","Source"],["val","valve","Valve"]]
        links = [["hx.upper","val.left"],["val.right","rd.in"],["rd.out","hx.lower"]]
        for path in (links, [pair[::-1] for pair in links]):
            design = dict(rows=[dict(nodes=nodes,links=path)], theme="light", dock="top",
                          actions=[["stop","Stop"]],metrics=[["flow","Flow",["0","1001"]]])
            expanded,_ = page_compose.expand(dict(page=page, design=design),self.root)
            native = page_builder.Builder().apply(expanded)
            self.assertFalse(layout.port_review([(Path("loop.tui"),native)]))
            self.assertNotIn("lifecycleScripts",expanded)
            self.assertTrue(any(w["widgetType"]=="pipe" for w in native["widgets"]))

    def test_script_contract_names_and_state_ids(self):
        from auto_design import script_contract
        self.assertEqual(script_contract({}), {})
        record = script_contract(dict(actions=[["motorStart", "Go"]], metrics=[["count","Count",["0","10"]]],
                                      monitor=dict(feedback=["0","14"], alarm=["0","16"])))
        self.assertEqual(record["pairedLuaCallbacks"], ["onClickmotorStart"])
        self.assertEqual(record["stateInputs"]["feedback"], ["0","14"])
        self.assertEqual(record["stateInputs"]["alarm"], ["0","16"])
        self.assertIn("counterCheck",record)

    def test_discrete_line_without_piping(self):
        stages = [["unit"+str(i), "machine.png", "Step", "Station"] for i in range(3)]
        for width, height in ((800,480), (1280,800), (1920,1080)):
            spec = dict(page=dict(self.spec["page"],pageWidth=width,pageHeight=height),
                        design=dict(stages=stages,dock="top",actions=[["start","Start"]],
                                    metrics=[["v","Out",["0","1001"]]]))
            expanded,_ = page_compose.expand(spec,self.root)
            native = page_builder.Builder().apply(expanded)
            pictures = [w for w in native["widgets"] if w["widgetType"]=="picture"]
            self.assertEqual([w["widgetId"] for w in pictures],["unit0","unit1","unit2"])
            self.assertTrue(all(a["x"]+a["width"]<b["x"] for a,b in zip(pictures,pictures[1:])))
            self.assertFalse(any(w["widgetType"]=="pipe" for w in native["widgets"]))
        for invalid in [dict(stages=stages,rows=[]),dict(stages=stages[:1]),dict(stages=[stages[0]]*3)]:
            with self.assertRaises(ValueError):
                page_compose.expand(dict(page=self.spec["page"],design=invalid),self.root)

    def test_auto_non_fluid_and_metrics(self):
        rows = [dict(nodes=[[f"node{i}","machine.png","Workcell"]]) for i in range(2)]
        design = dict(rows=rows, theme="light")
        spec = dict(page=dict(self.spec["page"]),design=design)
        del spec["page"]["backgroundColor"]
        expanded,_ = page_compose.expand(spec,self.root)
        self.assertEqual(expanded["page"]["backgroundColor"],"#EBF2F8")
        self.assertEqual(sum(w["type"]=="picture" for w in expanded["widgets"]),2)
        self.assertFalse(any(w["type"]=="pipe" for w in expanded["widgets"]))
        spec["design"] = dict(metrics=[[f"m{i}","Value",["0","1001"]] for i in range(6)])
        expanded,_ = page_compose.expand(spec,self.root)
        self.assertEqual(sum(w["type"]=="lcd" for w in expanded["widgets"]),6)

    def test_auto_refuses_ambiguous_geometry_and_missing_points(self):
        for design in (dict(rows=[dict(nodes=[["k","unknown","K"]])]),
                       dict(rows=[dict(nodes=[["k","../bad.png","K"]])]),
                       dict(rows=[dict(nodes=[["k","pump","K"],["k","pump","K"]])]),
                       dict(rows=[dict(nodes=[["k","pump","K"]], links=[["k.in","absent.out"]])]),
                       dict(rows=[dict(nodes=[["k","pump","K"]], links=[["k.wrong","k.in"]])]),
                       dict(metrics=[["m","Level",["0","9999"]]])):
            with self.assertRaises(ValueError):
                page_compose.expand(dict(page=self.spec["page"],design=design),self.root)

    def test_footprints(self):
        rows=[dict(evidence=[dict(extra=dict(widthM=9,depthM=4,yawDeg=45))])]
        warnings=[]
        self.assertEqual(scene_create.footprint_pitch(rows,None,warnings),5)
        self.assertAlmostEqual(scene_create.footprint_pitch(rows,1,warnings),1+13/2**.5)
        self.assertEqual(scene_create.footprint_pitch([dict(evidence=[])],1,warnings),6)
        self.assertTrue(warnings)


if __name__=="__main__":
    unittest.main()
