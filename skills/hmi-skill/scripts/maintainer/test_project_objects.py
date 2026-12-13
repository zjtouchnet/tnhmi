"""Exercise the external object interface across independent Python processes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_project_changes import SCRIPTS, put


class ProjectObjects(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.root = Path(owner.name).resolve()
        self.site = self.root/"line"
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring", self.site)
        self.manifest = self.site/"custom.tnp"
        (self.site/"project.tnp").rename(self.manifest)
        self.page = self.site/"pages/overview.tui"
        self.work = self.root/"job"
        self.work.mkdir()
        self.before = self.snapshot()

    def snapshot(self):
        return {p.relative_to(self.site):p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def run_cli(self, *argv, ok=True):
        run = subprocess.run([sys.executable,"-I","-B",SCRIPTS/"hmi.py",argv[0],self.manifest,*argv[1:]],
                             cwd=self.root, capture_output=True,timeout=40,
                             env={k:v for k,v in os.environ.items() if k!="TN_HMI_DESIGNER_PATH"})
        self.assertEqual(run.returncode,0 if ok else 1,(run.stdout[:600],run.stderr[:260]))
        self.assertNotIn(b"private-test-value",run.stdout)
        return json.loads(run.stdout)

    def flow(self,action,*args,ok=True):
        return self.run_cli("workflow",action,"--work-dir",self.work,*args,ok=ok)

    def prepare(self,revision,operations,ok=True):
        path = self.root/"operations.json"
        put(path,dict(revision=revision,operations=operations))
        return self.flow("prepare","--operations-file",path,ok=ok)

    def test_query_scope_and_cross_file_commit(self):
        index = self.run_cli("objects","--search","压力")
        self.assertGreater(index["total"],1)
        self.assertTrue({"project","widget","history","alarm","page","point","script"} <= index["counts"].keys())
        targets = [dict(kind="widget",pageId="overview",id="title"),
                   dict(kind="point",deviceId="0",id="1001"),
                   dict(kind="alarm",id="alarm_pressure_high"),
                   dict(kind="history",id="pressure_history"),
                   dict(kind="project",id="example.local-monitoring"),
                   dict(kind="page",id="overview")]
        path = self.root/"inspect.json"
        put(path,targets)
        def inspect():
            return self.run_cli("objects","--targets-file",path)
        result = inspect()
        self.assertEqual(result["revision"],index["revision"])
        self.assertEqual([i["target"] for i in result["items"]],targets)
        self.assertEqual(result["items"][-1]["script"],"pages/overview.lua")
        self.assertNotIn("address",result["items"][1]["writable"])
        self.assertTrue({"alarm","history","widget"} <=
                        {l["source"]["kind"] for l in result["items"][1]["links"]["sample"]})
        changes = [dict(text="压力看板",x=60),dict(description="试验压力"),
                   dict(name="压力超限"),dict(name="压力采样"),
                   dict(displayName="监控工程"),dict(displayName="监控页面")]
        ops = [dict(id="op"+str(i),target=t,set=changes[i]) for i,t in enumerate(targets)]
        prep = self.prepare(result["revision"],ops)
        dry = self.flow("plan")
        self.assertEqual(dry["files"],3)
        self.assertEqual(self.snapshot(),self.before)
        applied = self.flow("advance","--work-hash",prep["workHash"])
        self.assertEqual(applied["planHash"],dry["planHash"])
        self.assertEqual(applied["checks"],7)
        for item,values in zip(inspect()["items"],changes):
            for field,value in values.items():
                self.assertEqual(item["fields"][field]["value"],value)
        self.assertFalse(self.flow("advance","--work-hash",prep["workHash"])["written"])
        self.flow("undo")
        self.assertEqual(self.snapshot(),self.before)

    def test_page_boundary_and_stale_revision(self):
        start = self.run_cli("objects","--kind","widget","--page","overview","--limit","2")
        self.assertEqual(start["nextOffset"],2)
        args = ("objects","--kind","widget","--page","overview","--offset","2")
        self.assertEqual(self.run_cli(*args,ok=False)["code"],"revision_required")
        second = self.run_cli(*args,"--revision",start["revision"])
        self.assertFalse({i["target"]["id"] for i in start["items"]} &
                         {i["target"]["id"] for i in second["items"]})
        obj = json.loads(self.page.read_bytes())
        obj["widgets"].reverse()
        put(self.page,obj)
        changed = self.snapshot()
        op = dict(id="m",target=dict(kind="widget",pageId="overview",id="title"),set=dict(text="新标题"))
        self.assertEqual(self.prepare(start["revision"],[op],ok=False)["code"],"stale_workspace")
        self.assertEqual(self.snapshot(),changed)
        self.assertFalse(list(self.work.iterdir()))
        current = self.run_cli("objects","--kind","widget","--page","overview","--id","title")
        prep = self.prepare(current["revision"],[op])
        self.flow("advance","--work-hash",prep["workHash"])
        self.assertEqual(json.loads(self.page.read_bytes())["widgets"][-1]["props"]["text"],"新标题")
        self.flow("undo")
        self.assertEqual(self.snapshot(),changed)

    def test_read_only_and_invalid_batches(self):
        index = self.run_cli("objects")
        self.run_cli("objects","--kind","point","--id","1001",ok=False)
        op = dict(id="a",target=dict(kind="widget",pageId="overview",id="title"),set=dict(text="ok"))
        for target,field in [(dict(kind="point",deviceId="0",id="1001"),"address"),
                             (dict(kind="script",id="overview"),"source"),
                             (dict(kind="widget",pageId="overview",id="title"),"widgetId")]:
            self.prepare(index["revision"],[op,dict(id="b",target=target,set={field:"private-test-value"})],ok=False)
            self.assertFalse(list(self.work.iterdir()))
        self.assertEqual(self.before,self.snapshot())

    def test_conflicting_object_edits_cannot_dispatch_unusable_fragments(self):
        target = dict(kind="widget",pageId="overview",id="title")
        both = [dict(id=k,target=target,set=dict(text=k)) for k in ("alpha","beta")]
        prep = self.prepare(self.run_cli("objects")["revision"],both)
        failure = self.flow("advance","--work-hash",prep["workHash"],ok=False)
        self.assertEqual(failure["code"],"revise_operations")
        self.assertEqual(failure["affected"],["alpha","beta"])
        self.assertNotIn("dispatch",failure)
        self.assertEqual(self.snapshot(),self.before)

    def test_search_matches_static_captions_but_never_password_input(self):
        def find():
            data = self.run_cli("objects","--kind","widget","--search","本地压力监控")
            return [item["target"]["id"] for item in data["items"]]
        self.assertEqual(find(),["title"])
        page = json.loads(self.page.read_bytes())
        page["widgets"][0]["props"]["inputMode"] = "password"
        put(self.page,page)
        self.assertEqual(find(),[])
        page["widgets"][0]["widgetType"] = "edit"
        del page["widgets"][0]["props"]["inputMode"]
        put(self.page,page)
        self.assertEqual(find(),[])

    def test_script_body_and_user_fields_are_not_returned(self):
        self.page.with_suffix(".lua").write_text('-- private-test-value\n',encoding="utf8")
        project = json.loads(self.manifest.read_bytes())
        project["security"]["users"].append(dict(userId="x",userName="private-test-value"))
        put(self.manifest,project)
        before = self.snapshot()
        script = self.run_cli("objects","--kind","script","--id","overview")["items"][0]
        self.assertEqual(script["writable"],[])
        self.assertEqual(self.run_cli("objects","--search","private-test-value")["total"],0)
        self.assertEqual(before,self.snapshot())


if __name__ == "__main__":
    unittest.main()
