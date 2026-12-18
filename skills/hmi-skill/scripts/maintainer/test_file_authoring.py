"""Author a real project using only file I/O. Inspect and verify it separately."""

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1]
ASSETS = SCRIPTS.parent / "assets"
sys.path.insert(0, str(SCRIPTS))
import hmi
import file_round
import hmi_tasks
import project_references


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def author_project(target):
    # This stage intentionally uses no product tool, framework or model.
    shutil.copytree(ASSETS / "starter", target)
    entry = target / "project.tnp"
    project = read(entry)
    project.update(projectId="project.file-edit", name="FileEdit", displayName="文件编辑验证")
    project["paths"]["buildOutput"] = "build/FileEdit.xdp"
    write(entry, project)
    device = target / project["paths"]["devices"] / "local_hmi.json"
    config = read(device)
    point = next(p for p in config["points"] if p["pointId"] == "1001")
    point["displayName"] = "本地反馈"
    write(device, config)
    page = target / project["paths"]["pages"] / (project["homePageId"] + ".tui")
    example = ASSETS / "examples/validated-lua-click/pages/home.tui"
    layout = read(example)
    button = next(w for w in layout["widgets"] if w["widgetId"] == "ack_button")
    button["props"]["text"] = "确认反馈"
    write(page, layout)
    source = example.with_suffix(".lua").read_text(encoding="utf-8-sig")
    page.with_suffix(".lua").write_text(source.replace("ACKNOWLEDGED_V2", "已确认"), encoding="utf-8")
    return entry


def round_plan(root):
    def replace(path, before, after):
        return dict(op="replace", pathComponents=path, oldValue=before, newValue=after)
    def edit(path, change):
        return dict(path=path, expectedSha256=hashlib.sha256((root/path).read_bytes()).hexdigest(),
                    changes=[change])
    return dict(projectId="project.file-edit", projectKey=hmi.inspect_project(root)["manifest"]["projectKey"], files=[
        edit("project.tnp", replace(["displayName"], "文件编辑验证", "设备监控")),
        edit("device/local_hmi.json", replace(["points", 0, "displayName"], "本地反馈", "确认反馈值")),
        edit("pages/home.tui", replace(["widgets", 0, "props", "text"], "确认反馈", "确认状态")),
        edit("pages/home.lua", dict(op="replaceText", oldText='ui:set("ack_status", "已确认")',
                                    newText='ui:set("ack_status", "确认完成")'))])


class FileAuthoringTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        self.entry = author_project(self.root)
        self.plan = self.root.parent / "changes.json"
        self.receipt = self.root.parent / "receipt.json"
        self.ui = self.root / "pages/home.tui"
        self.lua = self.ui.with_suffix(".lua")

    def test_misplaced_build_output_warns_without_retargeting_the_project(self):
        saved = self.entry.read_bytes()
        manifest = read(self.entry)
        self.assertFalse(any("build.buildOutput" in w for w in hmi.check(self.entry)["warnings"]))
        manifest["build"]["buildOutput"] = "build/Other.xdp"
        staged = {self.entry: json.dumps(manifest).encode("utf-8")}
        result = hmi.check(self.entry, staged=staged)
        self.assertFalse(result["errors"])
        self.assertTrue(any("build.buildOutput" in w and "paths.buildOutput" in w
                            for w in result["warnings"]))
        self.assertEqual(saved, self.entry.read_bytes())
        self.assertEqual("build/FileEdit.xdp", read(self.entry)["paths"]["buildOutput"])

    def refs(self, project=None, **filters):
        options = dict(point=None, device=None, page=None, widget=None, limit=24, offset=0)
        options.update(filters)
        return project_references.references(hmi.project_sources(project or self.root), SimpleNamespace(**options))

    def edit(self, command="apply"):
        args = SimpleNamespace(project=self.root, command=command, changes_file=self.plan, receipt=self.receipt)
        return file_round.edit_round(args, hmi.check)

    def snapshot(self):
        return {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}

    def test_actual_sample_history_alarm_and_address(self):
        project = ASSETS / "examples/local-monitoring"
        result = self.refs(project, point="压力")
        self.assertEqual(result["target"]["pointId"], "1001")
        self.assertEqual([r["kind"] for r in result["matches"]], ["definition", "pointId", "pointId", "address", "address"])
        simulation = result["matches"][3]
        self.assertEqual((simulation["path"], simulation["pathComponents"]), ("simulation.json", ("simulations", 0)))
        self.assertFalse(simulation["needsReview"])
        self.assertEqual(result["matches"][-1]["widgetId"], "pressure_value")
        self.assertEqual(self.refs(project, point="1001", limit=2)["nextOffset"], 2)
        self.assertEqual(self.refs(project, point="1001", offset=2)["matches"], result["matches"][2:])

    def test_device_lookup_includes_page_binding_by_bare_point_id(self):
        page = read(self.ui)
        page["bindings"] = [dict(controlId="ack_status", propertyName="value", variableId="1001")]
        write(self.ui, page)
        for query in (dict(point="1001"), dict(device="0")):
            hits = [r for r in self.refs(**query)["matches"] if r.get("widgetId") == "ack_status"]
            self.assertEqual([h["pathComponents"] for h in hits], [("bindings", 0, "variableId")])
            self.assertFalse(hits[0]["needsReview"])

    def test_dynamic_action_excludes_known_unrelated_target(self):
        action = "ui:executeAction('variable.write',{target={deviceId='0',segment='LW',address=lookup()}})"
        self.lua.write_text(action+"\n"+action.replace("'LW'", "'RW'")+"\n", encoding="utf-8")
        result = self.refs(point="1001")
        self.assertEqual([(r["line"], r["needsReview"]) for r in result["matches"]
                          if r.get("method") == "executeAction"], [(1, True)])

    def test_native_save_and_file_round_respect_each_others_lock(self):
        write(self.plan, round_plan(self.root))
        directory = hashlib.sha256(self.root.as_posix().casefold().encode("utf-8")).hexdigest()
        home = self.root.parent / "home"
        lock = home / ".touchnet" / "transactions" / directory / "project.lock"
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"designer")
        before = self.snapshot()
        with patch.object(Path, "home", return_value=home):
            with self.assertRaisesRegex(hmi_tasks.TaskError, "Designer is saving"):
                self.edit()
            self.assertEqual(self.snapshot(), before)
            self.assertFalse(self.receipt.exists())
            self.assertEqual(lock.read_bytes(), b"designer")
            lock.unlink()
            self.assertTrue(self.edit()["success"])

    def test_lua_static_dynamic_and_comments(self):
        self.lua.write_text("""-- ui:readByID('1001')
--[=[ ui:writeByID('1001', 1) ]=]
local s = [[ ui:readByID('1001') ]]
ui:readByID("1001")
ui:read("0", "LW", "0", "UINT16", 1)
ui:writeByID(pointId, 1)
ui:readByID("1001" .. suffix)
ui:read("9", "LW", "0", "UINT16", 1)
""", encoding="utf-8")
        result = self.refs(point="1001")
        self.assertEqual([r.get("line") for r in result["matches"]], [None, 4, 5, 6, 7])
        self.assertEqual(result["needsReview"], 2)
        self.assertEqual(self.refs(device="0")["total"], 5)
        config = self.root / "device/local_hmi.json"
        data = read(config)
        data["points"].append(dict(data["points"][0], pointId="1010"))
        write(config, data)
        self.assertEqual(self.refs(point="1001")["needsReview"], 3)
        with self.assertRaisesRegex(ValueError, "duplicate names"):
            self.refs(point="本地反馈")

    def test_point_calls_in_shared_action_and_device_scripts(self):
        manifest = read(self.entry)
        manifest["commonFunctions"] = [dict(moduleCode="Access", functions=["getReader"],
            luaSource="function getReader()\nreturn ui['read']\nend")]
        write(self.entry, manifest)
        page = read(self.ui)
        step = dict(actionType="script.execute", parameters=dict(code=
            "local u=ui\nlocal f=u['readByID']\nreturn f(u,'1001')"))
        page["widgets"][0]["props"]["interactions"] = dict(events=[dict(steps=[step])])
        write(self.ui, page)
        config = self.root/"device/local_hmi.json"
        data = read(config)
        point = next(p for p in data["points"] if p["pointId"] == "1001")
        point.setdefault("fields", {})["lua_str"] = "local u=ui\nu[ops[n]](u,'0','LW',addr)"
        write(config,data)
        self.lua.write_text("ui['read'](ui,'0','RW',n)\nui[op](ui,'9','LW',0)\n"
                            "--ui['read'](ui,'0','LW',0)\nui['set'](ui,'0','LW',0)", encoding="utf8")
        rows = [r for r in self.refs(point="1001")["matches"] if "method" in r]
        self.assertEqual([(r["method"],r["line"],r["needsReview"]) for r in rows],
                         [("indexed",2,True),("read",2,True),("readByID",3,False)])
        self.assertEqual(rows[1]["moduleCode"],"Access")
        self.assertEqual(rows[2]["pathComponents"][-2:],("parameters","code"))

    def test_lua_word_ranges_and_aliases(self):
        config = self.root/"device/local_hmi.json"
        data = read(config)
        point = next(p for p in data["points"] if p["pointId"] == "1001")
        point["address"] = "50"
        write(config,data)
        self.lua.write_text("local read=ui.read\nread(ui,0,'LW',48,'UINT32',1)\n"
                            "read(ui,0,'LW',49,'UINT32',1)\nother.read(ui,0,'LW',50)\n"
                            "ui['write'](ui,0,'LW',48,calc(1,2),'UINT16',3)",encoding="utf8")
        rows = [r for r in self.refs(point="1001")["matches"] if "method" in r]
        self.assertEqual([(r["line"], r["needsReview"]) for r in rows],[(3,True),(5,True)])

    def test_page_scoped_callbacks_and_navigation(self):
        page = read(self.ui)
        page["ui_code"] = "detail"
        page["widgets"][0]["props"].update({"target.type":"page", "target.ref":"home"})
        write(self.ui.with_name("detail.tui"), page)
        shutil.copyfile(self.lua, self.lua.with_name("detail.lua"))
        result = self.refs(page="home", widget="ack_button")
        self.assertEqual([m["kind"] for m in result["matches"]], ["control", "callback"])
        self.assertTrue(all(m["pageId"] == "home" for m in result["matches"]))
        incoming = self.refs(page="home")["matches"]
        self.assertTrue(any(m.get("pageId") == "detail" and m["kind"] == "pageRef" for m in incoming))
        with self.assertRaises(ValueError):
            self.refs(point="1001", widget="ack_button")

    def test_widget_loads_only_its_instance_but_finds_cross_page_events(self):
        store = self.root / ".tn-ai/templates"
        store.mkdir(parents=True)
        state = dict(projectId=read(self.entry)["projectId"], pageId="home", template="common",
                     overrides=[["page", "widgets", cid, "props", "text"] for cid in ("ack_button", "ack_status")])
        write(store / "home.json", state)
        page = read(self.ui)
        props = next(w for w in page["widgets"] if w["widgetId"] == "ack_button")["props"]
        props["interactions"] = dict(schemaVersion=2, events=[dict(id="home.click", trigger="click", steps=[])])
        write(self.ui, page)
        for peer in ("alpha", "zulu"):
            page["ui_code"] = peer
            step = dict(actionType="event.invoke", parameters=dict(eventId="home.click"))
            props["interactions"]["events"] = [dict(id=peer+".click", trigger="click", steps=[step])]
            write(self.ui.with_name(peer+".tui"), page)
            write(store / (peer+".json"), dict(state, pageId=peer, template="home", points={"feedback": "1001"}))
        *parts, source = hmi.project_sources(self.root)
        loaded = []
        def observe(path):
            if path.parent == store:
                loaded.append(path.name)
            return source(path)
        opts = SimpleNamespace(point=None, device=None, page="HoMe", widget="ack_button", limit=24, offset=0)
        rows = project_references.references((*parts, observe), opts)["matches"]
        self.assertEqual(loaded, ["home.json"])
        self.assertEqual([r["overridePath"] for r in rows if r["kind"] == "override"], state["overrides"][:1])
        self.assertEqual([r["pageId"] for r in rows if r["kind"] == "eventInvocation"], ["alpha", "zulu"])
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            self.refs(page="home", widget="ACK_BUTTON")
        pages = self.refs(page="home")["matches"]
        self.assertEqual({r["pageId"] for r in pages if r["kind"] == "templateInstance"}, {"home", "alpha", "zulu"})
        for target in (dict(point="1001"), dict(device="0")):
            rows = self.refs(**target)["matches"]
            self.assertEqual({r["pageId"] for r in rows if r["kind"] == "templateRole"}, {"alpha", "zulu"})

    def test_widget_rechecks_target_metadata_after_manual_edit(self):
        path = self.root / ".tn-ai/templates/home.json"
        path.parent.mkdir(parents=True)
        state = dict(projectId=read(self.entry)["projectId"], pageId="home", template="common",
                     overrides=[["page", "widgets", "ack_button", "props", "text"]])
        write(path, state)
        opts = SimpleNamespace(point=None, device=None, page="home", widget="ack_button", limit=24, offset=0)
        sources = hmi.project_sources(self.root)
        self.assertIn("override", [r["kind"] for r in project_references.references(sources, opts)["matches"]])
        for change in (dict(projectId="other"), dict(pageId="other"), dict(template=""), dict(overrides=[])):
            write(path, dict(state, **change))
            with self.assertRaisesRegex(ValueError, "Source changed"):
                project_references.references(sources, opts)
            self.assertNotIn("override", [r["kind"] for r in self.refs(page="home", widget="ack_button")["matches"]])
        path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.refs(page="home", widget="ack_button")

    def test_point_query_rejects_changed_definition_during_scan(self):
        *parts, source = hmi.project_sources(self.root)
        def changing(path):
            file, data = source(path)
            if path == self.root / "device/local_hmi.json":
                write(path, dict(data, points=[]))
            return file, data
        opts = SimpleNamespace(point="1001", device=None, page=None, widget=None, limit=24, offset=0)
        with self.assertRaisesRegex(ValueError, "Source changed"):
            project_references.references((*parts, changing), opts)

    def home_plan(self):
        target = self.ui.parent / "line" / "交班.tui"
        target.parent.mkdir()
        write(target, dict(read(self.ui), ui_code="交班"))
        plan = round_plan(self.root)
        plan["files"][0]["changes"].append(dict(op="replace", pathComponents=["homePageId"],
                                                 oldValue="home", newValue="交班"))
        return target, plan

    def test_home_page_round_preserves_manual_edits_and_other_ids(self):
        target, plan = self.home_plan()
        write(self.plan, plan)
        result = self.edit()
        self.assertEqual(result["files"][0]["homePageId"], "交班")
        self.assertEqual(hmi.inspect_project(self.entry)["homePageId"], "交班")
        self.assertIn("确认完成", self.lua.read_text(encoding="utf8"))
        write(target, dict(read(target), displayName="手工页面名"))
        write(self.entry, dict(read(self.entry), name="Manual"))
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(read(self.entry)["homePageId"], "home")
        self.assertEqual(read(self.entry)["name"], "Manual")
        self.assertEqual(read(target)["displayName"], "手工页面名")
        self.assertIn("已确认", self.lua.read_text(encoding="utf8"))

    def order_plan(self, order):
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["home.tui"]
        write(self.entry, manifest)
        plan = round_plan(self.root)
        plan["files"] = plan["files"][:1]
        plan["files"][0]["changes"] = [dict(op="replace", pathComponents=["settings", "pageOrder"],
                                            oldValue=["home.tui"], newValue=order)]
        return plan

    def move_plan(self, page=None, folder="line"):
        page = page or self.ui
        lua = page.with_suffix(".lua")
        target = page.parent/folder/page.name
        target.parent.mkdir(exist_ok=True)
        change = dict(op="movePage", targetPath=target.relative_to(self.root).as_posix(),
                      expectedLuaSha256=hmi_tasks.sha(lua.read_bytes()) if lua.exists() else None,
                      expectedManifestSha256=hmi_tasks.sha(self.entry.read_bytes()))
        info = hmi.inspect_project(self.entry)
        plan = dict(projectId=info["projectId"], projectKey=info["manifest"]["projectKey"],
                    files=[dict(path=page.relative_to(self.root).as_posix(), expectedSha256=hmi_tasks.sha(page.read_bytes()),
                                changes=[change])])
        return target, plan

    def move_request(self, index=None, plan=None, *, reject=False):
        import os
        import subprocess
        request = self.root.parent/"request"
        request.mkdir(exist_ok=True)
        command = "undo"
        flags = []
        if plan is not None:
            command = "apply"
            path = request/f"{index:04d}.plan.json"
            write(path, plan)
            flags = ["--changes-file", str(path)]
        env = dict(os.environ)
        env.pop("TN_HMI_DESIGNER_PATH", None)
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS/"hmi.py"),
                               command, str(self.entry), "--request-dir", str(request), *flags],
                              env=env, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 1 if reject else 0, (proc.stderr, proc.stdout))
        if reject:
            self.assertFalse(json.loads(proc.stdout)["success"])
            self.assertFalse((request/"request.undone.json").exists())
        return json.loads(proc.stdout)

    def test_move_page_cli_edit_pair_and_undo_entire_request(self):
        project = read(self.entry)
        project["settings"]["pageOrder"] = ["home.tui"]
        write(self.entry, project)
        page = read(self.ui)
        page["bindings"] = [dict(controlId="ack_status", propertyName="value", variableId="1001")]
        write(self.ui, page)
        target, plan = self.move_plan()
        followup = round_plan(self.root)
        before = self.snapshot()
        self.move_request(1, plan)
        script = target.with_suffix(".lua")
        self.assertFalse(self.ui.exists() or self.lua.exists())
        self.assertEqual(target.read_bytes(), before[self.ui])
        self.assertEqual(script.read_bytes(), before[self.lua])
        project["settings"]["pageOrder"] = ["line/home.tui"]
        self.assertEqual(read(self.entry), project)
        self.assertEqual(hmi.inspect_project(self.entry)["sources"][0]["path"], "pages/line/home.tui")
        self.assertTrue(hmi.check(self.entry)["success"])
        followup["files"] = followup["files"][-2:]
        for item in followup["files"]:
            item["path"] = "pages/line/" + Path(item["path"]).name
        self.move_request(2, followup)
        self.assertEqual(read(target)["widgets"][0]["props"]["text"], "确认状态")
        self.assertIn("确认完成", script.read_text(encoding="utf8"))
        self.assertEqual(self.move_request()["batchCount"], 2)
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(target.parent.is_dir())

    def test_move_page_undo_includes_earlier_caption_and_script_edits(self):
        before = self.snapshot()
        plan = round_plan(self.root)
        plan["files"] = plan["files"][-2:]
        self.move_request(1, plan)
        target, move = self.move_plan()
        self.move_request(2, move)
        self.assertEqual(read(target)["widgets"][0]["props"]["text"], "确认状态")
        self.assertIn("确认完成", target.with_suffix(".lua").read_text(encoding="utf8"))
        self.move_request()
        self.assertEqual(self.snapshot(), before)

    def test_move_page_undo_includes_earlier_static_page_creation(self):
        before = self.snapshot()
        plan = round_plan(self.root)
        page = self.ui.with_name("shift.tui")
        plan["files"] = [dict(path="pages/shift.tui", expectedSha256=None,
                              changes=[dict(op="createPage", page=dict(read(self.ui), ui_code="shift"))])]
        self.move_request(1, plan)
        saved = page.read_bytes()
        target, move = self.move_plan(page)
        self.move_request(2, move)
        self.assertEqual(target.read_bytes(), saved)
        self.assertFalse(page.exists() or target.with_suffix(".lua").exists())
        self.move_request()
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(target.parent.is_dir())

    def test_move_page_before_switching_home_undo_restores_original_home_path(self):
        _, switch = self.home_plan()
        switch["files"] = switch["files"][:1]
        switch["files"][0]["changes"] = switch["files"][0]["changes"][-1:]
        target, move = self.move_plan()
        before = self.snapshot()
        self.move_request(1, move)
        self.assertTrue(target.is_file())
        self.move_request(2, switch)
        self.assertEqual(read(self.entry)["homePageId"], "交班")
        self.move_request()
        self.assertEqual(self.snapshot(), before)

    def test_move_page_after_switching_home_undo_recognizes_intermediate_path(self):
        page, switch = self.home_plan()
        switch["files"] = switch["files"][:1]
        switch["files"][0]["changes"] = switch["files"][0]["changes"][-1:]
        before = self.snapshot()
        self.move_request(1, switch)
        target, move = self.move_plan(page, "night")
        self.move_request(2, move)
        self.assertTrue(target.is_file())
        self.assertFalse(page.exists())
        self.assertEqual(read(self.entry)["homePageId"], "交班")
        self.move_request()
        self.assertEqual(self.snapshot(), before)

    def test_move_page_twice_undo_restores_pair_and_order(self):
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["home.tui"]
        write(self.entry, manifest)
        before = self.snapshot()
        first, move = self.move_plan()
        self.move_request(1, move)
        second, move = self.move_plan(first, "night")
        self.move_request(2, move)
        self.assertFalse(first.exists() or first.with_suffix(".lua").exists())
        self.assertEqual(second.read_bytes(), before[self.ui])
        self.assertEqual(second.with_suffix(".lua").read_bytes(), before[self.lua])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["line/night/home.tui"])
        self.move_request()
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(second.parent.is_dir())

    def test_move_page_undo_preserves_unrelated_manual_manifest_edit(self):
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["home.tui"]
        write(self.entry, manifest)
        before = self.snapshot()
        _, move = self.move_plan()
        self.move_request(1, move)
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["line/home.tui"])
        write(self.entry, dict(read(self.entry), displayName="人工标题"))
        self.move_request()
        self.assertEqual(read(self.entry), dict(manifest, displayName="人工标题"))
        self.assertEqual(self.snapshot(), {**before, self.entry:self.entry.read_bytes()})

    def test_move_page_without_lua_or_order_keeps_both_absent(self):
        self.lua.unlink()
        target, plan = self.move_plan()
        write(self.plan, plan)
        before = self.snapshot()
        result = self.edit()
        self.assertTrue(result["success"], result)
        expected = before.copy()
        expected[target] = expected.pop(self.ui)
        self.assertEqual(self.snapshot(), expected)
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(self.snapshot(), before)

    def assert_round_rejected(self, command="apply"):
        before = self.snapshot()
        try:
            result = self.edit(command)
        except ValueError:
            pass  # Invalid plans can be refused before a conflict receipt exists.
        else:
            self.assertFalse(result["success"], result)
        self.assertEqual(self.snapshot(), before)
        output = self.receipt if command == "apply" else self.receipt.with_name("receipt.json.undone.json")
        self.assertFalse(output.exists())

    def test_move_page_requires_same_id_free_pair_and_current_versions(self):
        target, plan = self.move_plan()
        page = plan["files"][0]
        move = page["changes"][0]
        for field, key, invalid in (
            (page, "expectedSha256", "0"*64), (move, "expectedLuaSha256", None),
            (move, "expectedLuaSha256", "0"*64), (move, "expectedManifestSha256", "0"*64),
            (move, "targetPath", "pages/line/renamed.tui"), (move, "targetPath", "pages/missing/home.tui")
        ):
            with self.subTest(key=key, invalid=invalid):
                original = field[key]
                field[key] = invalid
                write(self.plan, plan)
                self.assert_round_rejected()
                field[key] = original
        self.assertFalse((self.ui.parent/"missing").exists())
        write(self.plan, plan)
        target.with_suffix(".lua").write_bytes(b"-- existing module\n")
        self.assert_round_rejected()

    def test_move_page_rejects_mixed_batch_without_applying_other_edits(self):
        _, plan = self.move_plan()
        move = plan["files"][0]
        project, _, page, _ = round_plan(self.root)["files"]
        mixed = dict(move, changes=move["changes"] + page["changes"])
        for files in ([move, project], [project, move], [mixed]):
            with self.subTest(files=files):
                write(self.plan, dict(plan, files=files))
                before = self.snapshot()
                with self.assertRaisesRegex(ValueError, r"only the source \.tui.*Lua and manifest.*separate batch"):
                    self.edit("apply")
                self.assertEqual(self.snapshot(), before)
                self.assertFalse(self.receipt.exists())

    def test_move_page_undo_rejects_manually_added_order(self):
        _, move = self.move_plan()
        write(self.plan, move)
        self.assertTrue(self.edit()["success"])
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["line/home.tui"]
        write(self.entry, manifest)
        self.assertFalse(hmi.check(self.entry)["warnings"])
        self.assert_round_rejected("undo")

    def test_move_page_group_undo_rejects_manually_added_order(self):
        _, move = self.move_plan()
        self.move_request(1, move)
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["LINE\\home.tui"]
        write(self.entry, manifest)
        self.assertFalse(hmi.check(self.entry)["warnings"])
        before = self.snapshot()
        self.move_request(reject=True)
        self.assertEqual(self.snapshot(), before)

    def test_move_page_rejects_wrong_directory_case(self):
        _, move = self.move_plan()
        move["files"][0]["changes"][0]["targetPath"] = "pages/LINE/home.tui"
        write(self.plan, move)
        self.assert_round_rejected()
        self.assertEqual([p.name for p in self.ui.parent.iterdir() if p.is_dir()], ["line"])

    def test_create_page_rejects_wrong_directory_case(self):
        (self.ui.parent/"line").mkdir()
        plan = round_plan(self.root)
        plan["files"] = [dict(path="pages/LINE/shift.tui", expectedSha256=None,
                              changes=[dict(op="createPage", page=dict(read(self.ui), ui_code="shift"))])]
        write(self.plan, plan)
        self.assert_round_rejected()
        self.assertEqual([p.name for p in self.ui.parent.iterdir() if p.is_dir()], ["line"])

    def test_move_page_undo_protects_manual_edits_on_either_side(self):
        target, plan = self.move_plan()
        write(self.plan, plan)
        self.assertTrue(self.edit()["success"])
        for file in (target, target.with_suffix(".lua"), self.lua):
            with self.subTest(file=file):
                saved = file.read_bytes() if file.exists() else None
                if file == target:
                    write(file, dict(read(file), displayName="手工修改"))
                else:
                    file.write_bytes((saved or b"") + b"\n-- manual note\n")
                self.assert_round_rejected("undo")
                if saved is None:
                    file.unlink()
                else:
                    file.write_bytes(saved)
        self.assertTrue(self.edit("undo")["success"])

    def test_move_page_rechecks_unpaired_target_after_staging(self):
        import file_recovery
        self.lua.unlink()
        target, plan = self.move_plan()
        write(self.plan, plan)
        before = self.snapshot()
        script = target.with_suffix(".lua")
        seal = file_recovery.Guard.seal
        def create_script(*args, **kwargs):
            seal(*args, **kwargs)
            script.write_bytes(b"-- concurrent module\n")
        with patch.object(file_recovery.Guard, "seal", create_script):
            with self.assertRaises(ValueError):
                self.edit()
        self.assertEqual(self.snapshot(), {**before, script:b"-- concurrent module\n"})
        self.assertFalse(self.receipt.exists())

    def add_order_plan(self, order):
        from json_delta import ABSENT_OLD_VALUE
        plan = round_plan(self.root)
        plan["files"] = plan["files"][:1]
        plan["files"][0]["changes"] = [dict(op="add", pathComponents=["settings", "pageOrder"],
                                             oldValue=ABSENT_OLD_VALUE, newValue=order)]
        return plan

    def test_add_order_with_new_home_and_page_round_trips_bytes(self):
        before = self.snapshot()
        order = ["shift.tui", "home.tui"]
        plan = self.add_order_plan(order)
        plan["files"][0]["changes"].append(dict(op="replace", pathComponents=["homePageId"],
                                                 oldValue="home", newValue="shift"))
        plan["files"].append(dict(path="pages/shift.tui", expectedSha256=None,
                                  changes=[dict(op="createPage", page=dict(read(self.ui), ui_code="shift"))]))
        write(self.plan, plan)
        self.assertTrue(self.edit()["success"])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], order)
        self.assertEqual(hmi.inspect_project(self.entry)["homePageId"], "shift")
        self.assertEqual(read(self.ui.with_name("shift.tui"))["ui_code"], "shift")
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(self.snapshot(), before)

    def test_add_order_empty_settings_round_trips_bytes(self):
        write(self.entry, dict(read(self.entry), settings={}))
        before = self.snapshot()
        write(self.plan, self.add_order_plan(["home.tui"]))
        self.assertTrue(self.edit()["success"])
        self.assertEqual(read(self.entry)["settings"], dict(pageOrder=["home.tui"]))
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(self.snapshot(), before)

    def test_add_order_undo_preserves_manual_manifest_edit(self):
        original = read(self.entry)
        write(self.plan, self.add_order_plan(["home.tui"]))
        self.assertTrue(self.edit()["success"])
        write(self.entry, dict(read(self.entry), displayName="手工标题"))
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(read(self.entry), dict(original, displayName="手工标题"))

    def test_add_order_undo_keeps_later_manual_order(self):
        self.home_plan()
        write(self.plan, self.add_order_plan(["line/交班.tui", "home.tui"]))
        self.assertTrue(self.edit()["success"])
        manual = read(self.entry)
        manual["settings"]["pageOrder"].reverse()
        write(self.entry, manual)
        self.assert_round_rejected("undo")

    def test_add_order_rejects_invalid_target_or_existing_key(self):
        plan = self.add_order_plan(["home.tui"])
        plan["files"][0]["changes"][0]["oldValue"] = None
        write(self.plan, plan)
        self.assert_round_rejected()
        for order in (["missing.tui"], ["../home.tui"], ["home.tui", "home.tui"]):
            with self.subTest(order=order):
                write(self.plan, self.add_order_plan(order))
                self.assert_round_rejected()
        self.home_plan()
        manifest = read(self.entry)
        manifest["settings"]["pageOrder"] = ["home.tui"]
        write(self.entry, manifest)
        write(self.plan, self.add_order_plan(["line/交班.tui", "home.tui"]))
        self.assert_round_rejected()

    def test_order_subfolder_created_in_request_and_undone(self):
        from request_history import RequestHistory, undo_request
        (self.ui.parent/"line").mkdir()
        plan = self.order_plan(["line/交班.tui", "home.tui"])
        plan["files"][0]["changes"].append(dict(op="replace", pathComponents=["homePageId"],
                                                 oldValue="home", newValue="交班"))
        plan["files"].append(dict(path="pages/line/交班.tui", expectedSha256=None,
                                  changes=[dict(op="createPage", page=dict(read(self.ui), ui_code="交班"))]))
        folder = self.root.parent/"request"
        folder.mkdir()
        journal = RequestHistory(self.entry, folder)
        args = SimpleNamespace(project=self.entry, command="apply", changes_file=journal.plan(1))
        write(args.changes_file, plan)
        journal.enroll(args)
        before = self.snapshot()
        self.assertTrue(file_round.edit_round(args, hmi.check)["success"])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["line/交班.tui", "home.tui"])
        self.assertEqual(read(self.entry)["homePageId"], "交班")
        self.assertFalse(hmi.check(self.entry)["warnings"])
        self.assertTrue(undo_request(RequestHistory(self.entry, folder), hmi.check)["success"])
        self.assertEqual(before, self.snapshot())

    def test_partial_order_undo_keeps_unrelated_manual_changes(self):
        target, _ = self.home_plan()
        plan = self.order_plan(["line/交班.tui"])
        write(self.plan, plan)
        self.assertTrue(self.edit()["success"])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["line/交班.tui"])
        write(self.entry, dict(read(self.entry), displayName="人工标题"))
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["home.tui"])
        self.assertEqual(read(self.entry)["displayName"], "人工标题")
        self.assertTrue(target.exists())

    def test_order_rechecks_pages_before_save_and_rejects_manual_reorder_on_undo(self):
        import file_recovery
        target, _ = self.home_plan()
        plan = self.order_plan(["line/交班.tui", "home.tui"])
        write(self.plan, plan)
        before = self.entry.read_bytes()
        page = target.read_bytes()
        seal = file_recovery.Guard.seal
        def remove(*args, **kwargs):
            seal(*args, **kwargs)
            target.unlink()
        with patch.object(file_recovery.Guard, "seal", remove):
            with self.assertRaisesRegex(ValueError, "source changed"):
                self.edit()
        self.assertEqual(self.entry.read_bytes(), before)
        self.assertFalse(self.receipt.exists())
        target.write_bytes(page)
        self.assertTrue(self.edit()["success"])
        manual = read(self.entry)
        manual["settings"]["pageOrder"].reverse()
        write(self.entry, manual)
        self.assertFalse(self.edit("undo")["success"])
        self.assertEqual(read(self.entry), manual)

    def test_page_order_rejects_bad_paths_and_non_string_arrays(self):
        from json_delta import _validated_changes
        self.home_plan()
        plan = self.order_plan(["line/交班.tui"])
        change = plan["files"][0]["changes"][0]
        with self.assertRaisesRegex(ValueError, "scalar"):
            _validated_changes(read(self.entry), [change])
        before = self.snapshot()
        for invalid in (["line/交班"], ["交班.tui"], ["pages/home.tui"], ["../home.tui"],
                        ["line/../home.tui"], ["C:/home.tui"], ["/home.tui"], ["missing.tui"],
                        ["home.tui", "HOME.TUI"], ["line/交班.tui", "LINE\\交班.tui"],
                        ["home.lua"], [None], [{"name":"home.tui"}], "home.tui"):
            with self.subTest(order=invalid):
                change["newValue"] = invalid
                write(self.plan, plan)
                self.assertFalse(self.edit()["success"])
                self.assertEqual(before, self.snapshot())
                self.assertFalse(self.receipt.exists())
        change.update(pathComponents=["settings","pageOrder",0], oldValue="home.tui", newValue="line/交班")
        write(self.plan, plan)
        self.assertFalse(self.edit()["success"])
        self.assertEqual(before, self.snapshot())
        change.update(pathComponents=["recipes"], oldValue=[], newValue=["home.tui"])
        write(self.plan, plan)
        self.assertIn("scalar", self.edit()["conflicts"][0]["reason"])
        change.update(pathComponents=["settings","pageOrder",0], oldValue="home.tui", newValue="line/交班.tui")
        write(self.plan, plan)
        self.assertTrue(self.edit()["success"])
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(before, self.snapshot())

    def test_old_invalid_order_warns_but_unrelated_edit_still_works(self):
        doc = read(self.entry)
        doc["settings"]["pageOrder"] = ["home"]
        write(self.entry, doc)
        check = hmi.check(self.entry)
        self.assertTrue(check["success"])
        self.assertTrue(any("settings.pageOrder" in w and ".tui" in w for w in check["warnings"]))
        plan = round_plan(self.root)
        plan["files"] = plan["files"][:1]
        write(self.plan, plan)
        self.assertTrue(self.edit()["success"])
        self.assertEqual(read(self.entry)["settings"]["pageOrder"], ["home"])
        self.assertTrue(self.edit("undo")["success"])

    def test_home_page_only_allows_exact_existing_manifest_reference(self):
        from json_delta import _validated_changes
        target, plan = self.home_plan()
        change = plan["files"][0]["changes"][-1]
        with self.assertRaisesRegex(ValueError, "identifier-like"):
            _validated_changes(read(self.entry), [change])
        def rejected():
            before = self.snapshot()
            write(self.plan, plan)
            self.assertFalse(self.edit()["success"])
            self.assertEqual(before, self.snapshot())
            self.assertFalse(self.receipt.exists())
        for field, old, new in (("homePageId","stale","交班"), ("homePageId","home",True),
                                ("homePageId","home","missing"), ("homePageId","home","line/交班"),
                                ("projectId","project.file-edit","new"), ("homePageId","home","home")):
            change.update(pathComponents=[field],oldValue=old,newValue=new)
            rejected()
        change.update(oldValue="home",newValue="交班")
        duplicate = self.ui.parent / target.name
        duplicate.write_bytes(target.read_bytes())
        rejected()
        duplicate.unlink()
        write(target, dict(read(target), ui_code="other"))
        rejected()

    def test_home_page_rechecked_after_staging_and_during_group_undo(self):
        import file_recovery
        from request_history import RequestHistory, undo_request
        target, plan = self.home_plan()
        request = self.root.parent / "history"
        request.mkdir()
        journal = RequestHistory(self.entry, request)
        args = SimpleNamespace(project=self.entry, command="apply", changes_file=journal.plan(1))
        write(args.changes_file, plan)
        journal.enroll(args)
        seal = file_recovery.Guard.seal
        def update(*args, **kwargs):
            seal(*args, **kwargs)
            target.write_bytes(target.read_bytes()+b"\n")
        before = self.snapshot()
        with patch.object(file_recovery.Guard, "seal", update):
            with self.assertRaisesRegex(ValueError, "source changed"):
                file_round.edit_round(args,hmi.check)
        self.assertEqual(self.snapshot(), {**before,target:before[target]+b"\n"})
        self.assertFalse(args.receipt.exists())
        self.assertTrue(file_round.edit_round(args,hmi.check)["success"])
        saved = self.snapshot()
        with patch.object(file_recovery.Guard, "seal", update):
            with self.assertRaisesRegex(ValueError, "Source changed"):
                undo_request(RequestHistory(self.entry,request),hmi.check)
        self.assertEqual(self.snapshot(), {**saved,target:saved[target]+b"\n"})
        self.assertTrue(undo_request(RequestHistory(self.entry,request),hmi.check)["success"])
        self.assertEqual(self.snapshot(), {**before,target:before[target]+b"\n\n"})

    def test_nested_file_inside_changes_identifies_location_and_leaves_project_intact(self):
        plan = round_plan(self.root)
        manifest = plan["files"][0]
        lua = dict(path="pages/shift.lua", expectedSha256=None,
                   changes=[dict(op="appendText", newText="-- shift\n")])
        page = dict(op="createPage", page=dict(read(self.ui), ui_code="shift"))
        for i, files in enumerate(([], [manifest])):
            files.append(dict(path="pages/shift.tui", expectedSha256=None,
                              changes=[page, lua] if i else [page, lua, manifest]))
            with self.subTest(fileIndex=i):
                write(self.plan, dict(plan, files=files))
                before = self.snapshot()
                with self.assertRaisesRegex(ValueError, rf"files\[{i}\]\.changes\[1\].*nested file"):
                    self.edit()
                self.assertEqual(self.snapshot(), before)
                self.assertFalse(self.receipt.exists())

    def test_created_page_undo_keeps_case_only_renames(self):
        target = self.ui.with_name("shift.tui")
        plan = round_plan(self.root)
        plan["files"] = [
            dict(path="pages/shift.tui", expectedSha256=None,
                 changes=[dict(op="createPage", page=dict(read(self.ui), ui_code="shift"))]),
            dict(path="pages/shift.lua", expectedSha256=None,
                 changes=[dict(op="appendText", newText="-- shift\n")])]
        write(self.plan, plan)
        before = self.snapshot()
        self.assertTrue(self.edit()["success"])
        for path in (target, target.with_suffix(".lua")):
            with self.subTest(path=path):
                renamed = path.rename(path.with_suffix(path.suffix.upper()))
                manual = self.snapshot()
                if path.exists():  # Case-insensitive filesystem
                    with self.assertRaisesRegex(ValueError, "Page path changed"):
                        self.edit("undo")
                else:
                    self.assertFalse(self.edit("undo")["success"])
                self.assertEqual(manual, self.snapshot())
                renamed.rename(path)
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(before, self.snapshot())

    def test_undo_after_reload_preserves_later_unrelated_manual_edits(self):
        before = self.snapshot()
        write(self.plan, round_plan(self.root))
        self.assertTrue(self.edit()["success"])
        self.assertEqual(read(self.ui)["widgets"][0]["props"]["text"], "确认状态")
        self.assertIn("确认完成", self.lua.read_text(encoding="utf-8"))
        self.assertNotIn("确认完成", self.receipt.read_text(encoding="utf-8"))
        page = read(self.ui)
        page["widgets"][0]["x"] = 120
        write(self.ui, page)
        self.assertTrue(self.edit("undo")["success"])
        self.assertEqual(read(self.ui)["widgets"][0]["x"], 120)
        self.assertEqual(read(self.ui)["widgets"][0]["props"]["text"], "确认反馈")
        for file, content in before.items():
            if file != self.ui:
                self.assertEqual(file.read_bytes(), content)
        with self.assertRaisesRegex(ValueError, "Preserve existing output"):
            self.edit("undo")

    def test_same_field_conflict_does_not_partially_undo(self):
        write(self.plan, round_plan(self.root))
        self.edit()
        page = read(self.ui)
        page["widgets"][0]["props"]["text"] = "手工修改"
        write(self.ui, page)
        self.lua.write_bytes(self.lua.read_bytes()+b"\n-- manual\n")
        before = self.snapshot()
        result = self.edit("undo")
        self.assertFalse(result["success"])
        self.assertEqual(len(result["conflicts"]), 2)
        self.assertEqual(self.snapshot(), before)

    def test_array_reorder_cannot_target_another_widget_with_same_text(self):
        write(self.plan, round_plan(self.root))
        self.edit()
        page = read(self.ui)
        page["widgets"].reverse()
        page["widgets"][0]["props"]["text"] = "确认状态"
        write(self.ui, page)
        before = self.snapshot()
        self.assertFalse(self.edit("undo")["success"])
        self.assertEqual(before, self.snapshot())

    def test_invalid_staged_json_or_stale_last_file_writes_nothing(self):
        plan = round_plan(self.root)
        plan["files"][2]["changes"].append(dict(op="replace", pathComponents=["widgets",0,"widgetType"],
                                                oldValue="button", newValue="missing_control"))
        write(self.plan, plan)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Offline validation failed"):
            self.edit()
        self.assertEqual(before, self.snapshot())
        write(self.plan, round_plan(self.root))
        self.lua.write_bytes(self.lua.read_bytes()+b"\n-- manual\n")
        before = self.snapshot()
        self.assertFalse(self.edit()["success"])
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.receipt.exists())

    def test_interruption_restores_changed_files(self):
        write(self.plan, round_plan(self.root))
        before = self.snapshot()
        replace = hmi_tasks.os.replace
        def interrupt(src, dst):
            if dst == self.ui:
                raise OSError("injected interruption")
            return replace(src, dst)
        with patch.object(hmi_tasks.os, "replace", side_effect=interrupt):
            with self.assertRaisesRegex(ValueError, "prior writes restored"):
                self.edit()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.receipt.exists())

    def test_project_copy_or_changed_plan_cannot_replay(self):
        plan = round_plan(self.root)
        write(self.plan, plan)
        clone = self.root.parent / "clone"
        shutil.copytree(self.root, clone)
        args = SimpleNamespace(project=clone, command="apply", changes_file=self.plan, receipt=self.receipt)
        with self.assertRaisesRegex(ValueError, "Wrong project location"):
            file_round.edit_round(args, hmi.check)
        self.edit()
        plan["files"][0]["changes"][0]["oldValue"] = "different prior title"
        write(self.plan, plan)
        with self.assertRaisesRegex(ValueError, "Receipt does not match"):
            self.edit("undo")
        self.assertEqual(read(self.entry)["displayName"], "设备监控")

    def test_lua_syntax_rejected_before_writing_and_never_executed(self):
        try:
            hmi_tasks.lua_executable(None)
        except hmi_tasks.TaskError:
            self.skipTest("Optional Lua compiler unavailable")
        plan = round_plan(self.root)
        plan["files"][-1]["changes"][0]["newText"] = "function missing("
        write(self.plan, plan)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, r"home.lua:\d+"):
            self.edit()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(file_round._check_lua("page.lua", b"error('must never execute')"), "passed")

    def test_preview_failure_or_later_edit_is_not_reported_as_a_new_image(self):
        write(self.plan, round_plan(self.root))
        receipt = self.edit()
        args = SimpleNamespace(project=self.root, receipt=self.receipt, designer=self.root.parent/"missing")
        self.assertEqual(hmi.preview_edits(args, receipt)["status"], "incomplete")
        args.designer = Path(sys.executable)
        self.ui.write_bytes(self.ui.read_bytes()+b"\n")
        with patch.object(hmi.subprocess, "run") as run:
            result = hmi.preview_edits(args, receipt)
        self.assertFalse(run.called)
        self.assertEqual(len(result["pages"]), 1)
        self.assertFalse(result["pages"][0]["success"])
        self.assertEqual(read(self.entry)["displayName"], "设备监控")

    def test_lua_only_preview_matches_the_saved_pair_and_distinguishes_legacy_receipts(self):
        plan = round_plan(self.root)
        plan["files"] = plan["files"][-1:]
        write(self.plan,plan)
        receipt = self.edit()
        self.assertEqual(receipt,read(self.receipt))
        self.assertEqual(receipt["files"][0]["pairedPageSha256"],hmi_tasks.sha(self.ui.read_bytes()))
        args = SimpleNamespace(project=self.root,receipt=self.receipt,designer=Path(sys.executable))
        original = self.snapshot()

        def preview(record, during=None):
            def export(command,**kwargs):
                marker = Path(command[-1])/"mock-export"
                marker.write_bytes(b"simulated")
                if during:
                    during.write_bytes(original[during]+b"\n")
                data = json.dumps(dict(success=True,imagePath=str(marker))).encode()
                return SimpleNamespace(returncode=0,stdout=data,stderr=b"")
            with patch.object(hmi.subprocess,"run",side_effect=export) as run:
                result = hmi.preview_edits(args,record)
            return run.called,result["pages"][0]

        called,row = preview(receipt)
        self.assertTrue(called and row["success"])
        self.assertEqual(row["scope"],"receiptStaticPage")
        for path in (self.ui,self.lua):
            for during in (False,True):
                with self.subTest(path=path.name,during=during):
                    if not during:
                        path.write_bytes(original[path]+b"\n")
                    called,row = preview(receipt,path if during else None)
                    self.assertEqual(called,during)
                    self.assertFalse(row["success"])
                    self.assertFalse(row.get("imagePath"))
                    path.write_bytes(original[path])
        legacy = read(self.receipt)
        del legacy["files"][0]["pairedPageSha256"]
        self.ui.write_bytes(original[self.ui]+b"\n")
        called,row = preview(legacy)
        self.assertTrue(called and row["success"])
        self.assertEqual(row["scope"],"currentStaticPage")
        self.assertEqual(row["pageSha256"],hmi_tasks.sha(self.ui.read_bytes()))
        write(self.receipt,legacy)
        undone = self.edit("undo")
        self.assertEqual(undone["files"][0]["pairedPageSha256"],row["pageSha256"])
        self.assertEqual(self.ui.read_bytes(),original[self.ui]+b"\n")

    def test_lua_only_save_rechecks_paired_page_just_before_publishing(self):
        import file_recovery
        plan = round_plan(self.root)
        plan["files"] = plan["files"][-1:]
        write(self.plan,plan)
        before = self.snapshot()
        seal = file_recovery.Guard.seal
        def update(*args,**kwargs):
            seal(*args,**kwargs)
            self.ui.write_bytes(before[self.ui]+b"\n")
        with patch.object(file_recovery.Guard,"seal",update):
            with self.assertRaisesRegex(ValueError,"Paired source changed"):
                self.edit()
        self.assertEqual(self.snapshot(),{**before,self.ui:before[self.ui]+b"\n"})
        self.assertFalse(self.receipt.exists())

    def test_concurrent_write_during_commit_is_not_lost(self):
        write(self.plan, round_plan(self.root))
        before = self.snapshot()
        replace = hmi_tasks.os.replace
        def concurrent(src, dst):
            replace(src, dst)
            if dst == self.lua:
                self.ui.write_bytes(before[self.ui] + b"\n")
        with patch.object(hmi_tasks.os, "replace", side_effect=concurrent):
            with self.assertRaises(hmi_tasks.TaskError) as rejected:
                self.edit()
        self.assertEqual(rejected.exception.code, "partial_commit")
        self.assertEqual(self.ui.read_bytes(), before[self.ui] + b"\n")
        self.assertEqual(self.entry.read_bytes(), before[self.entry])
        self.assertEqual(read(self.receipt)["originals"], [])
        self.assertFalse((self.root / ".hmi-task.lock").exists())

    def test_inspect_lists_empty_page_folders_without_changing_source_pagination(self):
        before = hmi.inspect_project(self.root)
        self.assertEqual(before["pageFolders"], [])
        for relative in ("Line/空目录", "Line/续页", "Other"):
            (self.ui.parent / relative).mkdir(parents=True)
        after = hmi.inspect_project(self.entry)
        self.assertEqual(before["sources"], after["sources"])
        self.assertEqual(before["total"], after["total"])
        self.assertEqual(after["pageFolders"], ["pages/Line", "pages/Line/空目录", "pages/Line/续页", "pages/Other"])
        first = hmi.inspect_project(self.entry, limit=2)
        self.assertIsNone(first["nextOffset"])
        self.assertEqual(first["nextFolderOffset"], 2)
        second = hmi.inspect_project(self.entry, offset=first["nextFolderOffset"], limit=2)
        self.assertEqual(second["sources"], [])
        self.assertEqual(first["pageFolders"] + second["pageFolders"], after["pageFolders"])
        self.assertIsNone(second["nextFolderOffset"])

    def test_plain_files_round_trip(self):
        page = hmi.inspect_project(self.root, limit=1)
        self.assertEqual(page["nextOffset"], 1)
        self.assertEqual(page["homePageId"], "home")
        self.assertEqual(page["projectId"], "project.file-edit")
        ui = page["sources"][0]
        self.assertEqual(ui["pageId"], page["homePageId"])
        self.assertEqual(ui["widgets"], 2)
        self.assertEqual(read(self.root / ui["path"])["widgets"][0]["props"]["text"], "确认反馈")
        self.assertIn('ui:set("ack_status", "已确认")', (self.root / ui["lua"]["path"]).read_text(encoding="utf-8"))
        next_page = hmi.inspect_project(self.entry, offset=page["nextOffset"], limit=1)
        self.assertIsNone(next_page["nextOffset"])
        device = next_page["sources"][0]
        self.assertEqual((device["deviceId"], device["points"]), ("0", 1))
        self.assertEqual(read(self.root / device["path"])["points"][0]["displayName"], "本地反馈")
        for item in (page["manifest"], ui, ui["lua"], device):
            self.assertFalse(Path(item["path"]).is_absolute())
            self.assertEqual(hashlib.sha256((self.root / item["path"]).read_bytes()).hexdigest(), item["sha256"])
        result = hmi.check(self.entry)
        self.assertTrue(result["success"], result.get("errors"))

    def import_report(self, **changes):
        report = dict(success=True, projectCreated=True, evidenceLevel="rea-guided-source-project-reader",
                      conversionStatus="created-with-unverified-semantics", losslessVerified=False,
                      outputPath=self.entry.as_posix(), sourceSha256="a"*64, partialSourceCatalog=False,
                      skippedObjectCount=1, partialObjectCount=4, unverifiedObjectCount=2,
                      outputProjectId=read(self.entry)["projectId"],
                      outputManifestSha256=hashlib.sha256(self.entry.read_bytes()).hexdigest(),
                      diagnostics=[dict(code="SOURCE_CONTROL_VISUAL_UNMAPPED", pageId=3, sourceRecordIndex=0,
                                        nativeType=7, rawRecordHex="DO_NOT_FORWARD"),
                                   dict(code="SOURCE_PICTURE_VISUAL_INCOMPLETE", pageId=2, sourceRecordIndex=5,
                                        gifInitialFrameOnly=True),
                                   dict(code="SOURCE_HOME_UNREAD", sourcePageId=4, fallbackPageId=2),
                                   dict(code="FUTURE_DIAGNOSTIC", payload="DO_NOT_FORWARD")])
        path = self.root.parent / "conversion.json"
        write(path, dict(report, **changes))
        return path

    def test_import_report_pagination_and_diagnostics_are_read_only(self):
        path = self.import_report()
        before, original = self.snapshot(), path.read_bytes()
        first = hmi.inspect_project(self.root, limit=2, import_report=path)
        report = first.pop("importReport")
        self.assertEqual(first, hmi.inspect_project(self.root, limit=2))
        self.assertIsNone(first["nextOffset"])
        self.assertEqual((report["association"], report["nextOffset"]), ("manifestMatched", 2))
        self.assertEqual(report["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(report["counts"]["unverifiedObjectCount"], 2)
        self.assertFalse(report["losslessVerified"])
        last = hmi.inspect_project(self.entry, report["nextOffset"], 2, import_report=path)["importReport"]
        self.assertIsNone(last["nextOffset"])
        rows = report["diagnostics"] + last["diagnostics"]
        self.assertEqual([row["category"] for row in rows], ["skipped", "partial", "needsReview", "unknown"])
        self.assertEqual((rows[0]["pageId"], rows[0]["sourceRecordIndex"]), (3, 0))
        self.assertTrue(rows[1]["gifInitialFrameOnly"])
        self.assertEqual((rows[2]["sourcePageId"], rows[2]["fallbackPageId"]), (4, 2))
        self.assertNotIn("DO_NOT_FORWARD", json.dumps(rows))
        self.assertNotIn("outputPath", report)
        self.assertEqual((before, original), (self.snapshot(), path.read_bytes()))

    def test_import_report_copied_project_and_later_edits(self):
        path = self.import_report()
        copy = self.root.parent / "moved"
        shutil.copytree(self.root, copy)
        first = hmi.inspect_project(copy, import_report=path)
        self.assertEqual(first["importReport"]["association"], "manifestMatched")
        self.assertFalse(first["importReport"]["outputPathMatches"])
        write(self.ui, dict(read(self.ui), displayName="人工修改"))
        later = hmi.inspect_project(self.root, import_report=path)
        self.assertEqual(later["importReport"]["association"], "manifestMatched")
        self.assertNotEqual(first["sources"][0]["sha256"], later["sources"][0]["sha256"])
        self.assertIn("unverified", later["importReport"]["coverage"])
        write(self.entry, dict(read(self.entry), displayName="手工修改"))
        self.assertEqual(hmi.inspect_project(self.root, import_report=path)["importReport"]["association"],
                         "manifestChanged")
        write(self.entry, dict(read(self.entry), projectId="replaced"))
        with self.assertRaisesRegex(ValueError, "project ID mismatch"):
            hmi.inspect_project(self.root, import_report=path)

    def test_import_report_legacy_path_only_and_untrusted_fields(self):
        path = self.import_report()
        data = read(path)
        for key in ("outputProjectId", "outputManifestSha256", "unverifiedObjectCount"):
            del data[key]
        write(path, data)
        legacy = hmi.inspect_project(self.root, import_report=path)["importReport"]
        self.assertEqual(legacy["association"], "pathOnly")
        self.assertIsNone(legacy["counts"]["unverifiedObjectCount"])
        write(path, dict(data, outputPath=str(self.root.parent / "other/project.tnp")))
        with self.assertRaisesRegex(ValueError, "Cannot associate"):
            hmi.inspect_project(self.root, import_report=path)
        for bad in (dict(success=False), dict(projectCreated=False), dict(losslessVerified=True),
                    dict(conversionStatus="failed"), dict(partialSourceCatalog=True),
                    dict(outputManifestSha256=""), dict(evidenceLevel="foreign"), dict(skippedObjectCount=True),
                    dict(diagnostics=[dict(code="SOURCE_PROJECT_PARTIAL", pageId=False)]),
                    dict(outputPath="elsewhere.tnp", outputManifestSha256="0"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hmi.inspect_project(self.root, import_report=self.import_report(**bad))

    def test_import_report_rechecks_project_replaced_during_inspection(self):
        path = self.import_report()
        original = Path.read_bytes
        def concurrent_read(file):
            data = original(file)
            if file == self.ui:
                write(self.entry, dict(read(self.entry), projectId="replaced"))
            return data
        with patch.object(Path, "read_bytes", concurrent_read), self.assertRaisesRegex(ValueError, "Source changed"):
            hmi.inspect_project(self.root, import_report=path)

    def test_ambiguous_and_outside_paths(self):
        shutil.copyfile(self.entry, self.root / "another.tnp")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            hmi.inspect_project(self.root)
        self.assertEqual(hmi.inspect_project(self.entry)["total"], 2)
        project = read(self.entry)
        project["paths"]["pages"] = "../outside"
        write(self.entry, project)
        with self.assertRaisesRegex(ValueError, "escapes"):
            hmi.inspect_project(self.entry)

    def test_custom_paths_and_optional_script(self):
        project = read(self.entry)
        project["paths"].update(pages="screens", devices="equipment")
        write(self.entry, project)
        (self.root / "pages").rename(self.root / "screens")
        (self.root / "device").rename(self.root / "equipment")
        (self.root / "screens/home.lua").unlink()
        summary = hmi.inspect_project(self.entry)
        self.assertEqual(summary["paths"], {"pages": "screens", "devices": "equipment"})
        self.assertEqual(summary["schemaVersion"], 1)
        page, device = summary["sources"]
        self.assertEqual(page["path"], "screens/home.tui")
        self.assertIsNone(page["lua"])
        self.assertEqual(device["path"], "equipment/local_hmi.json")


if __name__ == "__main__":
    unittest.main(verbosity=2)
