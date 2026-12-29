"""Offline kit tests. Blender integration lives in tools/scene3d/test_blender_kit.py."""
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scene_kit
from scene_kit_review import decision, similarity


class KitTests(unittest.TestCase):
    def test_prepare_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft, request = Path(tmp)/"recipe.py", Path(tmp)/"request.json"
            draft.write_text("kit.box('Panel',(0,0,1),(1,1,1))\nraise AssertionError('not executed')", "utf8")
            args = SimpleNamespace(draft=draft, out=request, owner="equipment", revision="current")
            self.assertFalse(scene_kit.run(args)["reviewed"])
            with self.assertRaises(FileExistsError):
                scene_kit.run(args)
            draft.write_text("kit.bolts('B',(0,0,1),.2,8)\n"*2, "utf8")
            with self.assertRaisesRegex(ValueError, "Duplicate part B at lines 1, 2"):
                scene_kit.assemble(draft)
            draft.write_text("import bpy", "utf8")
            with self.assertRaises(ValueError):
                scene_kit.assemble(draft)

    def test_compare(self):
        port = dict(name="feed",dn=65,p=[0,1,0],n=[0,0,1])
        old = dict(reference="same",ports=[port],required=["shaft"],names=["shaft"],
                   unseen=[],detached=["cover"],errors=[],silhouette=.9)
        better = dict(old,detached=[])
        self.assertEqual(decision(better,old)[0],"candidate")
        self.assertEqual(decision(old,old)[0],"retain")
        for change in (dict(names=[]),dict(ports=[]),dict(ports=[dict(port,dn=40)]),
                       dict(unseen=["shaft"]), dict(silhouette=.89),dict(errors=["checkBasePlane"])):
            self.assertEqual(decision(dict(better,**change),old)[0],"retain")
        with self.assertRaises(ValueError):
            decision(dict(better,reference="other"),old)

    def test_shape(self):
        profile = dict(mask=[3,2], aspect=1)
        self.assertEqual(similarity(profile,profile),1)
        self.assertLess(similarity(profile,dict(profile,aspect=2)),1)
        self.assertLess(similarity(profile,dict(profile,mask=[2,2])),1)


if __name__ == "__main__":
    unittest.main()
