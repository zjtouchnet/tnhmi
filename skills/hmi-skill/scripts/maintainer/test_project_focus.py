"""Behavior of the isolated command line, cache and dependency graph."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_project_changes import build, put, SCRIPTS
import hmi_tasks as io
import project_index


class FocusTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.temp = Path(folder.name).resolve()
        self.site = self.temp/"project"
        self.manifest = build(self.site,3)
        self.device = self.site/"device/local_hmi.json"
        self.page = self.site/"pages/home.tui"
        self.cache = ("--cache-dir",self.temp)

    def cli(self,*args,ok=True,command="focus"):
        run = subprocess.run([sys.executable,"-I","-B",SCRIPTS/"hmi.py",command,
                              self.manifest,*args],cwd=self.temp,capture_output=True,timeout=40)
        self.assertEqual(run.returncode,0 if ok else 1,(run.stdout[:650],run.stderr[:500]))
        self.assertNotIn(b"keep-private",run.stdout)
        return json.loads(run.stdout)

    def snapshot(self):
        return {p:p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def test_hash_based_reuse_and_global_resolution(self):
        before = self.snapshot()
        args = ("--point","1001","--depth","1",*self.cache)
        cold = self.cli(*args)
        self.assertEqual(cold["index"]["reused"],0)
        self.assertEqual(cold["revision"],self.cli(command="impact")["revision"])
        self.assertEqual(sum("viaAddress" in row for row in cold["matches"]),3)
        self.assertEqual(cold["total"],4)
        self.assertEqual(len(cold["sourceHashes"]),5)
        for path, digest in cold["sourceHashes"].items():
            self.assertEqual(digest,io.sha((self.site/path).read_bytes()))
        warm = self.cli(*args)
        self.assertEqual(warm["index"]["extracted"],0)
        self.assertEqual(warm["matches"],cold["matches"])
        self.assertEqual(self.snapshot(),before)
        index = next(self.temp.glob("hmi-focus-*.json"))
        self.assertNotIn(b"keep-private",index.read_bytes())
        stat = self.device.stat()
        device = io.read_json(self.device)
        device["points"][0]["address"] = "4"
        put(self.device,device)
        os.utime(self.device,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        self.assertEqual(stat.st_size,self.device.stat().st_size)
        self.cli(*args,"--revision",cold["revision"],ok=False)
        refreshed = self.cli(*args)
        self.assertEqual(refreshed["index"]["extracted"],1)
        self.assertEqual(refreshed["total"],1)
        self.assertEqual(refreshed["matches"][0]["path"],"pages/home.lua")
        self.assertEqual(self.cli(*args[:-2])["matches"],refreshed["matches"])

    def test_moved_page_does_not_inherit_old_script_and_pagination_is_stable(self):
        first = self.cli(*self.cache,"--point","1001","--depth","1","--limit","2")
        second = self.cli(*self.cache,"--point","1001","--depth","1","--limit","2",
                          "--offset",str(first["nextOffset"]),"--revision",first["revision"])
        self.assertEqual(first["matches"]+second["matches"],
                         self.cli("--point","1001","--depth","1")["matches"])
        self.page.rename(self.site/"pages/area/renamed.tui")
        moved = self.cli(*self.cache,"--point","1001","--depth","1")
        self.assertEqual((moved["index"]["extracted"],moved["index"]["removed"]),(1,1))
        lua = next(r for r in moved["matches"] if r["path"].endswith(".lua"))
        self.assertTrue(lua["review"])
        self.assertNotEqual(lua["source"].get("id"),"home")

    def test_duplicate_address_requires_review(self):
        doc = io.read_json(self.device)
        doc["points"][1]["address"] = "0"
        put(self.device,doc)
        result = self.cli("--device","0","--point","2002","--depth","1")
        self.assertEqual(result["total"],3)
        self.assertTrue(all(r["review"] and r["resolution"]=="ambiguous" for r in result["matches"]))

    def test_cyclic_page_navigation_and_dynamic_script_locations(self):
        path = self.site/"pages/area/unit_1.lua"
        path.write_bytes(b'ui:openDialog("home")\n'+b'ui:readByID(getPoint())\n'*20)
        self.page.with_suffix(".lua").write_bytes(b'ui:openDialog("unit_1")\n')
        result = self.cli("--page","home","--depth","3")
        links = [r for r in result["matches"] if r["path"].endswith(".lua") and r["relation"]=="navigate"]
        self.assertEqual([(r["source"]["id"],r["target"]["id"]) for r in links],
                         [("unit_1","home"),("home","unit_1")])
        self.assertEqual(result["summary"]["reviewCounts"]["luaDynamicPoint"],20)
        rows = self.cli("--review-code","luaDynamicPoint")["matches"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["count"],20)
        self.assertLessEqual(len(rows[0]["examples"][0]["lines"]),3)

    def test_natural_language_preview_matches_actual_relink(self):
        before = self.snapshot()
        result = self.cli("--request","把点位 1001 改绑到 2002")
        self.assertEqual(result["plan"]["suggestedMapping"],{"1001":"2002"})
        mapping = self.temp/"points.json"
        put(mapping,{"1001":"2002"})
        reference = self.cli("--mapping-file",mapping,command="relink")
        for key in ("changes","total","integrity"):
            self.assertEqual(result["plan"]["projectWidePreview"][key],reference[key])
        self.assertEqual(before,self.snapshot())
        self.page.with_suffix(".lua").write_bytes(b'ui:readByID(dynamic())')
        blocked = self.cli("--request","把点位 1001 改绑到 2002")
        self.assertNotIn("suggestedMapping",blocked["plan"])
        self.assertFalse(blocked["plan"]["projectWidePreview"]["success"])

    def test_ambiguous_unknown_and_explicit_selection(self):
        result = self.cli("--request","查找控件 description_label")
        self.assertEqual(result["plan"]["status"],"ambiguous")
        self.assertEqual(result["matches"],[])
        self.assertEqual(self.cli("--widget","description_label","--page","unit_1")["plan"]["status"],"matched")
        self.assertEqual(self.cli("--point","88888")["plan"]["status"],"unresolved")
        self.assertEqual(self.cli("--list-kind","page")["total"],3)

    def test_template_links_are_rejoined_when_project_identity_changes(self):
        folder = self.site/".tn-ai/templates"
        folder.mkdir(parents=True)
        entry = io.read_json(self.manifest)
        put(folder/"unit_1.json",dict(projectId=entry["projectId"],pageId="unit_1",
            template="home",sources={"PV":"2002"}))
        args = ("--point","2002","--depth","2",*self.cache)
        result = self.cli(*args)
        self.assertEqual(result["total"],3)
        self.assertEqual({r["depth"] for r in result["matches"]},{1,2})
        put(self.manifest,dict(entry,projectId="another"))
        new = self.cli(*args)
        self.assertEqual(new["index"]["extracted"],1)
        self.assertEqual(new["total"],0)
        self.assertEqual(new["summary"]["reviewCounts"]["unmatchedTemplate"],1)

    def test_named_project_paths_with_no_cache_or_raw_connection_values(self):
        doc = io.read_json(self.manifest)
        doc["paths"].update(pages="assets/site",devices="data")
        (self.site/"assets").mkdir()
        self.page.parent.rename(self.site/"assets/site")
        device = io.read_json(self.device)
        device["connection"] = {"private":"keep-private"}
        put(self.device,device)
        self.device.parent.rename(self.site/"data")
        put(self.manifest,doc)
        now = self.snapshot()
        first = self.cli("--point","1001","--depth","1")
        self.assertFalse(first["index"]["cacheEnabled"])
        self.assertFalse(list(self.temp.glob("hmi-focus-*.json")))
        self.assertEqual(first["total"],4)
        self.assertTrue(all(r["path"].startswith("assets/site/") for r in first["matches"]))
        again = self.cli("--point","1001","--depth","1",*self.cache)
        self.assertEqual(first["matches"],again["matches"])
        self.assertNotIn(b"keep-private",next(self.temp.glob("hmi-focus-*.json")).read_bytes())
        self.assertEqual(now,self.snapshot())

    def test_catalog_only_changes_invalidate_extracted_edges(self):
        args = SimpleNamespace(project=self.site,cache_dir=self.temp,revision=None,command="focus")
        version, _, _ = project_index.read(args)
        action_catalog = io.SKILL/"catalogs/config/interaction_actions_v2.json"
        read = Path.read_bytes
        def changed(path):
            return read(path)+(b" " if path==action_catalog else b"")
        with patch.object(Path,"read_bytes",changed):
            revision, _, stats = project_index.read(args)
        self.assertEqual(version,revision)
        self.assertEqual(stats["extracted"],stats["files"])
        self.assertGreater(stats["files"],0)

    def test_cache_protection_and_interrupted_save(self):
        self.cli("--cache-dir",self.site,ok=False)
        self.cli(*self.cache)
        index = next(self.temp.glob("hmi-focus-*.json"))
        index.write_bytes(b'{"unrelated":true}')
        self.cli(*self.cache,ok=False)
        self.assertEqual(index.read_bytes(),b'{"unrelated":true}')
        (self.site/".hmi-task.lock").write_bytes(b"busy")
        self.assertEqual(self.cli(ok=False)["code"],"project_busy")

    def test_concurrent_mutation_never_publishes_index(self):
        original = project_index.extract
        def change(name,kind,data):
            result = original(name,kind,data)
            if kind=="lua":
                self.device.write_bytes(self.device.read_bytes()+b" ")
            return result
        args = SimpleNamespace(project=self.site,cache_dir=self.temp,revision=None,command="focus")
        with patch.object(project_index,"extract",side_effect=change):
            with self.assertRaisesRegex(ValueError,"changed during"):
                project_index.read(args)
        self.assertFalse(list(self.temp.glob("hmi-focus-*.json")))


if __name__=="__main__":
    unittest.main()
