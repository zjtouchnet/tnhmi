"""Use real native pages to exercise inheritance, local edits and guarded writes."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import hmi
import hmi_tasks
from project_references import references
import template_sync


def save(path, doc):
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def controls(page):
    return {x["widgetId"]:x for x in page["widgets"]}


class TemplateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.root = self.folder / "project"
        shutil.copytree(SCRIPTS.parent / "assets/examples/local-monitoring", self.root)
        self.pages = self.root / "pages"
        self.master = self.pages / "overview.tui"
        self.a = self.pages / "unit_a.tui"
        self.b = self.pages / "unit_b.tui"
        self.device = self.root / "device/local_hmi.json"
        config = hmi.read_json(self.device)
        config["points"] += [dict(point, pointId=str(2001+i), name=point["name"]+"_b", address=str(20+i*2))
                             for i,point in enumerate(config["points"])]
        save(self.device, config)
        info = hmi.inspect_project(self.root)
        self.plan = dict(projectId=info["projectId"], projectKey=info["manifest"]["projectKey"],
                         template="overview", sources=dict(pressure="1001", command="1002"),
                         instances=[dict(pageId="unit_a", create=True, points=dict(pressure="1001", command="1002")),
                                    dict(pageId="unit_b", create=True, points=dict(pressure="2001", command="2002"))])
        self.count = 0

    def sync(self, dry=False):
        self.count += 1
        plan = self.folder / "plan.json"
        save(plan, self.plan)
        args = SimpleNamespace(project=self.root, changes_file=plan, dry_run=dry,
                               receipt=self.folder / ("receipt-%s.json" % self.count))
        return template_sync.sync(args, hmi.check)

    def snapshot(self):
        return {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}

    def undo(self, number):
        args = SimpleNamespace(project=self.root, receipt=self.folder / ("receipt-%s.json" % number))
        return template_sync.undo_sync(args, hmi.check)

    def test_stage_sync_previews_creation_without_writing_files_or_directories(self):
        before = self.snapshot()
        entries = set(self.folder.rglob("*"))
        result, targets = template_sync.stage_sync(self.root/"project.tnp", self.plan)
        self.assertEqual(set(self.folder.rglob("*")), entries)
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(result["allRequestedResolved"])
        self.assertEqual(result, self.sync(dry=True))
        self.sync()
        added = {path: new for path, old, new, _ in targets if old is None}
        self.assertEqual(len(added), 6)
        self.assertEqual(self.snapshot(), {**before, **added})

    def test_stage_sync_candidate_inherits_changes_and_keeps_local_overrides(self):
        self.sync()
        local = hmi.read_json(self.b)
        controls(local)["title"]["props"]["text"] = "Local label"
        save(self.b, local)
        self.b.with_suffix(".lua").write_bytes(b"-- Local script\n")
        shared = hmi.read_json(self.master)
        controls(shared)["title"]["props"]["text"] = "Shared label"
        controls(shared)["title"]["y"] += 5
        candidate = template_sync._encode(shared)
        before = self.snapshot()
        manifest = self.root/"project.tnp"
        original, _ = template_sync.stage_sync(manifest, self.plan)
        result, targets = template_sync.stage_sync(manifest, self.plan, master_bytes=candidate)
        self.assertEqual(self.snapshot(), before)
        self.assertNotEqual(result["version"], original["version"])
        proposed = {path: new for path, _, new, _ in targets}
        self.assertNotIn(self.master, proposed)
        self.assertNotIn(self.b.with_suffix(".lua"), proposed)
        self.assertEqual(controls(hmi_tasks.strict_json(proposed[self.a]))["title"],
                         controls(shared)["title"])
        local_title = controls(hmi_tasks.strict_json(proposed[self.b]))["title"]
        self.assertEqual(local_title["props"]["text"], "Local label")
        self.assertEqual(local_title["y"], controls(shared)["title"]["y"])
        self.master.write_bytes(candidate)
        self.assertEqual(result, self.sync(dry=True))
        self.sync()
        self.assertEqual(self.snapshot(), {**before, self.master: candidate, **proposed})

    def test_inspect_distinguishes_local_file_edits_from_saved_overrides(self):
        def info():
            return next(x["inheritance"] for x in hmi.inspect_project(self.root)["sources"]
                        if x.get("pageId") == "unit_b")
        self.sync()
        self.assertEqual(info()["changedSinceSync"], [])
        doc = hmi.read_json(self.b)
        controls(doc)["title"]["props"]["text"] = "单机修改"
        save(self.b, doc)
        self.assertEqual(info()["changedSinceSync"], ["page"])
        script = self.b.with_suffix(".lua")
        script.write_bytes(b"-- manual\n")
        before = self.snapshot()
        self.assertEqual(info()["changedSinceSync"], ["page", "lua"])
        self.assertEqual(info()["overrides"], 0)
        self.assertEqual(len(self.sync(dry=True)["instances"][1]["overrides"]), 2)
        self.assertEqual(before, self.snapshot())
        self.sync()
        self.assertEqual(info()["overrides"], 2)
        self.assertEqual(info()["changedSinceSync"], [])
        self.assertTrue(self.undo(3)["success"])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(info()["changedSinceSync"], ["page", "lua"])
        record = self.root / ".tn-ai/templates/unit_b.json"
        old = hmi.read_json(record)
        del old["snapshot"]
        save(record, old)
        self.assertIsNone(info()["changedSinceSync"])

    def test_undo_created_pages_is_atomic_and_cannot_be_replayed(self):
        before = self.snapshot()
        self.sync()
        self.assertTrue(self.undo(1)["success"])
        self.assertEqual(before, self.snapshot())
        with self.assertRaises(hmi_tasks.TaskError):
            self.undo(1)

    def test_page_set_snapshot_tracks_members_and_contents_without_staging_artifacts(self):
        manifest = self.root/"project.tnp"
        folder = self.pages/"detail"
        folder.mkdir()
        initial = template_sync.page_set_snapshot(manifest)
        self.assertEqual(set(initial),{"project.tnp","pages/overview.tui","pages/overview.lua"})
        store = self.root/".tn-ai/templates"
        store.mkdir(parents=True)
        for path in (folder/".hmi-stage-one",self.pages/".hmi-restore-two",store/".hmi-record-three"):
            path.write_bytes(b"temporary")
        self.assertEqual(template_sync.page_set_snapshot(manifest),initial)
        for path in (folder/"panel.tui",folder/"panel.lua",store/"panel.json"):
            with self.subTest(name=path.name):
                path.write_bytes(b"initial")
                added = template_sync.page_set_snapshot(manifest)
                self.assertEqual(added,{**initial,path.relative_to(self.root).as_posix():hmi_tasks.sha(b"initial")})
                path.write_bytes(b"changed")
                self.assertNotEqual(added,template_sync.page_set_snapshot(manifest))
                path.unlink()
                self.assertEqual(initial,template_sync.page_set_snapshot(manifest))

    def test_undo_creation_rechecks_new_reference_after_staging(self):
        import file_recovery
        self.sync()
        before = self.snapshot()
        helper = self.pages/"another.lua"
        seal = file_recovery.Guard.seal
        def publish_reference(*args,**kwargs):
            seal(*args,**kwargs)
            helper.write_bytes(b'ui:openDialog("unit_a")')
        with patch.object(file_recovery.Guard,"seal",publish_reference):
            with self.assertRaisesRegex(ValueError,"Page sources changed"):
                self.undo(1)
        self.assertEqual(self.snapshot(),{**before,helper:helper.read_bytes()})
        self.assertFalse((self.folder/"receipt-1.json.undone.json").exists())

    def test_undo_creation_preserves_case_only_renames(self):
        self.sync()
        manifest = self.root/"project.tnp"
        inventory = template_sync.page_set_snapshot(manifest)
        for path in (self.a,self.a.with_suffix(".lua")):
            with self.subTest(path=path.name):
                renamed = path.with_suffix(path.suffix.upper())
                temp = self.pages/"case-change.tmp"
                path.rename(temp).rename(renamed)
                before = self.snapshot()
                self.assertNotEqual(inventory,template_sync.page_set_snapshot(manifest))
                if path.is_file():  # Case-insensitive volume still resolves the old spelling.
                    with self.assertRaisesRegex(ValueError,"Page path changed"):
                        self.undo(1)
                else:
                    self.assertFalse(self.undo(1)["success"])
                self.assertEqual(before,self.snapshot())
                renamed.rename(temp).rename(path)
        self.assertTrue(self.undo(1)["success"])

    def test_restoration_checks_only_references_surviving_the_whole_round(self):
        import base64
        manifest = self.root/"project.tnp"
        project = hmi.read_json(manifest)
        detail = self.pages/"detail"/"unit_a.tui"
        detail.parent.mkdir()
        save(detail,dict(hmi.read_json(self.master),ui_code="unit_a",widgets=[]))
        lua = detail.with_suffix(".lua")
        lua.write_bytes(b"-- unit a")
        meta = self.root/".tn-ai/templates/unit_a.json"
        meta.parent.mkdir(parents=True)
        save(meta,dict(template="overview",pageId="unit_a",projectId=project["projectId"],overrides=[]))
        helper = detail.parent/"module.lua"
        call = 'ui:openDialog("unit_a")'
        helper.write_bytes(call.encode())
        staged = {detail:None,lua:None,meta:None,helper:b"-- removed the last reference"}
        check = template_sync.validate_restoration
        before = self.snapshot()
        self.assertTrue(check(manifest,staged,hmi.check)["success"])
        with self.assertRaisesRegex(ValueError,"surviving paired script"):
            check(manifest,{p:v for p,v in staged.items() if p!=lua},hmi.check)
        permission = dict(permissionId="p1",targetKind="page",pageId="UNIT_A",rightLevel=1)
        security = dict(schemaVersion=1,users=[],roles=[],permissions=[permission])
        overview = hmi.read_json(self.master)
        lifecycle = dict(initScriptBase64=base64.b64encode(call.encode()).decode())
        step = dict(actionType="script.execute",parameters=dict(code=call))
        actions = dict(schemaVersion=2,events=[dict(id="consult",trigger="click",steps=[step])])
        embedded = hmi.read_json(self.master)
        embedded["widgets"][0]["props"]["interactions"] = actions
        encode = template_sync._encode
        for path,raw,reason in (
                (manifest,encode(dict(project,settings=dict(pageOrder=["Detail\\UNIT_A.tui"]))),"pageOrder"),
                (manifest,encode(dict(project,security=security)),"permissions"),
                (meta,meta.read_bytes(),"templates/unit_a.json"),
                (helper,helper.read_bytes(),"module.lua"),
                (helper,b'ui:executeAction("page.navigate",{target="unit_a"})',"module.lua"),
                (self.master,encode(dict(overview,lifecycle=lifecycle)),"initScriptBase64"),
                (self.master,encode(embedded),"script.execute"),
                (self.master.with_suffix(".lua"),call.encode(),"overview.lua")):
            with self.subTest(reference=reason),self.assertRaisesRegex(ValueError,reason):
                check(manifest,{**staged,path:raw},hmi.check)
        self.assertEqual(before,self.snapshot())

    def test_busy_project_does_not_create_undo_or_require_a_new_receipt(self):
        lock = self.root / ".hmi-task.lock"
        lock.write_bytes(b"existing writer")
        before = self.snapshot()
        with self.assertRaises(hmi_tasks.TaskError):
            self.sync()
        self.assertEqual(before, self.snapshot())
        self.assertFalse(list(self.folder.glob("receipt-*")))
        lock.unlink()
        self.count = 0
        self.assertTrue(self.sync()["success"])
        self.assertTrue(self.undo(1)["success"])

    def test_undo_keeps_unrelated_edit_and_reverts_inherited_and_lua_changes(self):
        self.sync()
        old = hmi.read_json(self.a)
        script = self.a.with_suffix(".lua").read_bytes()
        template = hmi.read_json(self.master)
        controls(template)["title"]["y"] = 78
        save(self.master, template)
        self.master.with_suffix(".lua").write_text("-- new\n", encoding="utf-8")
        self.sync()
        live = hmi.read_json(self.a)
        controls(live)["title"]["props"]["text"] = "后续人工调整"
        save(self.a, live)
        self.assertTrue(self.undo(2)["success"])
        controls(old)["title"]["props"]["text"] = "后续人工调整"
        self.assertEqual(hmi.read_json(self.a), old)
        self.assertEqual(self.a.with_suffix(".lua").read_bytes(), script)
        self.assertEqual(controls(hmi.read_json(self.master))["title"]["y"], 78)

    def test_undo_refuses_new_dependency_or_manual_edits(self):
        self.sync()
        manifest = self.root / "project.tnp"
        project = hmi.read_json(manifest)
        project["homePageId"] = "unit_b"
        save(manifest, project)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.undo(1)
        self.assertEqual(before, self.snapshot())
        project["homePageId"] = "overview"
        save(manifest, project)
        self.b.with_suffix(".lua").write_text("-- field\n", encoding="utf-8")
        before = self.snapshot()
        self.assertFalse(self.undo(1)["success"])
        self.assertEqual(before, self.snapshot())

    def test_undo_rolls_back_if_receipt_fails(self):
        self.sync()
        before = self.snapshot()
        with patch.object(hmi_tasks, "write_new", side_effect=OSError("receipt failure")):
            with self.assertRaisesRegex(hmi_tasks.TaskError, "prior writes restored"):
                self.undo(1)
        self.assertEqual(before, self.snapshot())
        self.assertTrue(self.undo(1)["success"])

    def test_later_edit_to_same_field_blocks_all_pages(self):
        self.sync()
        template = hmi.read_json(self.master)
        controls(template)["title"]["y"] = 78
        save(self.master, template)
        self.sync()
        live = hmi.read_json(self.b)
        controls(live)["title"]["y"] = 79
        save(self.b, live)
        before = self.snapshot()
        result = self.undo(2)
        self.assertFalse(result["success"])
        self.assertIn("title/y", result["conflicts"][0]["reason"])
        self.assertEqual(before, self.snapshot())

    def test_create_read_write_and_repeat(self):
        original = self.snapshot()
        self.assertEqual(len(self.sync(True)["files"]), 4)
        self.assertEqual(original, self.snapshot())
        result = self.sync()
        self.assertFalse(result["pending"])
        for path, addresses in ((self.a, ["0","2","2","2"]), (self.b, ["20","22","22","22"])):
            page = hmi.read_json(path)
            self.assertEqual(page["ui_code"], path.stem)
            self.assertEqual([n["address"] for _,n in hmi.address_targets(page)], addresses)
        self.assertTrue(hmi.check(self.root/"project.tnp")["success"])
        before = self.snapshot()
        self.assertEqual(self.sync()["files"], [])
        self.assertEqual(before, self.snapshot())

    def test_shared_updates_keep_local_overrides_and_can_restore(self):
        self.sync()
        local = hmi.read_json(self.b)
        by_id = controls(local)
        by_id["title"]["props"]["text"] = "单机标题"
        by_id["pressure_value"]["props"]["readDevice"]["address"] = "87"
        local["widgets"].remove(by_id["pressure_range"])
        local["widgets"].append(dict(by_id["title"], widgetId="local_only"))
        save(self.b, local)
        self.b.with_suffix(".lua").write_text("-- 本机脚本\n", encoding="utf-8")
        shared = hmi.read_json(self.master)
        controls(shared)["title"]["props"]["text"] = "新公共标题"
        controls(shared)["title"]["y"] = 81
        shared["widgets"].append(dict(controls(shared)["title"], widgetId="shared_new"))
        save(self.master, shared)
        self.master.with_suffix(".lua").write_text("-- 公共脚本\n", encoding="utf-8")
        config = hmi.read_json(self.device)
        config["points"][2]["address"] = "32"
        save(self.device, config)
        result = self.sync()
        self.assertEqual(controls(hmi.read_json(self.a))["title"]["props"]["text"], "新公共标题")
        self.assertIn("公共脚本", self.a.with_suffix(".lua").read_text(encoding="utf-8"))
        b = controls(hmi.read_json(self.b))
        self.assertEqual(b["title"]["props"]["text"], "单机标题")
        self.assertEqual(b["title"]["y"], 81)
        self.assertIn("shared_new", b)
        self.assertIn("local_only", b)
        self.assertNotIn("pressure_range", b)
        self.assertEqual(b["pressure_value"]["props"]["readDevice"]["address"], "87")
        self.assertIn("本机脚本", self.b.with_suffix(".lua").read_text(encoding="utf-8"))
        self.assertIn(["page","widgets","pressure_range"], result["instances"][1]["overrides"])
        self.assertEqual(self.sync()["files"], [])
        self.plan["instances"][1]["restore"] = [
            ["page","widgets","pressure_range"], ["page","widgets","pressure_value","props","readDevice"],
            ["lua"]]
        self.sync()
        b = controls(hmi.read_json(self.b))
        self.assertIn("pressure_range", b)
        self.assertIn("local_only", b)
        self.assertEqual(b["title"]["props"]["text"], "单机标题")
        self.assertEqual(b["pressure_value"]["props"]["readDevice"]["address"], "32")
        self.assertIn("公共脚本", self.b.with_suffix(".lua").read_text(encoding="utf-8"))

    def test_same_group_number_on_an_independent_instance_does_not_join_copied_widgets(self):
        self.sync()
        local = hmi.read_json(self.b)
        for cid in ("command_label", "command_value"):
            controls(local)[cid]["group_id"] = 1
        save(self.b, local)
        before = self.snapshot()
        master = hmi.read_json(self.master)
        for cid in ("pressure_label", "pressure_value"):
            master["widgets"].append(dict(controls(master)[cid], widgetId="copy_"+cid, group_id=1))
        save(self.master, master)
        dry = self.sync(dry=True)
        result = self.sync()
        self.assertEqual(dry["pending"], result["pending"])
        self.assertEqual([p["pageId"] for p in result["pending"]], ["unit_b"])
        self.assertIn("group_id 1", result["pending"][0]["reason"])
        self.assertFalse(result["allRequestedResolved"])
        self.assertEqual(controls(hmi.read_json(self.a))["copy_pressure_value"]["group_id"], 1)
        for path in (self.b, self.b.with_suffix(".lua"), self.root/".tn-ai/templates/unit_b.json"):
            self.assertEqual(path.read_bytes(), before[path])
        for cid in ("command_label", "command_value"):
            controls(local)[cid]["group_id"] = 2
        save(self.b, local)
        self.assertFalse(self.sync()["pending"])
        actual = controls(hmi.read_json(self.b))
        self.assertEqual(actual["command_value"]["group_id"], 2)
        self.assertEqual(actual["copy_pressure_value"]["group_id"], 1)
        self.assertEqual(actual["copy_pressure_value"]["props"]["readDevice"]["address"], "20")
        before = self.snapshot()
        self.assertEqual(self.sync()["files"], [])
        self.assertEqual(before, self.snapshot())

    def test_existing_shared_group_can_gain_both_local_and_inherited_members(self):
        master = hmi.read_json(self.master)
        for cid in ("pressure_label", "pressure_value"):
            controls(master)[cid]["group_id"] = 9
        save(self.master, master)
        self.sync()
        local = hmi.read_json(self.b)
        local["widgets"].append(dict(controls(local)["pressure_label"], widgetId="manual"))
        save(self.b, local)
        controls(master)["pressure_range"]["group_id"] = 9
        save(self.master, master)
        self.assertFalse(self.sync()["pending"])
        actual = controls(hmi.read_json(self.b))
        self.assertEqual([actual[k]["group_id"] for k in ("manual", "pressure_range")], [9,9])

    def test_template_deletion_keeps_local_lua_target_and_other_instances_advance(self):
        self.sync()
        self.b.with_suffix(".lua").write_text('function refresh() ui:set("alarm_note","local") end', encoding="utf-8")
        master = hmi.read_json(self.master)
        master["widgets"].remove(controls(master)["alarm_note"])
        candidate = template_sync._encode(master)
        before = self.snapshot()
        staged, targets = template_sync.stage_sync(self.root/"project.tnp", self.plan, master_bytes=candidate)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(staged["allRequestedResolved"])
        self.assertNotIn(self.b, {path for path, _, _, _ in targets})
        self.master.write_bytes(candidate)
        before = self.snapshot()
        result = self.sync()
        self.assertEqual(result["pending"], staged["pending"])
        self.assertEqual([p["pageId"] for p in result["pending"]], ["unit_b"])
        self.assertIn("alarm_note", result["pending"][0]["reason"])
        self.assertNotIn("alarm_note", controls(hmi.read_json(self.a)))
        self.assertEqual(self.b.read_bytes(), before[self.b])
        self.assertTrue(self.undo(2)["success"])
        self.assertEqual(before, self.snapshot())

    def test_new_shared_lua_or_action_cannot_reference_locally_deleted_widget(self):
        self.sync()
        local = hmi.read_json(self.b)
        local["widgets"].remove(controls(local)["alarm_note"])
        save(self.b, local)
        self.assertFalse(self.sync()["pending"])
        script = self.master.with_suffix(".lua")
        prior = script.read_bytes()
        script.write_text('function refresh() ui:set("alarm_note","updated") end', encoding="utf-8")
        before = self.snapshot()
        result = self.sync()
        self.assertEqual([p["pageId"] for p in result["pending"]], ["unit_b"])
        self.assertEqual(self.b.with_suffix(".lua").read_bytes(), before[self.b.with_suffix(".lua")])
        self.assertEqual(self.a.with_suffix(".lua").read_bytes(), script.read_bytes())
        script.write_bytes(prior)
        master = hmi.read_json(self.master)
        steps = [dict(actionType="control.update", parameters=dict(target="alarm_note", property="text"))]
        controls(master)["title"]["props"]["interactions"] = dict(
            schemaVersion=2, events=[dict(id="click.title", trigger="click", steps=steps)])
        save(self.master, master)
        result = self.sync()
        self.assertEqual([p["pageId"] for p in result["pending"]], ["unit_b"])
        self.assertIn("action target", result["pending"][0]["reason"])
        self.assertEqual(self.b.read_bytes(), before[self.b])
        self.assertNotIn("alarm_note", controls(hmi.read_json(self.b)))

    def test_event_of_locally_removed_control_is_not_rescued_by_another_page(self):
        self.sync()
        local = hmi.read_json(self.b)
        local["widgets"].remove(controls(local)["alarm_note"])
        save(self.b, local)
        master = hmi.read_json(self.master)
        steps = [dict(actionType="event.invoke", parameters=dict(eventId="alarm.refresh"))]
        for cid, event, actions in (("title","title.click",steps), ("alarm_note","alarm.refresh",[])):
            controls(master)[cid]["props"]["interactions"] = dict(
                schemaVersion=2, events=[dict(id=event, callable=True, trigger="click", steps=actions)])
        save(self.master, master)
        result = self.sync()
        self.assertEqual([p["pageId"] for p in result["pending"]], ["unit_b"])
        self.assertIn("alarm.refresh", result["pending"][0]["reason"])
        self.assertIn("interactions", controls(hmi.read_json(self.a))["title"]["props"])
        self.assertEqual(hmi.read_json(self.b), local)

    def test_local_removal_survives_template_remove_and_readd(self):
        self.sync()
        local = hmi.read_json(self.b)
        local["widgets"].remove(controls(local)["pressure_range"])
        save(self.b, local)
        self.sync()
        original = self.master.read_bytes()
        master = hmi.read_json(self.master)
        master["widgets"].remove(controls(master)["pressure_range"])
        save(self.master, master)
        self.sync()
        self.master.write_bytes(original)
        self.sync()
        self.assertNotIn("pressure_range", controls(hmi.read_json(self.b)))
        self.assertIn("pressure_range", controls(hmi.read_json(self.a)))

    def test_simultaneous_local_and_template_removal_stays_local_until_restored(self):
        self.sync()
        original = self.master.read_bytes()
        for path in (self.b, self.master):
            doc = hmi.read_json(path)
            doc["widgets"].remove(controls(doc)["pressure_range"])
            save(path, doc)
        self.sync()
        self.master.write_bytes(original)
        self.sync()
        self.assertNotIn("pressure_range", controls(hmi.read_json(self.b)))
        self.assertIn("pressure_range", controls(hmi.read_json(self.a)))
        self.plan["instances"][1]["restore"] = [["page", "widgets", "pressure_range"]]
        self.sync()
        self.assertIn("pressure_range", controls(hmi.read_json(self.b)))

    def test_multiple_rounds_keep_local_script_binding_and_label_after_source_removal(self):
        self.plan["labels"] = {"pressure_range": "压力 {{pressure_value.readDevice}}",
                               "command_hint": "命令 {{command}}，反馈 {{command_value.readDevice}}"}
        self.sync()
        local = hmi.read_json(self.b)
        widgets = controls(local)
        local["widgets"].remove(widgets["pressure_value"])
        widgets["pressure_range"]["props"]["text"] = "本机未装压力表"
        widgets["command_value"]["props"]["readDevice"]["address"] = "20"
        local["widgets"].append(dict(widgets["title"], widgetId="local_only", y=610))
        save(self.b, local)
        local_script = b"function local_status() return 20 end\n"
        self.b.with_suffix(".lua").write_bytes(local_script)
        shared = hmi.read_json(self.master)
        shared["widgets"].append(dict(controls(shared)["title"], widgetId="shared_new", y=662))
        save(self.master, shared)
        self.master.with_suffix(".lua").write_bytes(b"function shared_status() return 1 end\n")
        self.assertFalse(self.sync()["pending"])
        self.assertIn("shared_new", controls(hmi.read_json(self.b)))
        controls(shared)["title"]["y"] = 78
        save(self.master, shared)
        self.master.with_suffix(".lua").write_bytes(b"function shared_status() return 2 end\n")
        config = hmi.read_json(self.device)
        config["points"][3]["address"] = "42"
        save(self.device, config)
        before = self.snapshot()
        args = SimpleNamespace(project=self.root, changes_file=None, template="overview",
                               dry_run=False, receipt=self.folder / "receipt-3.json")
        result = template_sync.sync(args, hmi.check)
        self.assertFalse(result["pending"])
        b = controls(hmi.read_json(self.b))
        self.assertEqual(b["title"]["y"], 78)
        self.assertIn("local_only", b)
        self.assertNotIn("pressure_value", b)
        self.assertEqual(b["pressure_range"]["props"]["text"], "本机未装压力表")
        self.assertEqual(b["command_value"]["props"]["readDevice"]["address"], "20")
        self.assertEqual(b["command_hint"]["props"]["text"], "命令 LW42，反馈 LW20")
        self.assertEqual(self.b.with_suffix(".lua").read_bytes(), local_script)
        self.assertEqual(self.a.with_suffix(".lua").read_bytes(), self.master.with_suffix(".lua").read_bytes())
        self.assertTrue(self.undo(3)["success"])
        self.assertEqual(before, self.snapshot())

    def test_only_an_inherited_label_needs_its_deleted_source(self):
        self.plan["labels"] = {"pressure_range": "压力 {{pressure_value.readDevice}}"}
        self.sync()
        local = hmi.read_json(self.b)
        local["widgets"].remove(controls(local)["pressure_value"])
        save(self.b, local)
        result = self.sync()
        self.assertEqual([item["pageId"] for item in result["pending"]], ["unit_b"])
        self.assertIn("pressure_value.readDevice", result["pending"][0]["reason"])
        local["widgets"].remove(controls(local)["pressure_range"])
        save(self.b, local)
        self.assertFalse(self.sync()["pending"])
        self.assertNotIn("pressure_range", controls(hmi.read_json(self.b)))
        self.plan["instances"][1]["restore"] = [["page", "widgets", "pressure_range"]]
        self.assertTrue(self.sync()["pending"])
        self.plan["instances"][1]["restore"].append(["page", "widgets", "pressure_value"])
        self.assertFalse(self.sync()["pending"])
        self.assertEqual(controls(hmi.read_json(self.b))["pressure_range"]["props"]["text"], "压力 LW20")

    def test_missing_or_read_only_write_target_never_uses_another_device(self):
        mapping = self.plan["instances"][1]["points"]
        del mapping["command"]
        first = self.sync()
        self.assertEqual(first["pending"][0]["pageId"], "unit_b")
        self.assertTrue(self.a.is_file())
        self.assertFalse(self.b.exists())
        mapping["command"] = "2002"
        device = hmi.read_json(self.device)
        device["points"][-1]["accessMode"] = "read"
        save(self.device, device)
        self.assertIn("access mode", self.sync()["pending"][0]["reason"])
        self.assertFalse(self.b.exists())

    def test_resume_only_saved_instances_then_retry_original_plan(self):
        device = hmi.read_json(self.device)
        missing = device["points"].pop()
        save(self.device, device)
        first = self.sync()
        self.assertEqual(first["mappingScope"], "submittedPlan")
        self.assertEqual(first["requestedPageIds"], ["unit_a", "unit_b"])
        self.assertFalse(first["allRequestedResolved"])
        self.assertEqual(first["retryWith"], "--changes-file")
        self.assertEqual(first["pending"][0]["pageId"], "unit_b")
        device["points"].append(missing)
        save(self.device, device)
        before = self.snapshot()
        args = SimpleNamespace(project=self.root, changes_file=None, template="overview",
                               dry_run=False, receipt=self.folder/"reopen.json")
        saved = template_sync.sync(args, hmi.check)
        self.assertEqual(saved["mappingScope"], "savedInstances")
        self.assertEqual(saved["requestedPageIds"], ["unit_a"])
        self.assertIsNone(saved["allRequestedResolved"])
        self.assertIn("--changes-file", saved["scopeNotice"])
        self.assertEqual(before, self.snapshot())
        result = self.sync()
        self.assertTrue(result["allRequestedResolved"])
        self.assertEqual([row["pageId"] for row in result["instances"] if row["created"]], ["unit_b"])
        self.assertEqual(controls(hmi.read_json(self.b))["command_value"]["props"]["readDevice"]["address"], "22")
        self.assertTrue(self.undo(2)["success"])
        self.assertEqual(before, self.snapshot())

    def test_disabled_external_point_warns_without_activating_or_refusing_offline_page(self):
        source = SCRIPTS.parent/"assets/examples/modbus-device-monitoring/device/1001.json"
        external = hmi.read_json(source)
        external["points"][0]["pointId"] = "4001"
        external["members"] = []
        target = self.device.parent/"1001.json"
        save(target, external)
        before = target.read_bytes()
        self.plan["instances"][1]["points"]["pressure"] = "4001"
        result = self.sync()
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["deviceWarnings"], [dict(pageId="unit_b", purpose="pressure", pointId="4001",
                                                       deviceId="1001", reason="deviceDisabled")])
        self.assertEqual(hmi.read_json(self.folder/"receipt-1.json")["deviceWarnings"], result["deviceWarnings"])
        self.assertEqual(controls(hmi.read_json(self.b))["pressure_value"]["props"]["readDevice"]["deviceId"], "1001")
        self.assertEqual(before, target.read_bytes())

    def test_lua_action_writes_cannot_be_cloned_as_plain_navigation(self):
        script = self.master.with_suffix(".lua")
        for method in ("'variable.write'", "dynamic_action"):
            script.write_text("ui:executeAction("+method+",{target={deviceId='0',segment='LW',address=2}})",encoding="utf-8")
            before = self.snapshot()
            pending = self.sync()["pending"]
            self.assertEqual(len(pending),2)
            self.assertIn("Lua point access",pending[0]["reason"])
            self.assertEqual(before,self.snapshot())
        script.write_text("ui:executeAction('page.navigate',{target='overview'})",encoding="utf-8")
        self.assertEqual(self.sync()["pending"],[])
        self.assertTrue(self.b.is_file())

    def test_existing_page_requires_adoption(self):
        local = hmi.read_json(self.master)
        local["ui_code"] = "unit_b"
        save(self.b, local)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "adopt"):
            self.sync()
        self.assertEqual(self.snapshot(), before)

    def test_adopted_copy_remaps_original_commands_and_keeps_user_edits(self):
        copy = hmi.read_json(self.master)
        copy["ui_code"] = "unit_b"
        controls(copy)["title"]["props"]["text"] = "现场标题"
        controls(copy)["pressure_value"]["props"]["readDevice"]["address"] = "46"
        save(self.b, copy)
        self.plan["instances"][1].update(adopt=True, displayName="二号机")
        self.sync()
        page = hmi.read_json(self.b)
        self.assertEqual(page["displayName"], "二号机")
        self.assertEqual(controls(page)["title"]["props"]["text"], "现场标题")
        self.assertEqual([n["address"] for _,n in hmi.address_targets(page)], ["46","22","22","22"])

    def test_separate_bits_of_one_word_bind_and_reverse_lookup_independently(self):
        template = hmi.read_json(self.master)
        device = hmi.read_json(self.device)
        for i, point in enumerate(device["points"]):
            point["fields"]["bit_start"] = (1, 3, " +01 ", "03")[i]
            point["address"] = ("0", "20")[i // 2]
        for _, binding in hmi.address_targets(template):
            binding["bitStart"] = 1 if binding["address"] == "0" else 3
            binding["address"] = "0"
        save(self.device, device)
        save(self.master, template)
        result = self.sync()
        self.assertEqual(result["pending"], [])
        self.assertEqual([(n["address"], n["bitStart"]) for _, n in hmi.address_targets(hmi.read_json(self.b))],
                         [("20", 1), ("20", 3), ("20", 3), ("20", 3)])

        def links():
            query = SimpleNamespace(page=None, widget=None, point="2001", device=None, offset=0, limit=100)
            result = references(hmi.project_sources(self.root), query)
            return result["target"], [r for r in result["matches"] if r["kind"] in ("address", "pageBinding")]
        page = hmi.read_json(self.b)
        page["bindings"] = [dict(controlId="command_value", propertyName="value", variableId="EXTERNAL:0|LW|20|UINT16|1|3")]
        save(self.b, page)
        target, rows = links()
        self.assertEqual((target["sameAddressPoints"], target["overlappingPoints"]), (2, 1))
        self.assertEqual([(r["widgetId"], r["needsReview"]) for r in rows], [("pressure_value", False)])
        # A full word can overlap both flags. It must remain visible for review.
        controls(page)["command_value"]["props"]["readDevice"]["bitStart"] = -1
        save(self.b, page)
        self.assertIn(("command_value", True), [(r["widgetId"], r["needsReview"]) for r in links()[1]])
        self.assertIn("unit_b", self.undo(1)["conflicts"][0]["path"])

    def test_bad_bcd_bit_and_conflicting_id_aliases_require_review(self):
        page, device = hmi.read_json(self.master), hmi.read_json(self.device)
        read = controls(page)["pressure_value"]["props"]["readDevice"]
        read.update(pointId="1001", variableId="1002")
        save(self.master, page)
        query = SimpleNamespace(page=None, widget=None, point="1001", device=None, offset=0, limit=100)
        rows = [r for r in references(hmi.project_sources(self.root), query)["matches"]
                if r.get("widgetId") == "pressure_value" and r["kind"] in ("address","pointId")]
        self.assertEqual({r["kind"] for r in rows}, {"address","pointId"})
        self.assertTrue(all(r["needsReview"] for r in rows))
        points = {p["pointId"]:dict(p, deviceId="0", dataType="BCD16", fields=dict(bit_start=3))
                  for p in device["points"]}
        with self.assertRaisesRegex(ValueError, "Incompatible point layout"):
            template_sync._bind({"readDevice":dict(pointId="1001")}, "", {"v":"1001"}, {"v":"2001"}, points)

    def test_exact_aliases_require_ids_and_never_mix_address_and_id(self):
        template = hmi.read_json(self.master)
        device = hmi.read_json(self.device)
        device["points"][1]["address"] = "0"
        for _, binding in hmi.address_targets(template):
            binding["pointId"] = "1001" if binding["address"] == "0" else "1002"
            binding["address"] = "0"
        save(self.device, device)
        save(self.master, template)
        self.assertEqual(self.sync()["pending"], [])
        self.assertEqual([(n["address"], n["pointId"]) for _, n in hmi.address_targets(hmi.read_json(self.b))],
                         [("20","2001"), ("22","2002"), ("22","2002"), ("22","2002")])
        del controls(template)["pressure_value"]["props"]["readDevice"]["pointId"]
        save(self.master, template)
        before = self.snapshot()
        result = self.sync()
        self.assertEqual(len(result["pending"]), 2)
        self.assertIn("Ambiguous", result["pending"][0]["reason"])
        self.assertEqual(before, self.snapshot())

    def test_id_only_read_needs_both_permissions_only_for_shared_writes(self):
        points = {"a":dict(pointId="a", deviceId="0", segment="LW", address="0", dataType="UINT16", accessMode="readWrite"),
                  "b":dict(pointId="b", deviceId="7", segment="LW", address="10", dataType="UINT16", accessMode="read")}
        def bind(props):
            template_sync._bind({"props": props}, "", {"pressure":"a"}, {"pressure":"b"}, points)

        read = dict(deviceId="0", enabled=True, pointId="a")
        write = dict(enabled=True, useDiffAddress=False)
        with self.assertRaisesRegex(ValueError, "readWrite"):
            bind(dict(readDevice=read, writeDevice=write))
        with self.assertRaisesRegex(ValueError, "disagree"):
            bind(dict(readDevice=dict(read, deviceId="8")))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            bind(dict(readDevice=dict(read, variableId="other")))
        dormant = dict(read, enabled=False, segment="LW", address="0", type="UINT16")
        bind(dict(readDevice=dormant))
        self.assertEqual((dormant["pointId"], dormant["deviceId"], dormant["address"]), ("a","0","0"))
        bind(dict(readDevice=read, writeDevice=dict(write, useDiffAddress=True)))
        self.assertEqual((read["deviceId"],read["pointId"]), ("7","b"))

    def test_inherited_read_change_cannot_retarget_a_local_shared_write(self):
        self.sync()
        local = hmi.read_json(self.b)
        props = controls(local)["pressure_value"]["props"]
        props["writeDevice"] = dict(enabled=True, useDiffAddress=False)
        save(self.b, local)
        device = hmi.read_json(self.device)
        device["points"][0]["address"] = "4"
        device["points"][2]["address"] = "32"
        save(self.device, device)
        template = hmi.read_json(self.master)
        controls(template)["pressure_value"]["props"]["readDevice"]["address"] = "4"
        save(self.master, template)
        prior = self.b.read_bytes()
        result = self.sync()
        self.assertEqual([row["pageId"] for row in result["pending"]], ["unit_b"])
        self.assertIn("shared write target: pressure_value", result["pending"][0]["reason"])
        self.assertEqual(self.b.read_bytes(), prior)
        self.assertEqual(controls(hmi.read_json(self.a))["pressure_value"]["props"]["readDevice"]["address"], "4")
        # Once separated, a custom command address must remain independent.
        props["writeDevice"] = dict(props["readDevice"], useDiffAddress=True)
        save(self.b, local)
        self.assertEqual(self.sync()["pending"], [])
        actual = controls(hmi.read_json(self.b))["pressure_value"]["props"]
        self.assertEqual(actual["writeDevice"], props["writeDevice"])
        self.assertEqual(actual["readDevice"]["address"], "32")

    def test_new_page_binding_cannot_shadow_a_local_effective_read(self):
        self.sync()
        local = hmi.read_json(self.b)
        controls(local)["pressure_value"]["props"]["readDevice"]["address"] = "22"
        save(self.b, local)
        template = hmi.read_json(self.master)
        template["bindings"] = [dict(controlId="pressure_value", propertyName="value", variableId="1001")]
        save(self.master, template)
        before = self.snapshot()
        result = self.sync()
        self.assertEqual([r["pageId"] for r in result["pending"]], ["unit_b"])
        self.assertIn("pressure_value.value", result["pending"][0]["reason"])
        self.assertEqual(hmi.read_json(self.a)["bindings"][0]["variableId"], "1001")
        self.assertEqual({p:v for p,v in before.items() if "unit_b" in p.name},
                         {p:v for p,v in self.snapshot().items() if "unit_b" in p.name})
        self.assertTrue(self.undo(2)["success"])
        self.assertEqual(before, self.snapshot())
        template["bindings"][0]["propertyName"] = "visible"
        save(self.master, template)
        self.assertFalse(self.sync()["pending"])
        self.assertEqual(controls(hmi.read_json(self.b))["pressure_value"]["props"]["readDevice"]["address"], "22")
        template["bindings"][0]["propertyName"] = "value"
        save(self.master, template)
        self.plan["instances"][1]["restore"] = [["page","widgets","pressure_value","props","readDevice"]]
        self.assertFalse(self.sync()["pending"])
        self.assertEqual(hmi.read_json(self.b)["bindings"][0]["variableId"], "2001")

    def test_explicit_address_bindings_require_unique_registered_readable_sources(self):
        template = hmi.read_json(self.master)
        template["bindings"] = [dict(controlId="pressure_value", propertyName="value", variableId="LW000"),
                                dict(controlId="command_value", propertyName="value", variableId="EXTERNAL:0|LW|2|UINT16|1")]
        save(self.master, template)
        before = self.snapshot()
        self.assertFalse(self.sync()["pending"])
        self.assertEqual([b["variableId"] for b in hmi.read_json(self.b)["bindings"]], ["2001","2002"])
        self.assertTrue(self.undo(1)["success"])
        self.assertEqual(before,self.snapshot())
        device = hmi.read_json(self.device)
        device["points"].append(dict(device["points"][0], name="Alias", pointId="7777"))
        save(self.device,device)
        before = self.snapshot()
        pending = self.sync()["pending"]
        self.assertEqual(len(pending), 2)
        self.assertTrue(all("Ambiguous" in r["reason"] for r in pending))
        self.assertEqual(before,self.snapshot())
        device["points"].pop()
        device["points"][2]["fields"]["read_write_type"] = 5
        save(self.device,device)
        self.assertEqual([r["pageId"] for r in self.sync()["pending"]], ["unit_b"])
        self.assertFalse(self.b.exists())

    def test_bare_page_binding_is_a_read_even_if_source_supports_writes(self):
        template = hmi.read_json(self.master)
        template["bindings"] = [dict(controlId="pressure_value", propertyName="value", variableId="1001")]
        device = hmi.read_json(self.device)
        device["points"][2]["accessMode"] = "read"
        save(self.master, template)
        save(self.device, device)
        self.assertEqual(self.sync()["pending"], [])
        self.assertEqual(hmi.read_json(self.b)["bindings"][0]["variableId"], "2001")
        self.assertTrue(self.undo(1)["success"])
        self.assertFalse(self.b.exists())

    def test_native_write_only_feedback_skips_only_the_affected_machine(self):
        device = hmi.read_json(self.device)
        device["points"][2]["fields"]["read_write_type"] = 5
        save(self.device, device)
        result = self.sync()
        self.assertEqual([row["pageId"] for row in result["pending"]], ["unit_b"])
        self.assertIn("access mode", result["pending"][0]["reason"])
        self.assertTrue(self.a.exists())
        self.assertFalse(self.b.exists())

    def test_shared_binding_checks_native_mode_even_when_summary_says_readwrite(self):
        template = hmi.read_json(self.master)
        controls(template)["pressure_value"]["props"]["writeDevice"] = dict(enabled=True, useDiffAddress=False)
        save(self.master, template)
        device = hmi.read_json(self.device)
        device["points"][2]["fields"]["read_write_type"] = "Triggered Read"
        save(self.device, device)
        result = self.sync()
        self.assertEqual([row["pageId"] for row in result["pending"]], ["unit_b"])
        self.assertIn("readWrite", result["pending"][0]["reason"])
        self.assertTrue(self.a.exists())
        self.assertFalse(self.b.exists())

    def test_shared_write_on_read_only_input_is_pending(self):
        template = hmi.read_json(self.master)
        controls(template)["pressure_value"]["props"]["writeDevice"] = dict(enabled=True, useDiffAddress=False)
        save(self.master, template)
        device = hmi.read_json(self.device)
        device["points"][2]["accessMode"] = "read"
        save(self.device, device)
        self.plan["instances"] = [self.plan["instances"][1]]
        result = self.sync()
        self.assertFalse(result["success"])
        self.assertIn("readWrite", result["pending"][0]["reason"])
        self.assertFalse(self.b.exists())

    def test_reopen_without_plan_recovers_usage_and_manual_changes(self):
        self.plan["labels"] = dict(title="{{displayName}}")
        self.sync()
        (self.folder / "plan.json").unlink()
        copy = hmi.read_json(self.b)
        controls(copy)["title"]["props"]["text"] = "现场标题"
        save(self.b, copy)
        template = hmi.read_json(self.master)
        controls(template)["title"]["y"] = 78
        save(self.master, template)
        args = SimpleNamespace(project=self.root, changes_file=None, template="overview",
                               dry_run=False, receipt=self.folder / "again.json")
        result = template_sync.sync(args, hmi.check)
        self.assertEqual(len(result["files"]), 2)
        self.assertEqual(controls(hmi.read_json(self.b))["title"]["y"], 78)
        self.assertEqual(controls(hmi.read_json(self.b))["title"]["props"]["text"], "现场标题")
        before = self.snapshot()
        info = hmi.inspect_project(self.root)
        b = next(s for s in info["sources"] if s.get("pageId") == "unit_b")
        self.assertEqual(b["inheritance"]["template"], "overview")
        self.assertEqual(b["inheritance"]["overrides"], 1)
        def refs(page=None, point=None, widget=None):
            query = SimpleNamespace(page=page, point=point, widget=widget, device=None, offset=0, limit=100)
            return references(hmi.project_sources(self.root), query)["matches"]
        links = [r["pageId"] for r in refs(page="overview") if r["kind"] == "templateInstance"]
        self.assertEqual(links, ["unit_a","unit_b"])
        self.assertIn("command", [r["role"] for r in refs(point="2002") if r["kind"] == "templateRole"])
        moves = [row["overridePath"] for row in refs(page="unit_b", widget="title") if row["kind"] == "override"]
        self.assertEqual(moves, [["page","widgets","title","props","text"]])
        self.assertEqual(template_sync.sync(args, hmi.check)["files"], [])
        self.assertEqual(before, self.snapshot())

    def test_labels_follow_resolved_bindings_and_respect_manual_text(self):
        self.plan["labels"] = {"title":"{{displayName}}",
                              "command_hint":"指令 {{command}}，反馈 {{command_value.readDevice}}"}
        self.plan["instances"][1]["displayName"] = "二号机"
        self.sync()
        page = hmi.read_json(self.b)
        by_id = controls(page)
        self.assertEqual(by_id["title"]["props"]["text"], "二号机")
        self.assertEqual(by_id["command_hint"]["props"]["text"], "指令 LW22，反馈 LW22")
        by_id["command_value"]["props"]["readDevice"]["address"] = "44"
        by_id["title"]["props"]["text"] = "手工标题"
        save(self.b, page)
        self.plan["instances"][1]["displayName"] = "二号机监控"
        self.sync()
        by_id = controls(hmi.read_json(self.b))
        self.assertEqual(by_id["title"]["props"]["text"], "手工标题")
        self.assertEqual(by_id["command_hint"]["props"]["text"], "指令 LW22，反馈 LW44")

    def test_new_page_failure_restores_already_published_script(self):
        before = self.snapshot()
        link = hmi_tasks.os.link
        def fail(source, destination):
            if destination == self.b:
                raise OSError("injected publication failure")
            link(source, destination)
        with patch.object(hmi_tasks.os, "link", side_effect=fail):
            with self.assertRaises(hmi_tasks.TaskError):
                self.sync()
        self.assertEqual(self.snapshot(), before)

    def test_chart_and_grid_resolve_by_binding_id_across_reorder_and_undo(self):
        template = hmi.read_json(self.master)
        def series(name, address):
            return dict(id=name, displayName=name, binding=dict(readDevice=dict(
                enabled=True, deviceId="0", segment="LW", address=address, type="UINT16", length=1)))
        charts = {"trend":"chartBindings","values":"gridBindings"}
        for i, (widget, field) in enumerate(charts.items()):
            props = {field:[series("pressure","0"),series("run","2")]}
            if i == 0:
                props.update({"bcg.commandKey":"line-chart","bcg.kind":"chart","chart.sub_type":"simple",
                              "realtimeSampleIntervalMs":1000, "realtimeMaxPoints":120})
            else:
                props.update(gridBindingMode="singleRow")
            template["widgets"].append(dict(controls(template)["title"], widgetType="grid" if i else "chart",
                                             widgetId=widget, x=32+i*600,y=530,width=560,height=150,props=props))
        save(self.master, template)
        self.sync()
        local = hmi.read_json(self.b)
        for widget, field in charts.items():
            items = controls(local)[widget]["props"][field]
            items[0]["binding"]["readDevice"]["address"] = "46"
            items.reverse()
            template_items = controls(template)[widget]["props"][field]
            template_items[0]["displayName"] = "公共名称"
        save(self.b, local)
        save(self.master, template)
        device = hmi.read_json(self.device)
        device["points"][2]["address"] = "30"
        device["points"][3]["address"] = "32"
        save(self.device, device)
        report = self.sync()
        self.assertFalse(report["pending"])
        query = SimpleNamespace(page=None, point="2002", widget=None, device=None, offset=0, limit=100)
        matches = references(hmi.project_sources(self.root), query)["matches"]
        self.assertEqual({(row["bindingCollection"],row["bindingId"]) for row in matches if "bindingId" in row},
                         {("gridBindings","run"), ("chartBindings","run")})
        restore = []
        for widget, field in charts.items():
            items = controls(hmi.read_json(self.b))[widget]["props"][field]
            self.assertEqual([(x["id"],x["binding"]["readDevice"]["address"]) for x in items],
                             [("run","32"),("pressure","46")])
            self.assertEqual(items[1]["displayName"], "公共名称")
            restore.append(["page","widgets",widget,"props",field,"pressure","binding"])
            self.assertIn(restore[-1],report["instances"][1]["overrides"])
        self.plan["instances"][1]["restore"] = restore
        self.sync()
        for widget, field in charts.items():
            items = controls(hmi.read_json(self.b))[widget]["props"][field]
            self.assertEqual(items[1]["binding"]["readDevice"]["address"], "30")
        live = hmi.read_json(self.b)
        controls(live)["trend"]["props"]["chartBindings"][0]["displayName"] = "另改名称"
        save(self.b, live)
        self.assertTrue(self.undo(3)["success"])
        items = controls(hmi.read_json(self.b))["trend"]["props"]["chartBindings"]
        self.assertEqual(items[1]["binding"]["readDevice"]["address"], "46")
        self.assertEqual(items[0]["displayName"], "另改名称")
        del self.plan["instances"][1]["restore"]
        for cid, kind in (("trend", "chart"), ("values", "grid")):
            template = hmi.read_json(self.master)
            template["bindings"] = [dict(controlId=cid, propertyName=kind+".binding.pressure", variableId="1001")]
            save(self.master, template)
            before = self.snapshot()
            pending = self.sync(dry=True)["pending"]
            self.assertEqual([r["pageId"] for r in pending], ["unit_b"])
            self.assertIn(cid+"."+kind+".binding.pressure", pending[0]["reason"])
            self.assertEqual(before,self.snapshot())

    def test_reintroduced_series_keeps_only_its_local_fields_across_reopen_and_undo(self):
        def series(name, address):
            return dict(id=name, displayName=name, binding=dict(readDevice=dict(
                enabled=True, deviceId="0", segment="LW", address=address, type="UINT16", length=1)))
        def rows(page):
            return controls(page)["values"]["props"]["gridBindings"]
        def reopen(step):
            args = SimpleNamespace(project=self.root, changes_file=None, template="overview",
                                   dry_run=False, receipt=self.folder / (step+".json"))
            return template_sync.sync(args, hmi.check)

        template = hmi.read_json(self.master)
        shared = [series("pressure","0"), series("command","2"), series("speed","0"), series("spare","2")]
        template["widgets"].append(dict(controls(template)["title"], widgetType="grid", widgetId="values",
                                        y=530, height=150, props=dict(gridBindingMode="singleRow", gridBindings=shared)))
        save(self.master, template)
        self.sync()
        page = hmi.read_json(self.b)
        rows(page)[0]["binding"]["readDevice"]["address"] = "60"
        rows(page)[1]["displayName"] = "本机名称"
        rows(page).pop(2)
        lcd = controls(template)["pressure_value"]
        controls(page)["pressure_value"]["x"] = lcd["x"] + 4
        page["widgets"].remove(controls(page)["pressure_range"])
        save(self.b, page)
        script = b"function local_status() return 60 end\n"
        self.b.with_suffix(".lua").write_bytes(script)
        self.assertFalse(reopen("manual")["pending"])
        prefix = ["page","widgets","values","props","gridBindings"]
        pressure = prefix + ["pressure","binding"]
        # No value from the withdrawn template may become a future point mapping.
        shared[:] = [series("spare", "2")]
        template["widgets"].remove(lcd)
        save(self.master, template)
        dropped = reopen("drop")
        self.assertIn(pressure, dropped["instances"][1]["overrides"])
        self.assertNotIn(pressure[:-1], dropped["instances"][1]["overrides"])
        self.assertFalse(reopen("still-away")["pending"])
        template["widgets"].append(lcd)
        shared.extend([series("speed","0"), series("command","2"), series("pressure","99")])
        shared[-1]["displayName"] = "公共新名称"
        save(self.master, template)
        before = self.snapshot()
        self.assertEqual(len(reopen("bad-source")["pending"]), 2)
        self.assertEqual(self.snapshot(), before)
        shared[-1]["binding"]["readDevice"]["address"] = "0"
        device = hmi.read_json(self.device)
        device["points"][2]["address"], device["points"][3]["address"] = "70", "72"
        save(self.device, device)
        save(self.master, template)
        self.assertFalse(reopen("return")["pending"])

        def assert_machine(address):
            local = hmi.read_json(self.b)
            values = {item["id"]: item for item in rows(local)}
            self.assertEqual(values["pressure"]["displayName"], "公共新名称")
            self.assertEqual(values["pressure"]["binding"]["readDevice"]["address"], address)
            self.assertEqual(values["command"]["displayName"], "本机名称")
            self.assertEqual(values["command"]["binding"]["readDevice"]["address"], "72")
            self.assertNotIn("speed", values)
            self.assertIn("speed", [item["id"] for item in rows(hmi.read_json(self.a))])
            self.assertNotIn("pressure_range", controls(local))
            self.assertEqual(controls(local)["pressure_value"]["x"], lcd["x"] + 4)
            self.assertEqual(controls(local)["pressure_value"]["props"]["readDevice"]["address"], "70")
            self.assertEqual(self.b.with_suffix(".lua").read_bytes(), script)
        assert_machine("60")
        before = self.snapshot()
        self.plan["instances"][1]["restore"] = [pressure]
        self.sync()
        assert_machine("70")
        self.assertTrue(self.undo(2)["success"])
        self.assertEqual(self.snapshot(), before)
        assert_machine("60")
        shared[-1].pop("id")
        save(self.master, template)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Missing or duplicate id"):
            reopen("missing-id")
        self.assertEqual(self.snapshot(), before)

    def test_concurrent_creation_is_never_overwritten(self):
        link = hmi_tasks.os.link
        def concurrent(source, destination):
            if destination == self.a:
                self.a.write_bytes(b"concurrent user edit")
            link(source, destination)
        with patch.object(hmi_tasks.os, "link", side_effect=concurrent):
            with self.assertRaises(hmi_tasks.TaskError):
                self.sync()
        self.assertEqual(self.a.read_bytes(), b"concurrent user edit")
        self.assertFalse(self.a.with_suffix(".lua").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
