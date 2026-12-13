"""Exercise impact, point mapping and the persisted semantic receipt through hmi.py."""
import json
import unittest

import test_project_objects as base
from test_project_changes import put


def point(key):
    return dict(kind="point", deviceId="0", id=key)


class ObjectRoutes(unittest.TestCase):
    snapshot = base.ProjectObjects.snapshot
    run_cli = base.ProjectObjects.run_cli
    flow = base.ProjectObjects.flow
    prepare = base.ProjectObjects.prepare

    def setUp(self):
        base.ProjectObjects.setUp(self)
        self.bus = self.site/"device/local_hmi.json"
        device = json.loads(self.bus.read_bytes())
        for original, key, address in zip(device["points"][:2], ("2009","2010"), ("8","10")):
            name = original["name"] + "New"
            device["points"].append(dict(original, pointId=key, address=address, name=name,
                                         displayName=name, fields=dict(original["fields"], var_name=name)))
        put(self.bus, device)
        put(self.site/"simulation.json", dict(schemaVersion=1, simulations=[]))
        self.lua = self.page.with_suffix(".lua")
        self.lua.write_bytes(b'function readLocal() return ui:readByID("1001") end\n')
        self.before = self.snapshot()

    def test_cross_module_round(self):
        targets = self.root/"targets.json"
        put(targets, [point("1001"), point("1002")])
        query = ("objects","--targets-file",targets,"--impact")
        first = self.run_cli(*query,"--limit","1")
        revision = first["revision"]
        self.assertEqual(first["impact"]["nextOffset"],1)
        self.assertGreater(first["impact"]["writeRisk"]["confirmed"],0)
        self.assertEqual(self.run_cli(*query,"--offset","1",ok=False)["code"],"revision_required")
        rest = self.run_cli(*query,"--offset","1","--revision",revision,"--limit","32")
        self.assertEqual(len(rest["impact"]["items"])+1,first["impact"]["total"])
        self.assertNotIn(first["impact"]["items"][0], rest["impact"]["items"])
        plan = self.run_cli("focus","--request","把点位 1001 改绑到 2009")["plan"]
        suggested = plan["suggestedOperations"]
        self.assertEqual(suggested["revision"],revision)
        self.assertEqual(suggested["operations"][0]["replacement"],point("2009"))
        ops = suggested["operations"] + [dict(id="run",op="points.relink",
                                               target=point("1002"),replacement=point("2010"))]
        prep = self.prepare(revision,ops)
        self.assertTrue(all(t["generated"] for t in prep["tasks"]))
        self.assertTrue(next(t for t in prep["tasks"] if t["id"]=="run")["writeAddressChanged"])
        preview = self.flow("plan")["changeImpact"]
        self.assertTrue(preview["changed"])
        self.assertGreater(preview["writeImpact"]["added"],0)
        self.assertEqual(self.snapshot(),self.before)
        result = self.flow("advance","--work-hash",prep["workHash"])
        self.assertTrue(result["readback"])
        self.assertEqual(result["changeImpact"],preview)
        self.assertEqual(self.flow("status")["changeImpact"],preview)
        self.assertEqual(self.bus.read_bytes(),self.before[self.bus.relative_to(self.site)])
        self.assertIn(b'"2009"',self.lua.read_bytes())
        manifest = json.loads(self.manifest.read_bytes())
        self.assertEqual(str(manifest["events"]["events"][0]["source"]["pointId"]),"2009")
        self.assertEqual(str(manifest["history"]["groups"][0]["points"][0]["pointId"]),"2009")
        self.assertEqual(self.run_cli(*query,"--revision",revision,ok=False)["code"],"stale_workspace")
        self.assertTrue(self.flow("undo")["written"])
        self.assertEqual(self.snapshot(),self.before)

    def test_old_address_caption_is_review_only(self):
        page = json.loads(self.page.read_bytes())
        title = next(w for w in page["widgets"] if w["widgetId"]=="title")
        title["props"]["text"] = "private-test-value LW20 LW2.3 ALW2"
        hint = next(w for w in page["widgets"] if w["widgetId"]=="command_hint")
        hint["props"]["text"] = "private-test-value 运行地址lw 2"
        put(self.page,page)
        before = self.snapshot()
        prep = self.flow("prepare","--goal","把全工程点位 1002 改绑到 2010")
        review = prep["tasks"][0]["captionReview"]
        self.assertEqual(review,dict(code="possible_old_address",count=1,omitted=0,
                                     targets=[dict(kind="widget",pageId="overview",id="command_hint")]))
        self.flow("advance","--work-hash",prep["workHash"])
        saved = json.loads(self.page.read_bytes())["widgets"]
        self.assertEqual(next(w for w in saved if w["widgetId"]=="command_hint"),hint)
        self.flow("undo")
        self.assertEqual(self.snapshot(),before)

    def test_explicit_scope_generates_a_whole_goal(self):
        prep = self.flow("prepare","--goal","把全工程点位 1001 改绑到 2009；把全工程点位 1002 改绑到 2010")
        self.assertEqual([t["generated"] for t in prep["tasks"]],[True,True])
        self.assertEqual(self.snapshot(),self.before)
        result = self.flow("advance","--work-hash",prep["workHash"])
        self.assertTrue(result["changeImpact"]["crossModule"])
        self.flow("undo")
        self.assertEqual(self.snapshot(),self.before)
        self.work = self.root/"local"
        self.work.mkdir()
        scoped = self.flow("prepare","--goal","把点位 1001 改绑到 2009，只改当前页面")
        self.assertFalse(scoped["tasks"][0]["generated"])
        self.assertEqual(self.snapshot(),self.before)

    def test_local_and_global_requests_do_not_mix(self):
        op = dict(id="pressure",op="points.relink",target=point("1001"),replacement=point("2009"))
        local = dict(id="label",target=dict(kind="widget",pageId="overview",id="title"),set=dict(text="A"))
        revision = self.run_cli("objects")["revision"]
        self.assertEqual(self.prepare(revision,[op,local],ok=False)["code"],"mixed_relink")
        self.lua.write_bytes(b'function get(id) return ui:readByID(id) end\n')
        before = self.snapshot()
        revision = self.run_cli("objects")["revision"]
        refused = self.prepare(revision,[op],ok=False)
        self.assertTrue(refused["reasons"])
        natural = self.flow("prepare","--goal","把全工程点位 1001 改绑到 2009",ok=False)
        self.assertEqual(natural["code"],refused["code"])
        self.assertEqual(natural["reasons"],refused["reasons"])
        self.assertEqual(self.snapshot(),before)
        self.assertFalse(list(self.work.iterdir()))
