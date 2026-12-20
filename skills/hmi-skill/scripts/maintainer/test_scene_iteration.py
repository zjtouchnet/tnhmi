"""Review handoff invariants for photo-based scenes."""
import copy
import argparse
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scene_iteration as loop


def part(x=1):
    return ["box",x,10,90,100,0,100,"#ABCDEF"]


class IterationTests(unittest.TestCase):
    def test_short_sharing_violation_does_not_discard_work_or_replace_existing(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            src,out=Path(tmp)/"work",Path(tmp)/"new"
            src.mkdir()
            (src/"completed").touch()
            error=PermissionError("directory busy")
            error.winerror=5
            rename=Path.rename
            calls=[]
            def occupied_once(path,target):
                calls.append(path)
                if len(calls)==1:
                    raise error
                return rename(path,target)
            with patch.object(Path,"rename",occupied_once):
                loop.compose.move_new_folder(src,out)
            self.assertEqual(len(calls),2)
            self.assertTrue((out/"completed").is_file())
            src.mkdir()
            with self.assertRaisesRegex(ValueError,"already exists"):
                loop.compose.move_new_folder(src,out)
            self.assertTrue(src.exists() and (out/"completed").is_file())
            with patch.object(Path,"rename",side_effect=error) as blocked:
                with self.assertRaises(PermissionError):
                    loop.compose.move_new_folder(src,Path(tmp)/"denied")
                self.assertEqual(blocked.call_count,5)

    def test_check_only_uses_no_renderer_or_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            table=root/"devices.csv"
            table.write_text("设备编号,设备名称\nA,Unit\n",encoding="utf-8")
            seed=root/"seed.json"
            images=[]
            for name,view in (("one.jpg","front"),("two.jpg","detail")):
                (root/name).write_bytes(b"not an image")
                obj=dict(id="A",view=view,assembly="freeform",box=[0,0,1,1],regions={"body":[.1,.1,.8,.9]})
                if view=="front":
                    obj["parts"]={"body":part(),"pad":["box",92,20,99,30,10,90,"#556677"]}
                images.append(dict(image=name,objects=[obj]))
            seed.write_text(json.dumps(dict(images=images)),encoding="utf8")
            parser=argparse.ArgumentParser()
            loop.add_arguments(parser)
            args=parser.parse_args([str(root/"candidate"),str(table),str(root/"one.jpg"),str(root/"two.jpg"),
                                   "--observations",str(seed),"--check-only","--designer",str(root/"absent.exe")])
            before=set(root.iterdir())
            data=loop.run(args)
            self.assertFalse(data["rendered"])
            self.assertTrue(data["estimated"])
            self.assertEqual(data["checks"]["A"]["groups"],2)
            self.assertEqual(before,set(root.iterdir()))

    def test_partial_crossing_of_long_landmark(self):
        parts=dict(rail__body=dict(shape="box",position=[0,.5,0],size=[1,.2,.1]),
                   bar__body=dict(shape="box",position=[0,.5,.15],size=[.22,1,.2]))
        master=dict(view="front",regions={"rail":[0,0,1,1]},parts={"rail":["box"],"bar":["box"]})
        self.assertEqual(loop.assembly_check(parts,master)["hiddenLandmarks"],
                         [dict(part="rail",possibleCover="bar",partial=True,frontOffsetMm=200)])
        parts["bar__body"]["position"][0]=.38
        self.assertNotIn("hiddenLandmarks",loop.assembly_check(parts,master))

    def test_front_landmarks_blocked_even_in_one_connected_group(self):
        master=dict(view="front",regions={"dial":[0,0,1,1]},parts={"dial":["disc"],"body":["box"]})
        parts=dict(body__body=dict(shape="box",position=[0,.5,0],size=[1,1,.3]),
                   dial__rim=dict(shape="cylinder",position=[0,.5,-.16],size=[.1,.1,.1]))
        check=loop.assembly_check(parts,master)
        self.assertEqual(check["groups"],1)
        self.assertEqual(check["hiddenLandmarks"],[dict(part="dial",possibleCover="body")])
        master["camera"]=[45,10]
        self.assertNotIn("hiddenLandmarks",loop.assembly_check(parts,master))
        master["camera"]=[0,0]
        parts["dial__rim"]["position"][2]=.16
        self.assertNotIn("hiddenLandmarks",loop.assembly_check(parts,master))

    def test_opening_cover_respects_orientation_and_small_fittings(self):
        for kind,axis in (("cup",1),("cupX",0),("ductZ",2)):
            master=dict(parts={"c":[kind]},profiles={"c":[[0,70,65],[55,100,100],[100,80,90]]})
            shell=dict(shape="mesh",size=[1]*3,position=[0]*3,vertices=[[-.5]*3,[.5]*3])
            cover=dict(shape="box",size=[1]*3,position=[0]*3)
            cover["size"][axis]=.02
            cover["position"][axis]=.5
            parts={"c__shell":shell,"cover":cover}
            self.assertEqual(loop.assembly_check(parts,master)["openingWarnings"],
                             [dict(part="c",end=100,possibleCover="cover")])
            cover["position"][axis]=.45
            self.assertIn("openingWarnings",loop.assembly_check(parts,master))
            cover["position"][axis]=.25
            self.assertNotIn("openingWarnings",loop.assembly_check(parts,master))
            cover["position"][axis]=-.5
            self.assertEqual("openingWarnings" in loop.assembly_check(parts,master),kind=="ductZ")
            cover["position"][axis]=.5
            cover["size"][(axis+1)%3]=.1
            self.assertNotIn("openingWarnings",loop.assembly_check(parts,master))

    def setUp(self):
        self.state=dict(ticket="t",objects={k:dict(photos=[k+".jpg"],
            candidate=dict(geometry=dict(parts=dict(body=part()))),
            retained=dict(geometry=dict(parts=dict(body=part(2))))) for k in ("A","B")})
        self.reply=dict(ticket="t",objects={k:dict(pick="candidate" if k=="A" else "retained",
            photos=[k+".jpg"],finding="observed difference") for k in ("A","B")})
        self.seed=dict(images=[dict(image=k+".jpg",objects=[dict(id=k,assembly="freeform",
            box=[0,0,1,1],regions={"body":[.2,.2,.8,.8]},parts=dict(body=part()))]) for k in ("A","B")])
        self.seed["images"].append(dict(image="plan.png",objects=[dict(id="A",box=[0,0,.4,.4])]))

    def test_guard_is_per_object_and_patch_keeps_its_basis(self):
        a,b=self.state["objects"].values()
        for item in (a,b):
            item["candidate"].update(edgeDistance=2.6,mesh="new")
            item["retained"].update(edgeDistance=2.2,mesh="old")
        b["candidate"]["edgeDistance"]=2
        self.reply["objects"]["B"]["pick"]="candidate"
        chosen,_=loop.apply_review(self.state,self.reply,True)
        self.assertEqual([chosen[k]["mesh"] for k in ("A","B")],["old","new"])
        self.reply["objects"]["A"]["materials"]={"body":"paint"}
        chosen,changes=loop.apply_review(self.state,self.reply,False)
        self.assertEqual(chosen["A"]["mesh"],"old")
        self.assertEqual(changes["A"],dict(parts={"body":part()},materials={"body":"paint"}))
        self.assertEqual(loop.merge(self.seed,chosen,changes)["images"][0]["objects"][0]["materials"],{"body":"paint"})
        self.assertEqual(loop.selection(a,"candidate")["regressions"],["edgeDistance"])

    def test_new_gaps_or_side_view_regression_veto_better_average(self):
        prev=dict(edgeDistance=2,angleDistance=1,check=dict(groups=1,lowestYmm=0))
        new=dict(edgeDistance=1.8,angleDistance=1.2,check=dict(groups=2,lowestYmm=-9,portWarnings=["1"]))
        self.assertEqual(loop.regressions(new,prev),["angleDistance","groups","lowestYmm","portWarnings"])
        self.assertFalse(loop.regressions(prev,prev))

    def test_retained_and_patch_do_not_mutate_seed(self):
        old=copy.deepcopy(self.seed)
        self.reply["objects"]["B"]["parts"]={"foot":part(7)}
        chosen,changes=loop.apply_review(self.state,self.reply,False)
        doc=loop.merge(self.seed,chosen,changes)
        self.assertEqual(self.seed,old)
        self.assertEqual(doc["images"][-1],old["images"][-1])
        masters=[pic["objects"][0] for pic in doc["images"][:2]]
        self.assertEqual(masters[0]["parts"],dict(body=part()))
        self.assertEqual(masters[1]["parts"],dict(body=part(2),foot=part(7)))
        self.assertNotIn("foot",chosen["B"]["geometry"]["parts"])

    def test_stale_partial_and_crossed_photos(self):
        for field,value in [("photos",["B.jpg"]),("photos",[]),("pick","other"),("finding",""),("camera",[1,1])]:
            data=copy.deepcopy(self.reply)
            data["objects"]["A"][field]=value
            with self.assertRaises(ValueError):
                loop.apply_review(self.state,data,True)
        del self.reply["objects"]["A"]
        with self.assertRaisesRegex(ValueError,"each equipment"):
            loop.apply_review(self.state,self.reply,True)
        self.reply["ticket"]="z"
        with self.assertRaisesRegex(ValueError,"stale"):
            loop.apply_review(self.state,self.reply,True)

    def test_assembly_clearance_uses_rotation_and_real_mesh_bounds(self):
        bodies=dict(base=dict(shape="box",size=[1,.1,.4],position=[0,.05,0]),
                    post=dict(shape="cylinder",size=[.4,.05,.05],position=[0,.3,0],rotation=[0,0,90]),
                    pipe=dict(shape="mesh",position=[0,.55,0],vertices=[[0,0,0],[.1,.02,.01]]))
        before=copy.deepcopy(bodies)
        result=loop.assembly_check(bodies)
        self.assertEqual(result["groups"],2)
        self.assertEqual(result["lowestYmm"],0)
        self.assertEqual(result["separations"],[dict(part="pipe",nearest="post",gapMm=50)])
        self.assertEqual(bodies,before)
        bodies["pipe"]["position"][1]=.502
        self.assertEqual(loop.assembly_check(bodies)["groups"],1)

    def test_refuse_broken_patch_and_hidden_final_edit(self):
        with self.assertRaisesRegex(ValueError,"No geometry"):
            loop.apply_review(self.state,self.reply,False)
        self.reply["objects"]["A"]["parts"]={"body":None,"other":part()}
        with self.assertRaises(ValueError):
            loop.apply_review(self.state,self.reply,True)
        with self.assertRaisesRegex(ValueError,"Unmatched region"):
            loop.merge(self.seed,*loop.apply_review(self.state,self.reply,False))

    def test_different_input_same_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            args=SimpleNamespace(table=p/"table.csv",observations=p/"seed.json",layout=None,
                                 title="demo",photos=[p/"a.jpg"],page_size=20,layout_width=3)
            for f in [args.table,args.observations,*args.photos]:
                f.write_bytes(b"old")
            old=loop.sources(args)
            args.photos[0].write_bytes(b"new")
            self.assertNotEqual(old,loop.sources(args))
            args.photos[0].unlink()
            with self.assertRaises(ValueError):
                loop.sources(args)

    def test_ticket_rejects_modified_receipt_and_preserves_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            args=SimpleNamespace(directory=p/"fresh",table=p/"table.csv",observations=p/"seed.json",
                  layout=None,title="demo",photos=[],page_size=20,previous=p,reply=p/"reply.json",
                  prior_review=None,refine_rounds=0,finish=True,layout_width=4)
            args.table.write_text("empty")
            args.observations.write_text(json.dumps(self.seed))
            args.reply.write_text(json.dumps(self.reply))
            (p/"request.json").write_text(json.dumps(self.state))
            with self.assertRaisesRegex(ValueError,"source changed"):
                loop.run(args)
            self.assertFalse(args.directory.exists())
            args.directory.mkdir()
            with self.assertRaisesRegex(ValueError,"unused directory"):
                loop.run(args)
