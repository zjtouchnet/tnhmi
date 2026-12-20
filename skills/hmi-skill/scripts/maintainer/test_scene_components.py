"""Offline sparse-view grouping and survey repair invariants."""
import copy
import importlib.util
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_components as components
import scene_roof as roof
import scene_sfm as sfm


class ComponentsTest(unittest.TestCase):
    def test_round_sections_and_beams(self):
        raw={"parts":{"pipe":["tube",12,30,90,33,50,50,"#aaaaaa"],
                      "leg":["post",20,25,22,95,0,100,"#ffffff"],
                      "rail":["rail",20,95,23,99,0,100,"#aaaaaa"],
                      "lid":["disc",20,12,60,14,20,60,"#cccccc"]}}
        original=copy.deepcopy(raw)
        parts=components.prepare(raw,(2,2,2),[])["parts"]
        self.assertEqual(parts["pipe"][0],"roller")
        self.assertEqual(parts["pipe"][5:7],[48.5,51.5])
        self.assertEqual(parts["leg"],raw["parts"]["leg"])
        self.assertEqual(parts["rail"][0],"box")
        self.assertEqual(parts["lid"][0],"post")
        self.assertEqual(original,raw)

    def test_requires_count_and_space(self):
        row={"parts":{"bar":["capsule",1,10,99,30,12,88,"#eeeeee"]},"materials":{"bar":"steel"}}
        self.assertEqual(len(components.prepare(row,(2,1,1),[])["parts"]),1)
        row["depthCopies"]={"bar":2}
        out=components.prepare(row,(2,1,1),[])
        self.assertEqual(out["parts"]["bar_D2"][5:7],[12,32])
        self.assertEqual(out["parts"]["bar"][5:7],[68,88])
        self.assertEqual(out["materials"]["bar_D2"],"steel")
        for n in (True,4,9):
            row["depthCopies"]["bar"]=n
            with self.assertRaises(ValueError):
                components.prepare(row,(2,1,1),[])

    def test_independent_pivots(self):
        def part(x):
            return dict(position=[x,.53,0],shape="box",size=[1,1,1])
        initial={"A__case":part(0),"A__lid":part(2),"Pipe0__bend__1":part(7)}
        parts=components.decorate(initial)
        groups=components.grouped(parts,{"parts":{"A":[]}})
        self.assertEqual(groups["Part_A"]["position"],[1,.5,0])
        self.assertEqual(initial["A__case"]["position"],[0,.53,0])
        for k,v in parts.items():
            parent=groups[groups[k]["parent"]]
            for u,d,t in zip(parent["position"],groups[k]["position"],v["position"]):
                self.assertAlmostEqual(u+d,t)
        self.assertEqual(groups["Pipe0__bend__1"]["parent"],"Part_Pipe0")


@unittest.skipUnless(importlib.util.find_spec("numpy"),"optional survey environment")
class RoofTest(unittest.TestCase):
    def test_require_two_rims_and_roi(self):
        import numpy as np
        points=np.array([[x,y,z] for x in np.linspace(0,3,310) for y in (0,.9,.94,.99,1)
                         for z in (0,1)],dtype="<f4")
        region=(.2,.5)
        faces=roof.strips(np,points,region)
        self.assertTrue(len(faces)>12)
        self.assertGreaterEqual(faces[:,:,0].min(),.6)
        self.assertLessEqual(faces[:,:,0].max(),1.5)
        missing=points.copy()
        missing[missing[:,2]>0,1]=.4
        self.assertFalse(len(roof.strips(np,missing,region)))
        full=np.array([[x,1,z] for x in np.linspace(0,3,310) for z in np.linspace(0,1,50)])
        self.assertFalse(len(roof.strips(np,np.vstack([points,full]),region)))

    def test_measured_prefix_and_transforms(self):
        import numpy as np
        pts=np.array([[x,y,z] for x in np.linspace(0,3,300) for y in (0,.9,.94,.99,1)
                      for z in (0,1)],dtype="<f4")
        img=b"\x89PNG\r\n\x1a\n"+bytes(8)+struct.pack(">II",32,32)+bytes(20)
        data=sfm.glb(np,pts,pts,pts[:,:2],img,"mixed")
        with patch("scene_refine.decode",return_value=(32,32,bytes(4096))):
            out,report=roof.close(data,None,(0,1))
        def binary(raw):
            return raw[28+struct.unpack_from("<I",raw,12)[0]:]
        self.assertTrue(binary(out).startswith(binary(data)))
        self.assertTrue(report["inferred"])
        self.assertEqual(roof.compose.validate_glb(out)["nodes"][1]["name"],"InferredRoof")
        for bad in (out,data.replace(b"Survey",b"Edited"),data[:-4]):
            with self.assertRaises(ValueError):
                roof.close(bad,None,(0,1))
