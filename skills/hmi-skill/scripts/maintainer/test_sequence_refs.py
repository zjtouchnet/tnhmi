"""Generated identities are local to the production step and native page."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hmi_tasks as io
from sequence_refs import resolve


class SequenceReferences(unittest.TestCase):
    def setUp(self):
        self.prior = {"panels":dict(
            operations=[dict(id=name,op="addWidget",target=dict(kind="page",id=name)) for name in ("left","right")],
            tasks=[dict(operationIds=[name],tempRefMap={"pv":"lc"+str(i)})
                   for i,name in enumerate(("left","right"),1)])}
        self.target = dict(kind="widget",pageId="right",fromStep="panels",tempRef="pv")

    def test_scoped_reuse_preserves_point(self):
        op = dict(id="caption",op="bindRead",target=self.target,point=dict(kind="point",id="1001",deviceId="0"))
        new, = resolve([op],self.prior)
        self.assertEqual(new["target"],dict(kind="widget",pageId="right",id="lc2"))
        self.assertEqual(new["point"],op["point"])
        self.assertIn("tempRef",op["target"])

    def test_ambiguous_or_inconsistent_reference_rejected(self):
        for patch in (dict(id="lc1"),dict(pageId="LEFT"),dict(fromStep="future"),dict(tempRef="missing")):
            with self.assertRaises(io.TaskError):
                resolve([dict(op="bindRead",target=dict(self.target,**patch))],self.prior)
        self.prior["panels"]["tasks"].append(dict(operationIds=["right"],tempRefMap={"pv":"lc3"}))
        with self.assertRaises(io.TaskError):
            resolve([dict(op="bindRead",target=self.target)],self.prior)
