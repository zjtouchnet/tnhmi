"""The reconstruction path must not break normal offline generation."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_create as create
import scene_sfm as sfm


class CaptureTest(unittest.TestCase):
    def test_recognise_bad_reconstruction(self):
        log="Registered images: 16\nPoints: 1050\nMean reprojection error: 0.482px\nMean track length: 3.05"
        for key,bad in (("16","11"),("1050","40"),("0.482","2.19"),("3.05","1.97")):
            with self.assertRaises(ValueError):
                sfm.qualify(dict(uniquePhotos=20),log.replace(key,bad))
        d=dict(uniquePhotos=20)
        sfm.qualify(d,log)
        self.assertEqual(d["registered"],16)

    def test_captures_no_shell_no_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"Pump 1"
            a.mkdir()
            with self.assertRaises(ValueError):
                sfm.equipment_folders([a,a])
            for i in range(12):
                (a/f"capture{i}.jpg").write_bytes(b"\xff\xd8\xffabc")
            with patch.object(sfm,"executable",side_effect=AssertionError):
                info=sfm.capture(a,Path(tmp)/"single.glb","1","mixed")
            self.assertFalse(info["selected"])
            self.assertEqual(info["fallback"],"insufficientDistinctViews")
            self.assertFalse((a.parent/"single.glb").exists())

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional numerical runtime")
    def test_orbit_and_footprint(self):
        import numpy as np
        angles=np.arange(36)*np.pi/18
        dirs=np.stack((np.sin(angles),np.zeros_like(angles),np.cos(angles)),axis=1)
        up=np.array([0,1,0])
        r=np.stack((np.cross(up,dirs),np.tile(-up,(len(dirs),1)),-dirs),axis=1)
        origin,axes=sfm.orientation(np,dirs*2+up,r)
        self.assertTrue(np.allclose(origin,up))
        self.assertAlmostEqual(np.linalg.det(axes),1.)
        with self.assertRaises(ValueError):
            sfm.orientation(np,dirs[:10],r[:10])
        pts=np.repeat([[x*.04,.1,z*.04] for x in range(-15,15) for z in range(-5,5)],8,axis=0)
        _,keep=sfm.cluster(np,np.vstack((pts,[1,0,1])),2)
        self.assertTrue(keep[:-1].all())
        self.assertFalse(keep[-1])

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional numerical runtime")
    def test_material_and_texture_packing(self):
        import numpy as np
        points=np.array([[0,0,0],[1,0,0],[0,1,0]])
        data=sfm.glb(np,points,np.tile([0,0,1],(3,1)),points[:,:2],b"texture","steel")
        doc=create.compose.validate_glb(data)
        self.assertEqual(doc["materials"][0]["pbrMetallicRoughness"]["metallicFactor"],.74)
        self.assertNotIn("uri",doc["images"][0])
        self.assertEqual(doc["accessors"][0]["max"],[1.,1.,0.])

    @unittest.skipUnless(os.environ.get("TN_HMI_DESIGNER_PATH"),"native designer required")
    def test_fallback_uses_existing_asset_and_gallery(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            parser=argparse.ArgumentParser()
            create.add_arguments(parser)
            (base/"A").mkdir()
            (base/"B").mkdir()
            (base/"x.csv").write_text("设备编号,设备名称,型号\nA,M1,M\nB,M2,A01-01\n",encoding="utf8")
            (base/"A.glb").write_bytes(create.mesh(None,{"unit":dict(shape="box",position=[0,.5,0],
                                                          size=[1,1,1],color="#889999")}))
            args=parser.parse_args([str(base/"out"),str(base/"x.csv"),"--reconstruct","--asset",
                                    str(base/"A.glb"),"--scan",str(base/"A"),"--scan",str(base/"B")])
            with patch.object(sfm,"executable",side_effect=AssertionError):
                info=create.run(args)
            records=json.loads(Path(info["review"]).read_bytes())["objects"]
            self.assertEqual([o["origin"] for o in records],["asset","gallery"])
            self.assertNotIn("photogrammetry",records[0])
            self.assertEqual(records[1]["photogrammetry"]["fallback"],"insufficientCaptureViews")
            self.assertIn("unusedCapture:A",info["warnings"])
