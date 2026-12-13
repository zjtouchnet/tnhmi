"""Offline whole-project transactions through the real portable CLI and file lock."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import file_round
import hmi
import hmi_tasks as io


def put(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf8")


def build(site, pages=1):
    """An arbitrary entry, nested pages, a paired script and two compatible points."""
    shutil.copytree(SCRIPTS.parent/"assets/starter", site)
    entry = site/"line.tnp"
    (site/"project.tnp").rename(entry)
    bus = site/"device/local_hmi.json"
    device = io.read_json(bus)
    second = dict(device["points"][0], pointId="2002", address="2", name="next_value",
                  displayName="Next", fields=dict(device["points"][0]["fields"],var_name="next_value"))
    device["points"].append(second)
    put(bus, device)
    doc = io.read_json(site/"pages/home.tui")
    doc["widgets"][1]["props"]["readDevice"] = dict(enabled=True,deviceId="0",segment="LW",
        address="0",type="UINT16",length=1,bitStart=-1)
    put(site/"pages/home.tui", doc)
    (site/"pages/home.lua").write_text(
        '-- keep-private\nfunction onClicktitle_label()\n  ui:readByID("1001")\nend\n', encoding="utf8")
    if pages>1:
        (site/"pages/area").mkdir()
        for i in range(1,pages):
            put(site/f"pages/area/unit_{i}.tui", dict(doc, ui_code=f"unit_{i}"))
    return entry


class ProjectRounds(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.folder = Path(owner.name).resolve()
        self.site = self.folder/"line"
        self.entry = build(self.site)
        self.page = self.site/"pages/home.tui"
        self.script = self.page.with_suffix(".lua")
        self.device = self.site/"device/local_hmi.json"
        self.plan = self.folder/"plan.json"
        self.receipt = self.folder/"saved.json"
        self.mapping = self.folder/"mapping.json"
        put(self.mapping, {"1001":"2002"})
        self.apply = ("--changes-file",self.plan,"--receipt",self.receipt)
        self.relink = ("--mapping-file",self.mapping,"--plan-out",self.plan)

    def cli(self, action, *args, ok=True):
        result = subprocess.run([sys.executable,"-B","-I",str(SCRIPTS/"hmi.py"),action,str(self.site),*map(str,args)],
            cwd=self.folder, capture_output=True, timeout=30,
            env={k:v for k,v in os.environ.items() if k!="TN_HMI_DESIGNER_PATH"})
        self.assertNotIn(b"keep-private",result.stdout)
        self.assertEqual(result.returncode,0 if ok else 1,(result.stdout[:700],result.stderr[:350]))
        data = json.loads(result.stdout)
        self.assertIs(data["success"],ok)
        return data

    def snapshot(self):
        return {f:f.read_bytes() for f in self.site.rglob("*") if f.is_file()}

    def test_relink_apply_audit_and_undo_preserve_manual_work(self):
        original = self.snapshot()
        before = self.cli("audit")
        self.assertEqual(before["revision"],self.cli("impact")["revision"])
        self.cli("relink", *self.relink, "--revision",before["revision"])
        self.assertEqual(original,self.snapshot())
        saved = self.cli("apply",*self.apply)
        self.assertEqual(saved["integrity"]["afterRevision"],self.cli("audit")["revision"])
        self.assertEqual(saved["integrity"]["after"]["errors"],0)
        self.assertIn(b'"2002"',self.script.read_bytes())
        doc = io.read_json(self.page)
        self.assertEqual(doc["widgets"][1]["props"]["readDevice"]["address"],"2")
        doc["widgets"][0]["props"]["text"]="new operator draft"
        put(self.page,doc)
        self.cli("undo",*self.apply)
        final = io.read_json(self.page)
        self.assertEqual(final["widgets"][0]["props"]["text"],"new operator draft")
        self.assertEqual(final["widgets"][1]["props"]["readDevice"]["address"],"0")
        self.assertEqual(original[self.script],self.script.read_bytes())
        self.assertEqual(original[self.device],self.device.read_bytes())

    def test_changed_dependency_and_stale_page(self):
        plan = self.cli("relink",*self.relink)
        self.device.write_bytes(self.device.read_bytes()+b" ")
        self.cli("audit","--revision",plan["revision"],ok=False)
        original = self.snapshot()
        self.cli("apply",*self.apply,ok=False)
        self.assertEqual(original,self.snapshot())
        self.assertFalse(self.receipt.exists())

    def test_cannot_append_an_unreviewed_edit(self):
        self.cli("relink",*self.relink)
        plan = io.read_json(self.plan)
        entry = next(row for row in plan["files"] if row["path"]=="pages/home.tui")
        entry["changes"].append(dict(op="replace",pathComponents=["widgets",0,"props","text"],
            oldValue=io.read_json(self.page)["widgets"][0]["props"]["text"],newValue="extra"))
        put(self.plan,plan)
        original = self.snapshot()
        self.cli("apply",*self.apply,ok=False)
        self.assertEqual(original,self.snapshot())

    def test_broken_lua_and_unrelated_prior_errors(self):
        self.script.write_bytes(b'ui:readByID("9999")')
        report = self.cli("audit",ok=False)
        self.assertGreater(report["summary"]["errors"],0)
        filtered = self.cli("audit","--severity","review",ok=False)
        self.assertEqual(filtered["summary"],report["summary"])
        self.assertEqual(filtered["total"],report["summary"]["review"])
        code = report["matches"][0]["code"]
        self.assertEqual(self.cli("audit","--code",code,ok=False)["total"],report["summary"]["byCode"][code])
        text = io.read_json(self.page)["widgets"][0]["props"]["text"]
        base = dict(projectId=io.read_json(self.entry)["projectId"],projectKey=io.project_key(self.entry))
        put(self.plan,dict(base,files=[dict(path="pages/home.tui",expectedSha256=io.sha(self.page.read_bytes()),
            changes=[dict(op="replace",pathComponents=["widgets",0,"props","text"],oldValue=text,newValue="Changed")])]))
        self.cli("apply",*self.apply)
        other = self.folder/"broken.json"
        put(other,dict(base,files=[dict(path="pages/home.lua",expectedSha256=io.sha(self.script.read_bytes()),
            changes=[dict(op="replaceText",oldText='"9999"',newText='"9998"')])]))
        original = self.snapshot()
        self.cli("apply","--changes-file",other,"--receipt",self.folder/"bad.json",ok=False)
        self.assertEqual(original,self.snapshot())

    def test_dependency_changed_during_publish_restores_only_our_files(self):
        self.cli("relink",*self.relink)
        original = self.snapshot()
        changed = original[self.device]+b"\n"
        replace = io._replace_checked
        def race(*args):
            replace(*args)
            if self.device.read_bytes()!=changed:
                self.device.write_bytes(changed)
        args = SimpleNamespace(project=self.site, command="apply", changes_file=self.plan, receipt=self.receipt)
        with patch.object(io,"_replace_checked",side_effect=race), self.assertRaises(io.TaskError) as failure:
            file_round.edit_round(args,hmi.check)
        self.assertEqual(failure.exception.code,"commit_rolled_back")
        self.assertFalse(self.receipt.exists())
        self.assertEqual({**original,self.device:changed},self.snapshot())

    def test_alarm_history_and_ui_with_script(self):
        self.site = self.folder/"monitor"
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring", self.site)
        bus = self.site/"device/local_hmi.json"
        doc = io.read_json(bus)
        point = doc["points"][0]
        doc["points"].append(dict(point, pointId="2009", address="8", name="backup",
            displayName="Backup", fields=dict(point["fields"],var_name="backup")))
        put(bus, doc)
        put(self.mapping, {"1001":"2009"})
        script = self.site/"pages/overview.lua"
        script.write_bytes(b'function readLocal() return ui:readByID("1001") end\n')
        original = self.snapshot()
        self.assertEqual(self.cli("relink",*self.relink,ok=False)["code"],"relink_requires_review")
        self.assertFalse(self.plan.exists())
        self.assertEqual(original,self.snapshot())
        put(self.site/"simulation.json",dict(schemaVersion=1,simulations=[]))
        original = self.snapshot()
        dry = self.cli("relink",*self.relink)
        done = self.cli("apply",*self.apply)
        self.assertEqual(dry["integrity"],done["integrity"])
        after = io.read_json(self.site/"project.tnp")
        self.assertEqual(after["events"]["events"][0]["source"]["pointId"],"2009")
        self.assertEqual(after["history"]["groups"][0]["points"][0]["pointId"],"2009")
        self.assertIn(b'"2009"',script.read_bytes())
        self.assertIn("8",[w["props"].get("readDevice",{}).get("address")
                            for w in io.read_json(self.site/"pages/overview.tui")["widgets"]])
        self.cli("undo",*self.apply)
        self.assertEqual(original,self.snapshot())

    def test_unused_source_rejects_entire_mapping(self):
        doc = io.read_json(self.device)
        p = doc["points"][0]
        doc["points"].append(dict(p,pointId="2003",name="unused",address="4",
            fields=dict(p["fields"],var_name="unused")))
        put(self.device,doc)
        put(self.mapping, {"1001":"2002","2003":"2002"})
        original = self.snapshot()
        result = self.cli("relink",*self.relink,ok=False)
        self.assertIn("unused_source",[i["code"] for i in result["matches"]])
        self.assertFalse(self.plan.exists())
        self.assertEqual(original,self.snapshot())

    def test_group_undo(self):
        history = self.folder/"history"
        history.mkdir()
        plan = history/"0001.plan.json"
        original = self.snapshot()
        self.cli("relink","--mapping-file",self.mapping,"--plan-out",plan)
        self.cli("apply","--changes-file",plan,"--request-dir",history)
        self.cli("undo","--request-dir",history)
        self.assertEqual(original,self.snapshot())


if __name__=="__main__":
    unittest.main()
