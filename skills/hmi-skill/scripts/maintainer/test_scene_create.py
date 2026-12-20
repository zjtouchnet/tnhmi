"""Offline regressions for editable assemblies and source association."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_create as create
import scene_fittings as fittings
import scene_multiview as multi
import scene_parts
import scene_photo
import scene_relief


class CreateTests(unittest.TestCase):
    def free_views(self):
        parts={"body":["box",0,0,100,100,10,90,"#838788"],
               "wheel":["wheel",10,50,40,100,0,100,"#262625"]}
        return [dict(image="a",box=[0,0,1,1],assembly="freeform",view="front",
                     parts=parts,regions={"wheel":[.12,.5,.4,1]},colors={"wheel":[35,36,39]}),
                dict(image="b",box=[0,0,1,1],assembly="freeform",view="side",
                     regions={"body":[.16,0,.93,1]},colors={"body":[135,119,115]})]

    def test_free_parts_depth_and_editable_wheels(self):
        views=self.free_views()
        scene_parts.validate(views)
        pieces=multi.build(views,(4,2,2))
        self.assertLess(pieces["wheel__hub0"]["position"][2],0)
        self.assertEqual(pieces,multi.build(views[::-1],(4,2,2)))
        self.assertAlmostEqual(pieces["body__body"]["size"][2],2*(.8*.65+.77*.35))
        views[1]["view"]="detail"
        self.assertAlmostEqual(multi.build(views,(4,2,2))["body__body"]["size"][2],1.6)

    def test_free_parts_no_unknown_names_or_unbounded_inputs(self):
        views=self.free_views()
        views[1]["regions"]["missing"]=[0,0,1,1]
        with self.assertRaisesRegex(ValueError,"Unmatched"):
            scene_parts.validate(views)
        for bad in (True,-1,101,float("nan"),"3"):
            views=self.free_views()
            views[0]["parts"]["wheel"][1]=bad
            with self.assertRaises(ValueError):
                scene_parts.validate(views)

    def test_grounded_rims_and_visible_nested_controls(self):
        views=self.free_views()
        master=views[0]
        master["parts"].update(rear=["wheel",68,70,88,98,0,100,"#141516"],
                               case=["box",0,0,100,60,5,100,"#535353"],
                               panel=["console",4,3,33,30,87,100,"#111222"],
                               stop=["light",8,9,15,13,95,100,"#FE2425"])
        for k in ("panel","stop"):
            views[1]["regions"][k]=[.1,.1,.4,.4]
            views[1]["colors"][k]=[222,123,66]
        views[1]["view"]="detail"
        parts=multi.build(views,(2,2,1))
        for key in ("wheel","rear"):
            rim=parts[key+"__rim0"]
            self.assertAlmostEqual(rim["position"][1]-rim["size"][0]/2,0)
        panel=parts["panel__face"]
        stop=parts["stop__body"]
        self.assertGreater(panel["position"][2],.5)
        self.assertGreater(stop["position"][2]+stop["size"][1]/2,
                           panel["position"][2]+panel["size"][2]/2)

    def test_visible_panel_islands_come_from_pixels(self):
        raw=bytes(v for y in range(16) for x in range(24)
                  for v in ((210,27,23,255) if 4<=x<=6 and 5<=y<=7 else (38,43,41,255)))
        trace=scene_parts.face_details(raw,24,16,(0,0,1,1))
        self.assertEqual(trace,[[4/24,5/16,7/24,8/16,"#D21B17"]])
        self.assertFalse(scene_parts.face_details(raw,24,16,(.5,0,1,1)))

    def test_small_visible_attachment_snaps_to_support_only_for_close_gap(self):
        views=self.free_views()
        views[1]["view"]="detail"
        views[0]["parts"].update(
            plate=["box",50,30,60,40,92,100,"#AAAAAA"],
            remote=["box",60,30,70,40,98,100,"#999999"])
        for k in ("plate","remote"):
            views[1]["regions"][k]=[.1,.1,.4,.4]
            views[1]["colors"][k]=[188,188,188]
        parts=multi.build(views,(2,2,1))
        plate=parts["plate__body"]
        self.assertLess(plate["position"][2]-plate["size"][2]/2,.4)
        self.assertGreater(plate["position"][2]+plate["size"][2]/2,.4)
        self.assertAlmostEqual(parts["remote__body"]["position"][2],.49)

    def test_view_selection_preserves_explicit_override(self):
        photos={"a.jpg":None,"b.jpg":None}
        box=[0,0,1,1]
        evidence=[dict(image=name,box=box,extra=dict(assembly="mill",view=view,regions={"base":box}))
                  for name,view in zip(photos,("front","rear"))]
        item=dict(evidence=evidence,review=[])
        catalog=({"mill01":"MILL01"},)
        self.assertEqual(create.model_key(item,photos,catalog)[0],"multiview")
        evidence[0]["extra"]["photo"]="A.jpg"
        self.assertEqual(create.model_key(item,photos,catalog),("photo","a.jpg"))
        evidence[0]["extra"]["galleryCode"]="mill01"
        self.assertEqual(create.model_key(item,photos,catalog),("gallery","MILL01"))
        evidence[1]["extra"]["assembly"]="press"
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            multi.observations(item,photos)

    def test_view_regions_change_geometry_and_do_not_depend_on_order(self):
        def source(family,view,**regions):
            return dict(assembly=family,view=view,box=[0,0,1,1],regions=regions,
                        colors={k:(220,165,42) for k in regions})
        def build(*views):
            return multi.build(views,multi.SIZES[views[0]["assembly"]])
        box=[.1,.2,.5,.6]
        front=source("mill","front",opening=box)
        side=source("mill","side",window=box)
        rear=source("mill","rear",cabinet=box)
        parts=build(front,side,rear)
        self.assertEqual(parts,build(rear,front,side))
        self.assertIn("ControlCabinet",parts)
        self.assertNotIn("ControlCabinet",build(front,side))
        self.assertNotIn("LGlass",build(front,rear))
        front["regions"]["opening"]=[.12,.21,.41,.62]
        self.assertNotEqual(parts["Lintel"]["size"],build(front,side)["Lintel"]["size"])
        robot=source("robot","side",arm=box,wrist=[.7,.2,.9,.3])
        motor=source("robot","rear",motor=box)
        self.assertGreater(build(robot,motor)["Wrist"]["position"][0],0)
        self.assertIn("EndCap0",build(robot,motor))
        press=source("press","front",bars=box)
        ram=source("press","detail",ram=box)
        self.assertIn("Rod",build(press,ram))
        self.assertNotIn("Rod",build(press))

    def test_duplicate_pixels_not_another_view(self):
        from unittest.mock import patch
        photo=Path(__file__)
        frame=dict(width=1,height=1,rgba=base64.b64encode(bytes([190,50,30,255])))
        views=[dict(image=k,assembly="robot",regions=dict(base=[0,0,1,1])) for k in ("a","b")]
        with patch.object(multi,"invoke",return_value=frame):
            with self.assertRaisesRegex(ValueError,"Duplicate photo"):
                multi.fuse(None,{"a":photo,"b":photo},views)
        self.assertFalse(multi.normalized([.5,0,.3,.5]))

    def test_painted_link_does_not_tint_dark_foot(self):
        pixels=bytes([225,170,37,255])*3+bytes([35,34,43,255])
        for key,expected in (("base",(35,34,43)),("link",(225,170,37))):
            self.assertEqual(multi.sample(pixels,4,1,[0,0,1,1],"robot",key),expected)

    def test_translucent_border_uses_same_threshold_as_foreground(self):
        raw=bytes(v for y in range(80) for x in range(60)
                  for v in ((16,20,28,255) if 22<=x<38 else (210,210,210,127) if x in (0,59) else (0,0,0,0)))
        view=scene_photo.segment(dict(width=60,height=80,rgba=base64.b64encode(raw)),[0,.1,1,.9])
        self.assertEqual((view["method"],view["w"]),("alpha",16))

    def test_bezel_excludes_base_and_screen_marks_are_editable(self):
        def pixel(x,y):
            if 15<=x<185 and 12<=y<132:
                if 24<=x<176 and 21<=y<123:
                    return (25,70,150) if 46<x<155 and 61<y<85 else (230,238,245)
                return (21,25,26)
            return (202,212,232) if 5<x<195 and 132<=y<145 else (255,255,255)
        raw=bytes(v for y in range(160) for x in range(200) for v in (*pixel(x,y),255))
        view=scene_photo.segment(dict(width=200,height=160,rgba=base64.b64encode(raw)),detect_recess=True)
        self.assertEqual((view["method"],view["w"],view["h"]),("bezel",170,120))
        parts={}
        fittings.fittings(view,[],parts,1,.15)
        self.assertIn("staticScreen",view["flags"])
        self.assertTrue(any(k.startswith("ScreenMarks") and v["shape"]=="mesh" for k,v in parts.items()))

    def test_rotational_shoulder_and_flat_housing(self):
        for color in (b"\x19\x40\xc0", b"\xcd\x68\x18"):
            view=dict(w=80,h=170,pixels=[color]*(80*170),flags=[])
            self.assertIsNone(fittings.barrel(view))
            view["pixels"]=[color if abs(x-40)<min(30,10+(y-16)*2) and y>=16 else None
                            for y in range(170) for x in range(80)]
            band=fittings.barrel(view)
            self.assertIsNotNone(band)
            body=fittings.rounded_body(view,band,1,.4,scene_photo.build_parts)["Body"]
            self.assertEqual(body["shape"],"lathe")
            self.assertEqual(body["size"][2],.4)

    def test_posts_do_not_extrude_at_cabinet_depth(self):
        view=dict(w=100,h=100,pixels=[b"abc" if y>=18 or x in (12,13,81,82) else None
                                       for y in range(100) for x in range(100)],flags=[])
        parts=fittings.top_projections(view,1,.3,scene_photo.build_parts)
        self.assertEqual(parts["Post1"]["size"][2],.02)
        self.assertEqual(parts["Post2"]["position"][1],.91)
        self.assertAlmostEqual(parts["Body"]["size"][1],.82)

    def test_full_image_coordinates_duplicates_and_untrusted_hints(self):
        view=dict(w=40,h=40,pixels=[b"abc"]*1600,box=[.25,.25,.75,.75],flags=[],coverage=1)
        parts={}
        port=dict(kind="port",box=[.3,.3,.4,.4])
        fittings.fittings(view,[port,port,dict(kind="dial",box=[.1,.1,.2,.2]),
                                dict(kind="mesh",vertices=[]),None],parts,1,.35)
        self.assertEqual(set(parts),{"Port1","Port1Rim"})
        self.assertAlmostEqual(parts["Port1"]["position"][0],-.3)
        self.assertIn("checkFeatures",view["flags"])
        with self.assertRaises(ValueError):
            fittings.fittings(view,[port]*49,parts,1,.35)

    def test_measured_ring_replaces_shifted_dial(self):
        pixels=[bytes([18 if (x-64)**2+(y-80)**2<36**2 else 155])*3
                for y in range(160) for x in range(128)]
        view=dict(w=128,h=160,pixels=pixels,flags=[],box=[0,0,1,1],coverage=1)
        parts={}
        fittings.fittings(view,[dict(kind="dial",box=[.1,.1,.4,.4])],parts,1,.35)
        self.assertAlmostEqual(parts["Dial1"]["position"][0],0,delta=.035)
        self.assertAlmostEqual(parts["Dial1"]["position"][1],.625,delta=.035)
        self.assertIn("alignedDial",view["flags"])
        for y in range(127,142):
            for x in range(11,26):
                pixels[y*128+x]=bytes([222,191,20])
        view["flags"]=[]
        parts={}
        fittings.fittings(view,[dict(kind="dial",box=[.24,.3,.76,.7]),
                                dict(kind="dial",box=[.07,.78,.22,.9])],parts,1,.35)
        self.assertEqual(sum(k.endswith("Grip") for k in parts),1)
        self.assertTrue(any(k.startswith("Port") for k in parts))

    def test_edges_and_recess(self):
        w,h=160,100
        pixels=[]
        for y in range(h):
            for x in range(w):
                dark=(10<=x<150 and 10<=y<88 and (x<16 or x>=144 or y<16)) or (103<=x<113 and 91<=y<96)
                pixels.append(bytes([24 if dark else 165])*3)
        self.assertIsNone(scene_relief.recess((w,h,pixels)))
        for y in range(82,88):
            for x in range(10,150):
                pixels[y*w+x]=bytes([24])*3
        frame=scene_relief.recess((w,h,pixels))
        self.assertEqual(frame,[10,150,10,88])
        view=dict(w=w,h=h,pixels=pixels,recess=frame)
        parts=scene_relief.build(view,1,.08)
        self.assertLess(parts["Body"]["size"][2],parts["RimLeft"]["size"][2])
        self.assertEqual(view["slots"],[(103,91,113,96)])
        for name,p in parts.items():
            if name.startswith("RimBottom"):
                self.assertFalse(abs(p["position"][0]-(108/w-.5))<p["size"][0]/2 and
                                 abs(p["position"][1]-(h-93)/w)<p["size"][1]/2)
        self.assertIsNone(scene_relief.recess((w,h,[bytes([90])*3]*(w*h))))

    def test_layout_markers(self):
        data=b"".join(bytes([30 if (10<x<40 or 100<x<140) and 20<y<60 else 255])*3+b"\xff"
                      for y in range(80) for x in range(160))
        positions=create.markers(dict(width=160,height=80,rgba=base64.b64encode(data)))
        self.assertEqual(len(positions),2)
        self.assertLess(positions[0][0],positions[1][0])

    def test_catalog_collision(self):
        index=create.index_catalog([("a","主机","Unit","test"),("b","从机","Unit","test")])
        self.assertIsNone(create.catalog_match(dict(name="unit"),index))
        self.assertEqual(create.catalog_match(dict(model="A",name="从机"),index),"a")

    @unittest.skipUnless(os.environ.get("TN_HMI_DESIGNER_PATH"),"Requires the installed 3D gallery")
    def test_generation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            table=root/"machines.csv"
            table.write_text("设备编号,名称,图库编号,X,Z,产品\nM1,主机,cnc,2,1,轴\nM2,主机,cnc,9,1,轴\nA1,未归类部件,,,,\n", encoding="utf8")
            parser=argparse.ArgumentParser()
            create.add_arguments(parser)
            args=parser.parse_args([str(root/"site"),str(table),"--page-size","2"])
            result=create.run(args)
            self.assertEqual((result["pages"],result["placeholders"],result["inferredPositions"]),(2,1,1))
            page=json.loads((root/"site/pages/home.tui").read_bytes())
            scene=page["widgets"][0]["props"]["scene3d"]
            a,b,base=scene["instances"]
            self.assertEqual(a["model"],b["model"])
            self.assertNotEqual(a["id"],b["id"])
            self.assertEqual(b["position"],[9,0,1])
            self.assertEqual(base["id"],"site_base")
            self.assertEqual(len(scene["views"]),2)
            self.assertIn(a["id"],scene["automation"]["models"])
            self.assertEqual(json.loads(Path(result["review"]).read_bytes())["objects"][0]["product"],"轴")
            with self.assertRaises(ValueError):
                create.run(args)
