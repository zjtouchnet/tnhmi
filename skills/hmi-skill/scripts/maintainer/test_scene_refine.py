"""Mechanical surfaces, landmark triangulation and native feedback contracts."""
import base64
import copy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_create
import scene_mechanical
import scene_multiview as multi
import scene_parts
import scene_refine as fit


def sample():
    return [dict(assembly="freeform",image="a.jpg",box=[0,0,1,1],view="front",
                 regions={"shell":[.05,.11,.36,.8]},colors={"shell":[42,73,123]},
                 parts={"shell":["turned",5,11,36,80,20,80,"#414C99"],
                        "motor":["motor",50,33,97,71,20,80,"#2489AB"]},
                 profiles={"shell":[[0,35],[25,100],[90,97],[100,18]]},
                 links=[["shell","top","motor","top",4,"#778899"]]),
            dict(assembly="freeform",image="b.jpg",box=[0,0,1,1],view="oblique",
                 camera=[45,13],regions={"motor":[.345,.3,.865,.75]},colors={"motor":[44,126,173]})]


class RefineTests(unittest.TestCase):
    def test_straight_taper_between_two_sections(self):
        views=sample()
        views[0]["parts"]["shell"][0]="ductX"
        profile=[[0,100,80],[100,60,40]]
        views[0]["profiles"]["shell"]=profile
        scene_parts.validate(views)
        shell=multi.build(views,(2,2,2))["shell__shell"]
        self.assertAlmostEqual(shell["vertices"][64][1],.4*shell["size"][1])
        profile.pop()
        with self.assertRaises(ValueError):
            scene_parts.validate(views)

    def test_cavity_rim_inner_floor_and_through_bore(self):
        from collections import Counter
        for suffix,axis in (("",1),("X",0),("Z",2)):
            for form in ("cup","duct"):
                views=sample()
                views[0]["parts"]["shell"][0]=form+suffix
                views[0]["profiles"]["shell"]=[[0,35,32],[37,90,75],[100,100,98]]
                scene_parts.validate(views)
                shell=multi.build(views,(2,3,1))["shell__shell"]
                vertices=shell["vertices"]
                span=shell["size"][axis]
                # Only the outside bottom and inset floor may cross the axis.
                on_axis=[round(v[axis]/span,4) for v in vertices
                         if all(abs(v[i])<1e-9 for i in range(3) if i!=axis)]
                self.assertEqual(on_axis,[-.5,-.45] if form=="cup" else [])
                edges=Counter()
                it=iter(shell["indices"])
                for a,b,c in zip(it,it,it):
                    edges.update([(a,b),(b,c),(c,a)])
                    if min(vertices[i][axis] for i in (a,b,c))>=span*.4999:
                        for j in range(3):
                            if j!=axis:
                                coords=[vertices[i][j] for i in (a,b,c)]
                                self.assertGreaterEqual(min(coords)*max(coords),-1e-9)
                self.assertTrue(all(n==edges[b,a]==1 for (a,b),n in edges.items()))

    def test_camera_range_matches_designer(self):
        a,b=sample()
        evidence=[dict(image=v["image"],box=v["box"],extra=v) for v in (a,b)]
        def probe(pitch):
            b["camera"]=[-40,pitch]
            return multi.observations(dict(evidence=evidence),{"a.jpg","b.jpg"})
        for pitch in (0,90):
            self.assertEqual(probe(pitch)[1]["camera"],[-40,pitch])
        for pitch in (-8,91):
            with self.assertRaisesRegex(ValueError,"b.jpg.*pitch 0..90"):
                probe(pitch)

    def test_materials_and_inline_union(self):
        views=sample()
        master=views[0]
        master["materials"]={"shell":"brushed","motor":"paint"}
        master["links"][0].extend([[[40,10,50],[74,4,50]],"union","stainless"])
        scene_parts.validate(views)
        parts=multi.build(views,(3,2,1))
        self.assertEqual(parts["Pipe0__bend"]["roughness"],.27)
        self.assertEqual(parts["Pipe0__ferrule0__nut"]["segments"],6)
        self.assertEqual(parts["shell__shell"]["metallic"],.38)
        self.assertEqual(parts["motor__fin0"]["metallic"],.06)
        self.assertNotIn("links[0] shell.top",scene_mechanical.port_warnings(parts,master["links"]))
        for bad in ({"noPart":"steel"},{"shell":"xyz"},{"shell":[]},[]):
            master["materials"]=bad
            with self.assertRaisesRegex(ValueError,"materials"):
                scene_parts.validate(views)

    def test_routed_pipe_and_bolted_joints(self):
        views=sample()
        link=views[0]["links"][0]
        link.extend([[[20,4,50],[74,4,50]],"flange"])
        scene_parts.validate(views)
        parts=multi.build(views,(2,2,1))
        self.assertEqual(scene_mechanical.port_warnings(parts,[link]),[])
        self.assertEqual(parts["Pipe0__ferrule0"]["shape"],"tube")
        self.assertEqual(sum("__bolt" in k for k in parts),12)
        before=parts["Pipe0__bend"]
        link[6][0][1]=60
        after=multi.build(views,(2,2,1))
        self.assertNotEqual(before,after["Pipe0__bend"])
        self.assertIn("links[0] shell.top",scene_mechanical.port_warnings(after,[link]))
        link[6]=[[20,4,50],[20,4,50]]
        with self.assertRaisesRegex(ValueError,"waypoints"):
            multi.build(views,(2,2,1))
        for bad in ([[10,10,101]],[[True,50,50]],[[1,2]],[[1,1,1]]*9):
            link[6]=bad
            with self.assertRaisesRegex(ValueError,"waypoints"):
                scene_parts.validate(views)

    def test_incomplete_patch_reports_missing_colour_together(self):
        views=sample()
        for row in views[0]["parts"].values():
            row.pop()
        with self.assertRaisesRegex(ValueError,"Missing field 8 .*#RRGGBB.*shell, motor"):
            scene_parts.validate(views)

    def test_preflight_reports_offending_equipment_and_joint(self):
        a,b=sample()
        a["parts"]["foot"]=["box",5,80,36,100,20,80,"#112233"]
        a["links"]=[["shell","bottom","foot","top",4,"#AABBCC"]]
        item=dict(id="X9",objectId="obj",review=[],evidence=[])
        with patch.object(multi,"observations",return_value=[a,b]):
            with self.assertRaisesRegex(ValueError,r"X9: .*links\[0\] shell.bottom -> foot.top"):
                scene_create.iteration_inputs([item],{})
            a["links"]=[]
            item["review"].clear()
            prepared=scene_create.iteration_inputs([item],{})
            self.assertEqual(prepared["obj"][1],(1,1,1))
            self.assertEqual(item["review"],["assumedDimensions"])

    def test_offset_elliptical_shells_closed_and_bounded(self):
        from collections import Counter
        for kind,axis in (("loft",1),("loftX",0),("loftZ",2)):
            views=sample()
            views[0]["parts"]["shell"][0]=kind
            profile=[[0,16,40,20,60],[45,100,72],[46,5,6,95,94],[100,18,65]]
            views[0]["profiles"]["shell"]=profile
            scene_parts.validate(views)
            part=multi.build(views,(3,2,1))["shell__shell"]
            verts=part["vertices"]
            self.assertAlmostEqual(verts[-1][axis]-verts[-2][axis],part["size"][axis])
            self.assertTrue(all(abs(p)<=w/2+1e-8 for v in verts for p,w in zip(v,part["size"])))
            edges=Counter()
            it=iter(part["indices"])
            for a,b,c in zip(it,it,it):
                self.assertEqual(len({a,b,c}),3)
                edges.update([(a,b),(b,c),(c,a)])
            self.assertTrue(all(n==edges[b,a]==1 for (a,b),n in edges.items()))
            for invalid in ([45,70,40,90,60],[45,0,50],[45,50]):
                profile[1]=invalid
                with self.assertRaises(ValueError):
                    scene_parts.validate(views)

    def test_depth_calibration_and_round_projection(self):
        # Three correct centres, a bad match and a common crop displacement.
        parts,regions={},{}
        for i,x in enumerate((10,40,80,90)):
            k=str(i)
            parts[k]=["post",x-5,10,x+5,90,40,60,"#334455"]
            mid=(x/100+.5)/2+.04+(.14 if i==3 else 0)
            half=(.10**2+.20**2)**.5/4
            regions[k]=[mid-half,.1,mid+half,.9]
        other=dict(view="oblique",camera=[45,10],regions=regions,box=[0,0,1,1],
                   colors={k:[51,68,85] for k in parts})
        front=dict(view="front",parts=parts,regions={},box=[0,0,1,1])
        self.assertAlmostEqual(scene_parts.depth_offset(parts,other,1,-1),.04)
        for _,_,coords,*_ in scene_parts.fit([front,other],(1,1,1)):
            self.assertAlmostEqual(coords[4],.4)
            self.assertAlmostEqual(coords[5],.6)
        regions.pop("3")
        self.assertIsNone(scene_parts.depth_offset(parts,other,1,-1))

    def test_shared_contact_survives_photo_and_feedback(self):
        views=sample()
        main=views[0]
        main["parts"]["pad"]=["box",0,80,40,100,20,80,"#6F7782"]
        main["parts"]["remote"]=["box",55,80,70,100,20,80,"#6F7782"]
        main["regions"]["shell"][3]=.72
        parts=main["parts"]
        joints=scene_parts.contact_planes(parts)
        self.assertEqual(joints["pad"],{1})
        self.assertNotIn("remote",joints)
        coords=next(p for k,_,p,*_ in scene_parts.fit(views,(1,1,1)) if k=="shell")
        self.assertEqual(coords[3],.8)
        field=fit.edges([(255,255,255) if i%64<16 else (0,0,0) for i in range(4096)])
        proposed,_=fit.propose(views,field,field,.9)
        self.assertEqual(proposed[0]["parts"]["shell"][4],80)

    def test_inert_probe_isolates_user_library_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def fail(cmd,env,**kwargs):
                self.assertIn("--export-ui-editor",cmd)
                folder=Path(cmd[-1])
                self.assertEqual(Path(env["TN_HMI_USER_PICTURE_DATABASE"]),folder/"user.db")
                self.assertEqual(folder.parent,root)
                return fit.subprocess.CompletedProcess(cmd,1,stdout=b'{"success":false,"error":"isolated diagnostic"}\nGPU',stderr=b"")
            with patch.object(fit,"executable",return_value=root/"hmi_designer.exe"), \
                    patch.object(fit.subprocess,"run",side_effect=fail):
                with self.assertRaisesRegex(ValueError,"isolated diagnostic"):
                    fit.render(None,root,b"sample",[0,10])

    def test_editable_curves_and_moving_ports(self):
        views=sample()
        scene_parts.validate(views)
        parts=multi.build(views,(3,2,1))
        self.assertEqual(parts["shell__shell"]["shape"],"lathe")
        self.assertEqual(parts["Pipe0__bend"]["shape"],"mesh")
        self.assertEqual(len(parts["Pipe0__bend"]["vertices"]),300)
        self.assertEqual(len([k for k in parts if k.startswith("motor__fin")]),18)
        views[0]["parts"]["motor"][2]=20
        edited=multi.build(views,(3,2,1))
        self.assertNotEqual(parts["Pipe0__bend"],edited["Pipe0__bend"])
        self.assertEqual(parts["Pipe0__ferrule0"],edited["Pipe0__ferrule0"])
        self.assertNotEqual(parts["Pipe0__ferrule1"],edited["Pipe0__ferrule1"])

    def test_link_and_profile_validation(self):
        for k,value in [("profiles",{"shell":[[0,2],[0,8],[100,90]]}),
                        ("links",[["motor","top","noSuch","left",4,"#ABCDEF"]]),
                        ("links",[["motor","top","shell","left",-7,"#ABCDEF"]])]:
            views=sample()
            views[0][k]=value
            with self.assertRaises(ValueError):
                scene_parts.validate(views)

    def test_oblique_depth_and_detail_exclusion(self):
        views=sample()
        a=dict((k,c) for k,s,c,*_ in scene_parts.fit(views,(1,1,1)))
        views[1]["view"]="detail"
        b=dict((k,c) for k,s,c,*_ in scene_parts.fit(views,(1,1,1)))
        self.assertNotEqual(a["motor"][4:],b["motor"][4:])
        self.assertEqual(a["motor"][:4],b["motor"][:4])
        self.assertEqual(a["shell"],b["shell"])

    def test_rear_oblique_preserves_width_sign_and_rejects_weak_reversal(self):
        views=sample()
        side=views[1]
        side["camera"]=[135,10]
        # cos(135) is negative, sin(135) positive. Project X=.50..97, Z=.22..79.
        side["regions"]["motor"]=[.12,.2,.64,.8]
        coords=next(p for k,_,p,*_ in scene_parts.fit(views,(1,1,1)) if k=="motor")
        self.assertAlmostEqual(coords[4],.207)
        self.assertAlmostEqual(coords[5],.7965)
        side["camera"]=[45,10]
        for n,x in enumerate((.1,.45,.88)):
            views[0]["regions"][str(n)]=[x-.03,.2,x+.03,.5]
            side["regions"][str(n)]=[1-x-.03,.2,1-x+.03,.5]
            self.assertEqual(scene_parts.oblique_camera(views,side)[0],135 if n==2 else 45)
        self.assertEqual(side["camera"],[45,10])

    def test_pixel_distance_and_threshold(self):
        def field(x):
            return fit.edges([(255,255,255) if x<=i<x+14 and 12<j<50 else (0,0,0)
                              for j in range(fit.N) for i in range(fit.N)])
        target=field(18)
        self.assertEqual(fit.loss(target,target),0)
        self.assertGreater(fit.loss(target,field(28)),fit.loss(target,field(20)))
        self.assertFalse(fit.improved(.64,.639))

    def test_best_mesh_and_prior_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            img=p/"a.jpg"
            img.write_bytes(b"test")
            views=sample()
            for v in views:
                v["pixelsSha256"]=hashlib.sha256(b"raw").hexdigest()
            prior=copy.deepcopy(views)
            views[0]["parts"]["motor"][1]=55
            def shift(current,*args):
                result=copy.deepcopy(current)
                result[0]["parts"]["motor"][1]+=1
                return result,["motor"]
            def mesh(designer,parts):
                return str(parts["motor__shell"]["position"]).encode()
            with patch.object(fit,"decode",return_value=(10,10,b"raw")), \
                    patch.object(fit,"render",return_value=b"png"),patch.object(fit,"subject",return_value=[0,0,1,1]), \
                    patch.object(fit,"raster"),patch.object(fit,"edges"),patch.object(fit,"propose",shift), \
                    patch.object(fit,"loss",side_effect=[2,3,1,2]):
                kept,parts,glb,info=fit.refine(None,p/"test",views,(3,2,1),{"a.jpg":img},mesh,2,prior)
                self.assertEqual(info["selected"],2)
                self.assertEqual([x["accepted"] for x in info["history"]],[True,False,True,False])
                self.assertEqual(kept[0]["parts"]["motor"][1],51)
                self.assertEqual(glb,mesh(None,multi.build(kept,(3,2,1))))
                prior[0]["pixelsSha256"]="wrong"
                with self.assertRaisesRegex(ValueError,"landmarks"):
                    fit.refine(None,p/"new",views,(3,2,1),{"a.jpg":img},mesh,2,prior)

    @unittest.skipUnless(os.environ.get("TN_HMI_DESIGNER_PATH"),"native designer required")
    def test_native_mechanical_shapes(self):
        views=sample()
        views[0]["links"][0].extend([[[20,4,50],[74,4,50]],"flange"])
        for name in sorted(scene_mechanical.SHAPES-{"turned"}):
            views[0]["parts"]["new"+name]=[name,0,0,30,30,20,60,"#5599AA"]
            if name in scene_mechanical.LOFT:
                views[0]["profiles"]["new"+name]=[[0,50,40],[50,100,90],[100,45,60,40,58]]
            if name in scene_mechanical.TURNED:
                views[0]["profiles"]["new"+name]=[[0,30],[60,95],[100,10]]
        views[0]["materials"]={"shell":"stainless","motor":"rubber"}
        views[0]["links"][0][7:]=["union","brass"]
        scene_parts.validate(views)
        glb=scene_create.mesh(None,multi.build(views,(3,2,1)))
        self.assertTrue(glb.startswith(b"glTF"))
        import json
        data=json.loads(glb[20:20+int.from_bytes(glb[12:16],"little")])
        finishes={(m["pbrMetallicRoughness"]["metallicFactor"],m["pbrMetallicRoughness"]["roughnessFactor"])
                  for m in data["materials"]}
        self.assertTrue({(.44,.27),(.01,.83),(.46,.26)}<=finishes)
