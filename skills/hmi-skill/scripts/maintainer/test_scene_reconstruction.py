"""The optional reconstruction path must not alter the legacy photo and assembly routes."""
import argparse
import collections
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_create as create
import scene_reconstruction as recon


def cad():
    a,b,c,d=(0,0,0),(1000,0,0),(0,500,0),(0,0,750)
    return bytes(80)+struct.pack("<I",4)+b"".join(
        struct.pack("<12fH",0,0,0,*p,*q,*r,0) for p,q,r in ((a,c,b),(a,b,d),(a,d,c),(b,c,d)))


class ReconstructionTests(unittest.TestCase):
    def test_no_automatic_dependency_or_stale_baseline(self):
        parser=argparse.ArgumentParser()
        create.add_arguments(parser)
        with tempfile.TemporaryDirectory() as tmp:
            args=parser.parse_args([tmp+"/out","items.csv"])
            self.assertFalse(args.reconstruct)
            args.reconstruct=True
            args.refine_rounds=4
            with self.assertRaisesRegex(ValueError,"already compares"):
                create.run(args)

    def test_no_unverified_model_is_executed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"model.onnx"
            with patch.object(recon,"model_path",return_value=path):
                missing=recon.Engine()
                self.assertEqual(missing.reconstruct({},[],{},None)[1]["fallback"],"missingDepthModel")
                path.write_bytes(b"untrusted")
                engine=recon.Engine()
                engine.open()
                self.assertIsNone(engine.session)
                self.assertEqual(engine.problem,"unverifiedDepthModel")

    def test_cad_scale_and_invalid_mesh(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"motor.stl"
            p.write_bytes(cad())
            part=recon.read_stl(p)["CAD"]
            self.assertEqual(part["size"],[1,.75,.5])
            self.assertEqual(part["position"],[0,.375,0])
            self.assertEqual(len(part["indices"]),12)
            with self.assertRaises(ValueError):
                recon.assets([p,p])
            for data in (cad()[:-1],cad()[:96]+struct.pack("<f",float("nan"))+cad()[100:]):
                p.write_bytes(data)
                with self.assertRaises(ValueError):
                    recon.read_stl(p)

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional numerical runtime")
    def test_volume_closed_and_sensitive_to_the_other_view(self):
        import numpy as np
        y,x=np.mgrid[-1:1:31j,-1:1:31j]
        d=(x*x+y*y)/2
        part=dict(shape="box",position=[0,1,0],size=[2,1,.8],color="#ABBCDE")
        a=([0,0],d,"a")
        b=([75,12],1-d,"b")
        result=recon.carve(np,part,[a,b])
        self.assertNotEqual(result,recon.carve(np,part,[a]))
        self.assertEqual(result,recon.carve(np,part,[b,a]))
        self.assertEqual(part["shape"],"box")
        pts=np.array(result["vertices"])
        self.assertTrue(np.allclose(np.ptp(pts,axis=0),part["size"]))
        edges=collections.Counter()
        it=iter(result["indices"])
        for i,j,k in zip(it,it,it):
            self.assertEqual(len({i,j,k}),3)
            edges.update(((i,j),(j,k),(k,i)))
        self.assertTrue(all(edges[b,a]==n==1 for (a,b),n in edges.items()))

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional numerical runtime")
    def test_diagonal_contact_cannot_export_a_four_face_edge(self):
        import numpy as np
        field=np.ones((7,7,7))
        field[2,2,2:5]=field[3,3,2:5]=-1
        vertices,indices=recon.nets(np,field,np.ones(3))
        self.assertFalse(recon.closed(np,vertices,indices))
        safe=recon.regularize(np,field)
        vertices,indices=recon.nets(np,safe,np.ones(3))
        self.assertTrue(recon.closed(np,vertices,indices))
        self.assertFalse(recon.closed(np,vertices,indices[:-3]))
        self.assertFalse(recon.closed(np,vertices,indices+indices[:3]))
        self.assertTrue((safe[0]>0).all())

    def test_relative_glb_uses_resolved_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"new"
            relative=Path("Exact.glb")
            with patch.object(create.compose,"load_model",return_value=b"payload") as read:
                spec,_=create.make_model(None,path,("asset",relative),{})
            read.assert_called_once_with(Path.cwd().resolve(),"Exact.glb")
            self.assertEqual(spec,"new.glb")
            self.assertEqual((Path(tmp)/spec).read_bytes(),b"payload")

    def test_name_pairing_has_no_prefix_guess(self):
        catalog=create.index_catalog([])
        item=dict(id="K",evidence=[])
        photos={"k_front.jpg":None,"k_side.jpg":None,"k2.jpg":None}
        self.assertEqual(create.model_key(item,photos,catalog,True),("photo","k_front.jpg"))
        self.assertEqual(create.model_key(item,photos,catalog),("placeholder",""))
        with self.assertRaises(ValueError):
            create.model_key(item,{**photos,"k.png":None},catalog,True)

    @unittest.skipUnless(os.environ.get("TN_HMI_DESIGNER_PATH"),"native designer required")
    def test_cad_and_glb_in_one_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            table=folder/"items.csv"
            table.write_text("设备编号,设备名称,型号\nA,Valve,V\nB,Body,D\n",encoding="utf8")
            asset=folder/"A.stl"
            asset.write_bytes(cad())
            glb=folder/"D.glb"
            glb.write_bytes(create.mesh(None,recon.read_stl(asset)))
            parser=argparse.ArgumentParser()
            create.add_arguments(parser)
            args=parser.parse_args([str(folder/"case"),str(table),"--reconstruct",
                                    "--asset",str(asset),"--asset",str(glb)])
            with patch.object(recon.Engine,"open",side_effect=AssertionError):
                report=create.run(args)
            self.assertEqual(report["placeholders"],0)
            records=json.loads(Path(report["review"]).read_bytes())["objects"]
            self.assertEqual([o["origin"] for o in records],["asset","asset"])
            self.assertNotIn(tmp,json.dumps(records))
            self.assertTrue((args.directory/"assets/3d"/(hashlib.sha256(glb.read_bytes()).hexdigest()+".glb")).exists())
            with self.assertRaises(ValueError):
                create.run(args)

