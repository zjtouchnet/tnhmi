"""Exercise native control creation/removal and paired Lua in real source trees."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SCRIPTS))
import file_round
import hmi
import hmi_tasks as io
import page_builder
from widget_round import allocate


def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def add(kind,ref,top=280):
    return dict(op="addWidget",tempRef=ref,widget=dict(type=kind,x=80,y=top,width=310,height=64))


def create_pair():
    button,label = add("button","ack"),add("label","status",380)
    button["widget"]["props"] = dict(text="确认")
    label["widget"]["props"] = dict(text="待确认")
    script = 'function onClick{{cid:ack}}()\n  ui:set("{{cid:status}}", "已确认")\nend\n'
    return [button,label],[dict(op="appendText",newText=script)]


def plan(root,changes,lua_changes=None):
    def entry(name,edits):
        path=root/name
        return dict(path=name,changes=edits,expectedSha256=io.sha(path.read_bytes()) if path.exists() else None)
    files = [entry("pages/home.tui",changes)]
    if lua_changes:
        files.insert(0,entry("pages/home.lua",lua_changes))
    return dict(projectId=io.read_json(root/"project.tnp")["projectId"],
                projectKey=io.project_key(root/"project.tnp"),files=files)


class WidgetRoundTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name).resolve()
        self.root=self.folder/"copy"
        shutil.copytree(SCRIPTS.parent/"assets/starter",self.root)
        self.ui=self.root/"pages/home.tui"
        self.lua=self.ui.with_suffix(".lua")
        self.args=SimpleNamespace(project=self.root,changes_file=self.folder/"plan.json",
                                  receipt=self.folder/"receipt.json",command="apply")

    def edit(self,changes,lua=None,validate=hmi.check):
        save(self.args.changes_file,plan(self.root,changes,lua))
        return file_round.edit_round(self.args,validate)

    def undo(self):
        self.args.command="undo"
        return file_round.edit_round(self.args,hmi.check)

    def snapshot(self):
        return {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def create_page_plan(self, with_lua=True):
        task = plan(self.root, [])
        page = io.read_json(self.ui)
        page.update(ui_code="shift", displayName="交接班")
        files = task["files"]
        files[0] = dict(path="pages/shift.tui", expectedSha256=None,
                        changes=[dict(op="createPage", page=page)])
        if with_lua:
            files.insert(0, dict(path="pages/shift.lua", expectedSha256=None,
                                 changes=[dict(op="appendText", newText="-- 交接班\n")]))
        save(self.args.changes_file, task)
        return task

    def test_create_page_and_set_home_undo_restores_both_files_and_home(self):
        before = self.snapshot()
        task = self.create_page_plan()
        manifest = self.root/"project.tnp"
        task["files"].insert(0, dict(path="project.tnp", expectedSha256=io.sha(manifest.read_bytes()),
                                     changes=[dict(op="replace", pathComponents=["homePageId"],
                                                   oldValue="home", newValue="shift")]))
        save(self.args.changes_file, task)
        result = file_round.edit_round(self.args, hmi.check)
        self.assertTrue(result["success"], result)
        self.assertEqual(io.read_json(manifest)["homePageId"], "shift")
        self.assertEqual(io.read_json(self.ui.with_name("shift.tui"))["ui_code"], "shift")
        self.assertEqual(self.lua.with_name("shift.lua").read_bytes(), "-- 交接班\n".encode())
        self.assertTrue(hmi.check(manifest)["success"])
        self.assertTrue(self.undo()["success"])
        self.assertEqual(before, self.snapshot())

    def test_create_page_grouped_undo_previews_original_home_and_preserves_manual_name(self):
        from request_history import RequestHistory, undo_request
        history = self.folder/"history"
        history.mkdir()
        entry = self.root/"project.tnp"
        self.args.changes_file = history/"0001.plan.json"
        task = self.create_page_plan()
        task["files"].append(dict(path=entry.name,expectedSha256=io.sha(entry.read_bytes()),
                                  changes=[dict(op="replace",pathComponents=["homePageId"],
                                                oldValue="home",newValue="shift")]))
        save(self.args.changes_file, task)
        RequestHistory(entry,history).enroll(self.args)
        self.assertTrue(file_round.edit_round(self.args,hmi.check)["success"])
        page = self.ui.with_name("shift.tui")
        self.args.changes_file = history/"0002.plan.json"
        task["files"] = [dict(path="pages/shift.tui",expectedSha256=io.sha(page.read_bytes()),
                              changes=[dict(op="replace",pathComponents=["displayName"],
                                            oldValue="交接班",newValue="夜班")])]
        save(self.args.changes_file, task)
        RequestHistory(entry,history).enroll(self.args)
        self.assertTrue(file_round.edit_round(self.args,hmi.check)["success"])
        save(entry, dict(io.read_json(entry), name="Manual"))
        undo = undo_request(RequestHistory(entry,history),hmi.check)
        self.assertTrue(undo["success"],undo)
        self.assertEqual(io.read_json(entry)["name"],"Manual")
        self.assertEqual(io.read_json(entry)["homePageId"],"home")
        self.assertFalse(page.exists() or page.with_suffix(".lua").exists())
        self.args.designer = self.folder/"designer"
        with patch.object(hmi,"export_page",return_value=dict(success=True,pageSha256=io.sha(self.ui.read_bytes()),
                                                             imagePath="test.png",output=str(self.folder))) as export:
            preview = hmi.preview_edits(self.args,undo)
            self.assertEqual([row["path"] for row in preview["pages"]],["pages/home.tui"])
            self.assertEqual(export.call_args.kwargs["expected"],io.sha(self.ui.read_bytes()))

    def test_create_page_native_unicode_name(self):
        task = self.create_page_plan(False)
        task["files"][0]["path"] = "pages/交接班.tui"
        task["files"][0]["changes"][0]["page"]["ui_code"] = "交接班"
        save(self.args.changes_file, task)
        self.assertTrue(file_round.edit_round(self.args,hmi.check)["success"])
        self.assertTrue(self.ui.with_name("交接班.tui").is_file())
        self.assertTrue(self.undo()["success"])

    def test_startup_page_preview_tracks_manifest_and_page_without_editing_the_tui(self):
        target = self.ui.with_name("shift.tui")
        save(target, dict(io.read_json(self.ui), ui_code="shift"))
        entry = self.root/"project.tnp"
        task = plan(self.root, [])
        task["files"] = [dict(path="project.tnp",expectedSha256=io.sha(entry.read_bytes()),
                              changes=[dict(op="replace",pathComponents=["homePageId"],
                                            oldValue="home",newValue="shift")])]
        save(self.args.changes_file, task)
        self.args.designer = self.folder/"designer"
        result = file_round.edit_round(self.args, hmi.check)
        def export(source,exe,folder,*,expected):
            self.assertEqual(expected,io.sha(source.read_bytes()))
            return dict(success=True,imagePath="test.png",pageSha256=expected,output=str(folder))
        with patch.object(hmi,"export_page",side_effect=export):
            preview = hmi.preview_edits(self.args,result)
            self.assertEqual(preview["status"],"ready")
            self.assertEqual([row["path"] for row in preview["pages"]],["pages/shift.tui"])
            content = entry.read_bytes()
            entry.write_bytes(content+b"\n")
            self.assertEqual(hmi.preview_edits(self.args,result)["status"],"incomplete")
            entry.write_bytes(content)
            undo = self.undo()
            self.assertEqual(hmi.preview_edits(self.args,undo)["pages"][0]["path"],"pages/home.tui")

    def test_create_page_static_rejects_orphan_module_before_and_after(self):
        self.create_page_plan(False)
        module = self.lua.with_name("shift.lua")
        module.write_bytes(b"return {}")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Lua"):
            file_round.edit_round(self.args, hmi.check)
        self.assertEqual(before, self.snapshot())
        module.unlink()
        self.assertTrue(file_round.edit_round(self.args, hmi.check)["success"])
        self.assertFalse(module.exists())
        module.write_bytes(b"return {helper=true}")
        manual = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Lua"):
            self.undo()
        self.assertEqual(manual, self.snapshot())
        module.unlink()
        self.assertTrue(self.undo()["success"])
        self.assertFalse(self.ui.with_name("shift.tui").exists())

    def test_create_page_requires_new_matching_pair_and_protects_later_edits(self):
        task = self.create_page_plan()
        script = self.lua.with_name("shift.lua")
        script.write_bytes(b"-- manual")
        before = self.snapshot()
        self.assertFalse(file_round.edit_round(self.args, hmi.check)["success"])
        self.assertEqual(before, self.snapshot())
        script.unlink()
        page = task["files"][1]["changes"][0]["page"]
        page["ui_code"] = "different"
        save(self.args.changes_file, task)
        with self.assertRaisesRegex(ValueError, "ui_code"):
            file_round.edit_round(self.args, hmi.check)
        self.assertFalse(script.exists())
        self.create_page_plan()
        self.assertTrue(file_round.edit_round(self.args, hmi.check)["success"])
        for path in [script, self.ui.with_name("shift.tui")]:
            unmodified = path.read_bytes()
            path.write_bytes(unmodified+b"\n")
            manual = self.snapshot()
            self.assertFalse(self.undo()["success"])
            self.assertEqual(manual, self.snapshot())
            path.write_bytes(unmodified)
        self.assertTrue(self.undo()["success"])

    def test_create_page_undo_keeps_later_navigation_and_pair(self):
        self.create_page_plan()
        self.assertTrue(file_round.edit_round(self.args, hmi.check)["success"])
        manifest = self.root/"project.tnp"
        save(manifest, dict(io.read_json(manifest), homePageId="shift"))
        manual = self.snapshot()
        with self.assertRaisesRegex(ValueError, "homePageId"):
            self.undo()
        self.assertEqual(manual, self.snapshot())

    def test_check_reads_shared_fields_once_and_refreshes_on_next_check(self):
        catalog=hmi.SKILL/"catalogs/controls/fields/label.json"
        local=self.folder/"label.json"
        shutil.copyfile(catalog,local)
        read=hmi.read_json
        calls=[]
        def lookup(path):
            if path==catalog:
                calls.append(path)
                return read(local)
            return read(path)

        with patch.object(hmi,"read_json",lookup):
            first=hmi.check(self.root/"project.tnp")
            self.assertTrue(first["success"],first)
            self.assertFalse(first["warnings"])
            self.assertEqual(calls,[catalog])
            fields=read(local)
            next(f for f in fields["fields"] if f["pathComponents"]==["props","text"])["type"]="integer"
            save(local,fields)
            second=hmi.check(self.root/"project.tnp")
            self.assertTrue(second["success"],second)
            self.assertEqual(calls,[catalog,catalog])
            self.assertCountEqual([w.split(":")[0] for w in second["warnings"] if "props.text" in w],
                                  ["home.tui/title_label","home.tui/description_label"])

    def test_designer_ids_lua_order_and_exact_undo(self):
        page=io.read_json(self.ui)
        page["widgets"][0]["widgetId"]="BT2"
        save(self.ui,page)
        self.lua.write_bytes(b"\xef\xbb\xbf-- local\r\nfunction onClickbt7() end\r\n")
        before=self.snapshot()
        result=self.edit(*create_pair())
        self.assertTrue(result["success"],result)
        row=next(f for f in result["files"] if f["path"].endswith(".tui"))
        self.assertEqual(row["tempRefMap"],dict(ack="bt8",status="la1"))
        self.assertEqual([w["widgetId"] for w in io.read_json(self.ui)["widgets"]][-2:],["bt8","la1"])
        self.assertIn('onClickbt8()\r\n  ui:set("la1", "已确认")'.encode(),self.lua.read_bytes())
        self.assertTrue(self.lua.read_bytes().startswith(before[self.lua]))
        self.assertNotIn("onClick",self.args.receipt.read_text(encoding="utf-8"))
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_add_pair_to_missing_lua_and_reopen(self):
        self.lua.unlink()
        changes,lua=create_pair()
        changes.append(dict(op="replace",pathComponents=["widgets",0,"x"],oldValue=48,newValue=68))
        self.assertTrue(self.edit(changes,lua)["success"])
        self.assertTrue(self.lua.exists())
        page=io.read_json(self.ui)
        page["widgets"][1]["props"]["note"]="人工编辑"
        save(self.ui,page)
        self.assertTrue(self.undo()["success"])
        page=io.read_json(self.ui)
        self.assertFalse(self.lua.exists())
        self.assertEqual(len(page["widgets"]),2)
        self.assertEqual(page["widgets"][0]["x"],48)
        self.assertEqual(page["widgets"][1]["props"]["note"],"人工编辑")

    def test_reordered_new_widget_edited_by_user_causes_no_partial_undo(self):
        self.assertTrue(self.edit(*create_pair())["success"])
        page=io.read_json(self.ui)
        page["widgets"].reverse()
        page["widgets"][0]["x"]=43
        save(self.ui,page)
        before=self.snapshot()
        self.assertFalse(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_remove_bound_control_preserves_others_and_restores_binding(self):
        page=io.read_json(self.ui)
        page["bindings"]=[dict(controlId=w["widgetId"],variableId="1001",propertyName="text") for w in page["widgets"]]
        save(self.ui,page)
        before=self.snapshot()
        result=self.edit([dict(op="removeWidget",widgetId="title_label")])
        self.assertTrue(result["success"])
        self.assertEqual(io.read_json(self.ui)["bindings"],page["bindings"][1:])
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_existing_script_dependency_blocks_removal(self):
        self.lua.write_bytes(b'function refresh() ui:set("title_label", "123") end\n')
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Lua widget reference"):
            self.edit([dict(op="removeWidget",widgetId="title_label")])
        self.assertEqual(self.snapshot(),before)

    def test_copy_group_remaps_only_local_events_actions_and_bindings(self):
        page=io.read_json(self.ui)
        first,second=page["widgets"]
        first["group_id"]=second["group_id"]=3
        first["props"]["vendor"]={"raw":[True,4,"title_label"]}
        page["bindings"]=[dict(controlId="description_label",variableId="1001",propertyName="text")]
        steps=[
            dict(actionType="control.update",parameters=dict(target="DESCRIPTION_LABEL",property="text",
                 value=dict(sourceType="controlProperty",controlProperty=dict(controlId="title_label")))),
            dict(actionType="event.invoke",parameters=dict(eventId="e2")),
            dict(actionType="event.invoke",parameters=dict(eventId="outside")),
            dict(actionType="page.navigate",parameters=dict(target="title_label")),
            dict(actionType="control.batchUpdate",parameters=dict(updates=[dict(target="title_label")]))]
        for w,name,s in ((first,"e1",steps),(second,"e2",[])):
            w["props"]["interactions"]=dict(schemaVersion=2,events=[dict(id=name,trigger="click",steps=s)])
        save(self.ui,page)
        before=self.snapshot()
        copy=dict(op="copyWidgets",sources=dict(description_label="msg",title_label="title"),dx=10,dy=400)
        # A copied reference must not introduce another broken event/page link.
        with self.assertRaisesRegex(ValueError, "New broken reference"):
            self.edit([copy])
        self.assertEqual(self.snapshot(),before)
        external = io.read_json(self.ui)
        outside = external["widgets"][0]
        external.update(ui_code="title_label", widgets=[outside], bindings=[])
        outside["props"]["interactions"]["events"] = [dict(id="outside",trigger="click",steps=[])]
        save(self.ui.with_name("title_label.tui"),external)
        before=self.snapshot()
        result=self.edit([copy])
        self.assertTrue(result["success"],result)
        new=io.read_json(self.ui)
        self.assertEqual(new["widgets"][:2],page["widgets"])
        a,b=new["widgets"][2:]
        self.assertEqual(result["files"][0]["tempRefMap"],dict(title="la1",msg="la2"))
        self.assertEqual((a["x"],a["y"],a["group_id"],b["group_id"]),(58,440,1,1))
        self.assertEqual(a["props"]["vendor"],first["props"]["vendor"])
        e1,e2=[w["props"]["interactions"]["events"][0] for w in (a,b)]
        self.assertTrue(e2["id"].startswith("event.la2.click."))
        params=[step["parameters"] for step in e1["steps"]]
        self.assertEqual(params[0]["target"],"la2")
        self.assertEqual(params[0]["value"]["controlProperty"]["controlId"],"la1")
        self.assertEqual(params[1]["eventId"],e2["id"])
        self.assertEqual(params[2]["eventId"],"outside")
        self.assertEqual(params[3]["target"],"title_label")
        self.assertEqual(params[4]["updates"][0]["target"],"la1")
        self.assertEqual(new["bindings"][1],dict(page["bindings"][0],controlId="la2"))
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_delete_with_manual_edit_preserves_widget_positions_and_other_callback(self):
        self.lua.write_bytes(b"function onClickother_title_label() end\n")
        self.assertTrue(self.edit([dict(op="removeWidget",widgetId="title_label")])["success"])
        page=io.read_json(self.ui)
        page["widgets"][0]["props"]["text"]="new manual note"
        save(self.ui,page)
        self.assertTrue(self.undo()["success"])
        restored=io.read_json(self.ui)["widgets"]
        self.assertEqual([w["widgetId"] for w in restored],["title_label","description_label"])
        self.assertEqual(restored[1]["props"]["text"],"new manual note")

    def test_remove_requires_resolving_action_target(self):
        page=io.read_json(self.ui)
        step=dict(actionType="control.update",parameters=dict(target="title_label",property="text",value="test"))
        page["widgets"][1]["props"]["interactions"]=dict(schemaVersion=2,events=[dict(id="e",trigger="click",steps=[step])])
        save(self.ui,page)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Remaining action target"):
            self.edit([dict(op="removeWidget",widgetId="title_label")])
        self.assertEqual(self.snapshot(),before)

    def test_event_invoked_from_another_page_is_found_and_protected(self):
        from project_references import references
        page=io.read_json(self.ui)
        props=page["widgets"][0]["props"]
        props["interactions"]=dict(schemaVersion=2,events=[dict(id="home.click",trigger="click",steps=[])])
        save(self.ui,page)
        page["ui_code"]="detail"
        step=dict(actionType="event.invoke",parameters=dict(eventId="home.click"))
        props["interactions"]["events"]=[dict(id="detail.click",trigger="click",steps=[step])]
        save(self.ui.with_name("detail.tui"),page)
        query=SimpleNamespace(page="home",widget="title_label",point=None,device=None,offset=0,limit=20)
        result=references(hmi.project_sources(self.root),query)
        self.assertTrue(any(m["kind"]=="eventInvocation" and m["pageId"]=="detail" for m in result["matches"]))
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"event.invoke refers to removed event"):
            self.edit([dict(op="removeWidget",widgetId="title_label")])
        self.assertEqual(self.snapshot(),before)

    def test_replace_delete_and_append_script_in_one_round(self):
        old='function onClicktitle_label()\r\n  ui:show("title_label")\r\nend'
        self.lua.write_bytes(('-- 备注\r\n'+old+'\r\nfunction helper() return "old" end\r\n').encode("utf-8-sig"))
        before=self.snapshot()
        changes,script=create_pair()
        changes.insert(0,dict(op="removeWidget",widgetId="title_label"))
        script.extend([dict(op="replaceText",oldText=old,newText=""),
                       dict(op="replaceText",oldText='"old"',newText='"{{cid:status}}"')])
        self.assertTrue(self.edit(changes,script)["success"])
        text=self.lua.read_bytes().decode("utf-8-sig")
        self.assertNotIn("title_label",text)
        self.assertIn('return "la1"',text)
        self.assertIn("-- 备注\r\n",text)
        self.assertIn("function onClickbt1()\r\n",text)
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_duplicate_callback_does_not_silently_replace_user_behavior(self):
        self.lua.write_bytes(b'function onClicktitle_label() return true end\n')
        before=self.snapshot()
        result=self.edit([add("label","more")],
            [dict(op="appendText",newText="onClicktitle_label = function() return false end")])
        self.assertFalse(result["success"])
        self.assertIn("Duplicate Lua widget callback",str(result["conflicts"]))
        self.assertEqual(self.snapshot(),before)

    def test_replaced_page_identity_prevents_undo(self):
        self.assertTrue(self.edit(*create_pair())["success"])
        page=io.read_json(self.ui)
        page["ui_code"]="other"
        save(self.ui,page)
        before=self.snapshot()
        self.assertFalse(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_undo_keeps_manual_order_even_without_other_changes(self):
        self.assertTrue(self.edit(*create_pair())["success"])
        page=io.read_json(self.ui)
        page["widgets"].reverse()
        save(self.ui,page)
        self.assertTrue(self.undo()["success"])
        self.assertEqual([w["widgetId"] for w in io.read_json(self.ui)["widgets"]],
                         ["description_label","title_label"])

    def source_pair(self):
        page=io.read_json(self.ui)
        for w in page["widgets"]:
            w["group_id"]=1
        save(self.ui,page)
        other=self.ui.with_name("other.tui")
        page["ui_code"]="other"
        a,b=page["widgets"]
        a["props"]["text"]="源页手改"
        page["bindings"]=[dict(controlId="description_label",variableId="1001",propertyName="text")]
        for widget,event,steps in ((a,"first",[
                dict(actionType="control.update",parameters=dict(target="description_label",property="text")),
                dict(actionType="event.invoke",parameters=dict(eventId="second"))]),(b,"second",[])):
            widget["props"]["interactions"]=dict(schemaVersion=2,events=[dict(
                id=event,trigger=dict(type="click",parameters={}),steps=steps)])
        save(other,page)
        return other,dict(op="copyWidgets",sourcePath="pages/other.tui",expectedSourceSha256=io.sha(other.read_bytes()),
                          sources=dict(title_label="title",description_label="note"),dx=0,dy=440)

    def test_cross_page_copy_uses_source_and_remaps_events_group_binding_and_explicit_lua(self):
        other,copy=self.source_pair()
        other.with_suffix(".lua").write_bytes(b'function onClicktitle_label() ui:set("description_label","ok") end\n')
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"paired Lua"):
            self.edit([copy])
        self.assertEqual(before,self.snapshot())
        script='function onClick{{cid:title}}() ui:set("{{cid:note}}","ok") end\n'
        result=self.edit([copy],[dict(op="appendText",newText=script)])
        self.assertTrue(result["success"],result)
        row=next(r for r in result["files"] if r["path"].endswith(".tui"))
        self.assertEqual(row["crossPageCopies"][0]["widgetIdMap"],dict(title_label="la1",description_label="la2"))
        doc=io.read_json(self.ui)
        a,b=doc["widgets"][-2:]
        self.assertEqual(doc["widgets"][:2],json.loads(before[self.ui])["widgets"])
        self.assertEqual((a["group_id"],b["group_id"],a["props"]["text"]),(2,2,"源页手改"))
        first,second=(w["props"]["interactions"]["events"][0] for w in (a,b))
        self.assertEqual(first["trigger"],dict(type="click",parameters={}))
        self.assertTrue(second["id"].startswith("event.la2.click."))
        self.assertEqual(first["steps"][0]["parameters"]["target"],"la2")
        self.assertEqual(first["steps"][1]["parameters"]["eventId"],second["id"])
        self.assertEqual(doc["bindings"][0]["controlId"],"la2")
        self.assertIn(b'onClickla1() ui:set("la2"',self.lua.read_bytes())
        self.assertTrue(self.undo()["success"])
        self.assertEqual(self.snapshot(),before)

    def test_cross_page_review_external_targets_stale_file_and_dynamic_lua(self):
        other,copy=self.source_pair()
        before=self.snapshot()
        for wrong,reason in ((dict(copy,expectedSourceSha256="0"*64),"expectedSourceSha256"),
                             (dict(copy,sources={"title_label":"one"}),"description_label")):
            result=self.edit([wrong])
            self.assertIn(reason,str(result["conflicts"]))
            self.assertEqual(self.snapshot(),before)
        script=other.with_suffix(".lua")
        script.write_bytes(b'ui:set(id,"x")\n')
        with self.assertRaisesRegex(ValueError,"dynamic ui:set"):
            self.edit([copy])
        script.write_bytes(b'local cards=ui:getListView(id)\n')
        with self.assertRaisesRegex(ValueError,"dynamic ui:getListView"):
            self.edit([copy])
        self.assertEqual(self.ui.read_bytes(),before[self.ui])
        script.write_bytes(b"-- no callback\n")
        def race(*args,**kw):
            other.write_bytes(other.read_bytes()+b" ")
            return hmi.check(*args,**kw)
        with self.assertRaisesRegex(ValueError,"source changed"):
            self.edit([copy],validate=race)
        self.assertEqual(self.ui.read_bytes(),before[self.ui])
        self.assertEqual(other.read_bytes(),before[other]+b" ")

    def test_cross_page_transfer_never_embeds_destination_into_itself(self):
        other,copy=self.source_pair()
        page=io.read_json(other)
        page["widgets"].append(page_builder.Builder().widget(dict(
            type="ui_list",id="rows",x=10,y=340,props=dict(templateUiCode="home"))))
        save(other,page)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"embedding cycle"):
            self.edit([dict(copy,expectedSourceSha256=io.sha(other.read_bytes()),sources=dict(rows="newRows"))])
        self.assertEqual(self.snapshot(),before)

    def test_cross_page_move_source_first_second_write_failure_then_manual_edit_and_undo(self):
        other,copy=self.source_pair()
        before=self.snapshot()
        doc=plan(self.root,[copy])
        doc["files"].insert(0,dict(path=copy["sourcePath"],expectedSha256=copy["expectedSourceSha256"],
                               changes=[dict(op="removeWidget",widgetId=k) for k in copy["sources"]]))
        save(self.args.changes_file,doc)
        replace=io._replace_checked
        def fail(source,destination,current,*args):
            if current==self.ui:
                self.assertEqual(io.read_json(other)["widgets"],[])
                raise OSError("simulated second write failure")
            return replace(source,destination,current,*args)
        with patch.object(io,"_replace_checked",fail),self.assertRaises(io.TaskError) as failure:
            file_round.edit_round(self.args,hmi.check)
        self.assertEqual(failure.exception.code,"commit_rolled_back")
        self.assertEqual(self.snapshot(),before)
        self.assertFalse(self.args.receipt.exists())
        self.assertTrue(file_round.edit_round(self.args,hmi.check)["success"])
        page=io.read_json(self.ui)
        page["widgets"][0]["props"]["text"]="后续人工修改"
        save(self.ui,page)
        self.assertTrue(self.undo()["success"])
        self.assertEqual(other.read_bytes(),before[other])
        expected=json.loads(before[self.ui])
        expected["widgets"][0]["props"]["text"]="后续人工修改"
        self.assertEqual(io.read_json(self.ui),expected)

    def test_cross_page_rechecks_source_after_staging(self):
        import file_recovery
        other,copy=self.source_pair()
        before=self.snapshot()
        seal=file_recovery.Guard.seal
        def external_edit(*args,**kwargs):
            seal(*args,**kwargs)
            other.write_bytes(before[other]+b"\n")
        with patch.object(file_recovery.Guard,"seal",external_edit):
            with self.assertRaisesRegex(ValueError,"source changed"):
                self.edit([copy])
        self.assertEqual(self.snapshot(),{**before,other:before[other]+b"\n"})
        self.assertFalse(self.args.receipt.exists())

    def test_copy_native_trigger_and_cross_page_external_event_review(self):
        other,copy=self.source_pair()
        source=io.read_json(other)
        event=source["widgets"][0]["props"]["interactions"]["events"][0]
        event["steps"]=event["steps"][1:]
        save(other,source)
        copy.update(expectedSourceSha256=io.sha(other.read_bytes()),sources=dict(title_label="title"))
        before=self.snapshot()
        result=self.edit([copy])
        self.assertIn("external event.invoke",str(result["conflicts"]))
        self.assertEqual(before,self.snapshot())
        save(self.ui,dict(source,ui_code="home"))
        self.assertTrue(self.edit([dict(op="copyWidgets",sources=copy["sources"],dx=0,dy=340)])["success"])
        duplicate=io.read_json(self.ui)["widgets"][-1]["props"]["interactions"]["events"][0]
        self.assertTrue(duplicate["id"].startswith("event.la1.click."))
        self.assertEqual(duplicate["trigger"],event["trigger"])
        self.assertEqual(duplicate["steps"],event["steps"])

    def test_move_undo_rejects_reused_group_then_keeps_independent_manual_group(self):
        other,copy=self.source_pair()
        doc=plan(self.root,[copy])
        doc["files"].append(dict(path=copy["sourcePath"],expectedSha256=copy["expectedSourceSha256"],
                                 changes=[dict(op="removeWidget",widgetId=k) for k in copy["sources"]]))
        save(self.args.changes_file,doc)
        self.assertTrue(file_round.edit_round(self.args,hmi.check)["success"])
        page=io.read_json(other)
        page["widgets"]=[dict(w,widgetId="manual"+str(i)) for i,w in enumerate(io.read_json(self.ui)["widgets"][:2])]
        save(other,page)
        before=self.snapshot()
        result=self.undo()
        self.assertIn("independent group_id 1",str(result["conflicts"]))
        self.assertEqual(self.snapshot(),before)
        for w in page["widgets"]:
            w["group_id"]=8
        save(other,page)
        self.assertTrue(self.undo()["success"])
        groups={w["widgetId"]:w["group_id"] for w in io.read_json(other)["widgets"]}
        self.assertEqual(groups,dict(title_label=1,description_label=1,manual0=8,manual1=8))

    def test_undo_preserves_later_list_reference_and_ignores_other_pages(self):
        from project_references import _calls
        other,_=self.source_pair()
        edits=[add("ui_list","rows"),add("list_view","cards",400)]
        for op in edits:
            op["widget"]["props"]=dict(templateUiCode="other")
        result=self.edit(edits)
        ids=result["files"][0]["tempRefMap"]
        original=self.lua.read_bytes()
        for script in (f'local l=ui:getListView("{ids["cards"]}")',
                       f'local list=CLuaListViewUtil(); list:setWnd(ui:getDialogCode(),"{ids["cards"]}")',
                       f'local rows=CLuaUIListUtil(); rows:setWnd(ui:getDialogCode(),"{ids["rows"]}")'):
            self.lua.write_bytes(original+b"\n"+script.encode())
            before=self.snapshot()
            with self.assertRaisesRegex(ValueError,"Lua widget reference"):
                self.undo()
            self.assertEqual(self.snapshot(),before)
        untouched=f'local rows=CLuaUIListUtil(); rows:setWnd("other","{ids["rows"]}")\n' \
                  f'-- ui:getListView("{ids["cards"]}")\nlocal x=ui:getListView(dynamicId)\n'
        self.lua.write_bytes(original+b"\n"+untouched.encode())
        self.assertNotIn("setWnd",[m for _,m,_ in _calls(untouched)])
        self.assertTrue(self.undo()["success"])
        self.assertTrue(self.lua.read_bytes().endswith(untouched.encode()))

    def test_cross_page_layout_review_preserves_placement_and_ignores_old_pairs(self):
        _,copy=self.source_pair()
        page=io.read_json(self.ui)
        page["widgets"][1].update(y=40)  # Two existing labels already overlap.
        save(self.ui,page)
        before=self.snapshot()
        result=self.edit([dict(copy,dx=10,dy=5)])
        self.assertTrue(result["success"],result)
        row=result["files"][0]
        self.assertEqual(row["layoutReview"],dict(truncated=False,overlaps=[
            dict(newWidgetId="la1",otherWidgetId="title_label",otherIsNew=False,
                 area=dict(x=58,y=45,width=1190,height=67)),
            dict(newWidgetId="la1",otherWidgetId="description_label",otherIsNew=False,
                 area=dict(x=58,y=45,width=1200,height=43))]))
        self.assertEqual(io.read_json(self.args.receipt)["files"][0]["layoutReview"],row["layoutReview"])
        self.assertEqual([(w["x"],w["y"]) for w in io.read_json(self.ui)["widgets"][-2:]],[(58,45),(58,149)])
        self.assertTrue(self.undo()["success"])
        self.assertEqual(before,self.snapshot())

    def test_cross_page_layout_only_visible_content_and_unique_new_pairs(self):
        from widget_round import edit_widgets
        page=io.read_json(self.ui)
        w=page["widgets"][0]
        other=dict(w,widgetId="confirm",widgetType="button",width=90)
        source=dict(page,widgets=[other,dict(w,widgetId="hidden",visible=False)])
        page["widgets"]=[dict(w,widgetId=kind,widgetType=kind)
                         for kind in ("line","picture","group","rect","shape","tab","dock")]
        page["widgets"].extend([dict(w,widgetId="covered",visible=False),dict(w,widgetId="right",x=138),
                                dict(w,widgetId="below",y=112)])
        raw=json.dumps(page).encode()
        op=dict(op="copyWidgets",sourcePath="pages/other.tui",sources=dict(confirm="first",hidden="ignore"),
                dx=0,dy=0)
        def run(*edits):
            return edit_widgets(raw,edits,b"",load_source=lambda path,sha:source)[1]
        self.assertNotIn("layoutReview",run(op))
        pair=run(op,dict(op,sources=dict(confirm="second"),dx=45))
        self.assertEqual(pair["layoutReview"]["overlaps"],[
            dict(newWidgetId="bt1",otherWidgetId="bt2",otherIsNew=True,area=dict(x=93,y=40,width=45,height=72)),
            dict(newWidgetId="bt2",otherWidgetId="right",otherIsNew=False,area=dict(x=138,y=40,width=45,height=72))])
        self.assertNotIn("layoutReview",run(dict(op="copyWidgets",sources=dict(right="same"),dx=0,dy=0)))

    def test_cross_page_layout_review_caps_large_pages(self):
        from widget_round import edit_widgets
        page=io.read_json(self.ui)
        w=page["widgets"][0]
        source=dict(page,widgets=[dict(w,widgetType="lcd")])
        op=dict(op="copyWidgets",sourcePath="pages/other.tui",sources=dict(title_label="value"),dx=0,dy=0)
        for count in (20,2000):
            page["widgets"]=[dict(w,widgetId=f"list{i}",widgetType="ui_list") for i in range(count)]
            _,row=edit_widgets(json.dumps(page).encode(),[op],b"",load_source=lambda path,sha:source)
            review=row["layoutReview"]
            self.assertEqual(review["truncated"],count>20)
            self.assertEqual([r["otherWidgetId"] for r in review["overlaps"]],[f"list{i}" for i in range(20)])

    def test_two_sources_with_swapped_callback_literals_require_review_without_rewriting(self):
        other,copy=self.source_pair()
        peer=other.with_name("peer.tui")
        save(peer,dict(io.read_json(other),ui_code="peer"))
        for p in (other,peer):
            p.with_suffix(".lua").write_bytes(b'function onClicktitle_label() ui:set("description_label","ok") end')
        second=dict(copy,sourcePath="pages/peer.tui",expectedSourceSha256=io.sha(peer.read_bytes()),dy=620,
                    sources=dict(title_label="second",description_label="secondNote"))
        script='function onClick{{cid:title}}() ui:set("{{cid:secondNote}}","x") end\n' \
               'function onClick{{cid:second}}() ui:set("{{cid:note}}","y") end\n'
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Unknown control gone"):
            self.edit([copy,second],[dict(op="appendText",newText=script.replace("{{cid:secondNote}}","gone"))])
        self.assertEqual(self.snapshot(),before)
        result=self.edit([copy,second],[dict(op="appendText",newText=script)])
        self.assertTrue(result["success"],result)
        row=next(r for r in result["files"] if r["path"].endswith(".tui"))
        links=[r["luaReview"][0] for r in row["crossPageCopies"]]
        self.assertEqual([(r["targetCallback"],r["expectedControlId"],r["actualControlId"]) for r in links],
                         [("onClickla1","la2","la4"),("onClickla3","la4","la2")])
        self.assertIn(b'onClickla1() ui:set("la4"',self.lua.read_bytes())
        self.assertTrue(self.undo()["success"])
        self.assertEqual(before,self.snapshot())

    def test_cross_page_another_function_cannot_stand_in_for_the_button(self):
        other,copy=self.source_pair()
        other.with_suffix(".lua").write_bytes(
            b'function onClicktitle_label()\n  ui:set("description_label", result())\nend\n')
        before=self.snapshot()
        script='function onClick{{cid:title}}()\n  local idle=true\nend\n'
        with self.assertRaisesRegex(ValueError,"paired Lua"):
            self.edit([copy],[dict(op="appendText",newText=script)])
        self.assertEqual(before,self.snapshot())
        script+='function elsewhere() ui:set("{{cid:note}}","different action") end\n'
        result=self.edit([copy],[dict(op="appendText",newText=script)])
        self.assertTrue(result["success"],result)
        row=next(r for r in result["files"] if r["path"].endswith(".tui"))
        alert,=row["crossPageCopies"][0]["luaReview"]
        lines=self.lua.read_text(encoding="utf-8").splitlines()
        self.assertEqual(alert,dict(reason="missingCallbackOperation",sourceCallback="onClicktitle_label",
                                    targetCallback="onClickla1",sourceLine=2,line=lines.index("function onClickla1()")+1,
                                    method="set",expectedControlId="la2"))
        self.assertIn('function elsewhere() ui:set("la2","different action") end',lines)
        self.assertTrue(self.undo()["success"])
        self.assertEqual(before,self.snapshot())

    def test_cross_page_handler_scope_branches_and_dynamic_targets(self):
        from widget_round import check_transfer_lua
        def inspect(body,source='ui:set("note",read())',extra='function other() ui:set("la2","other") end'):
            original=f'function onClickbutton()\n{source}\nend'
            target=f'onClickbt1 = function()\n{body}\nend\n{extra}'
            return check_transfer_lua("other.lua",original.encode(),target.encode(),dict(button="bt1",note="la2"))
        call='ui:set("la2",read().."sensitive")'
        for body,reason,actual in (
                (f'if enabled then {call} end',"conditionalCallbackOperation","la2"),
                ('if enabled then ui:set("manual",v) end',"differentCallbackTarget","manual"),
                ('local id="manual" ui:set(id,secret())',"dynamicCallbackTarget",None),
                ('ui:set("la"..index,"sensitive")',"dynamicCallbackTarget",None),
                (f'local function later() {call} end',"missingCallbackOperation",None),
                (f'-- {call}\nui:show("la2")',"missingCallbackOperation",None)):
            with self.subTest(body=body):
                alert,=inspect(body)
                self.assertEqual((alert["reason"],alert.get("actualControlId")),(reason,actual))
                self.assertEqual(alert["line"],1 if reason=="missingCallbackOperation" else 2)
                self.assertNotIn("sensitive",str(alert))
                self.assertNotIn("secret",str(alert))
        self.assertEqual(inspect(call),[])
        self.assertEqual(inspect(f'if enabled then {call} end {call}'),[])
        self.assertEqual(inspect(f'if enabled then {call} end',source='if enabled then ui:set("note",v) end'),[])
        self.assertEqual(inspect('ui:set("manual",v)',extra='')[0]["reason"],"differentCallbackTarget")
        with self.assertRaisesRegex(ValueError,"paired Lua"):
            inspect('ui:set(id,read())',extra='')

    def test_pipe_copy_requires_both_ends_and_rebinds_mutual_endpoints(self):
        from widget_round import edit_widgets
        page=io.read_json(self.ui)
        a,b=page["widgets"]
        a["widgetType"]=b["widgetType"]="pipe"
        a["props"]={"pipe.connections":{"end":dict(peer_id=b["widgetId"],peer_endpoint="start")}}
        b["props"]={"pipe.connections":{"start":dict(peer_id=a["widgetId"],peer_endpoint="end")}}
        save(self.ui,page)
        copy=dict(op="copyWidgets",sources=dict(title_label="first"),dx=0,dy=300)
        with self.assertRaisesRegex(ValueError,"complete pipe network"):
            edit_widgets(self.ui.read_bytes(),[copy],b"")
        copy["sources"]["description_label"]="second"
        new,report=edit_widgets(self.ui.read_bytes(),[copy],b"")
        a,b=io.strict_json(new)["widgets"][2:]
        self.assertEqual(a["props"]["pipe.connections"]["end"]["peer_id"],report["tempRefMap"]["second"])
        self.assertEqual(b["props"]["pipe.connections"]["start"]["peer_id"],report["tempRefMap"]["first"])

    def test_interrupted_script_change_preserved(self):
        def race(*args,**kw):
            self.lua.write_bytes(b"-- later edit")
            return hmi.check(*args,**kw)
        before=self.ui.read_bytes()
        with self.assertRaisesRegex(ValueError,"Paired source changed"):
            self.edit([add("button","ok")],validate=race)
        self.assertEqual(self.ui.read_bytes(),before)
        self.assertEqual(self.lua.read_bytes(),b"-- later edit")

    def test_reserved_ids_and_unknown_tempref_abort_before_saving(self):
        before=self.snapshot()
        button=add("button","ok")
        button["widget"]["id"]="TITLE_LABEL"
        self.assertFalse(self.edit([button])["success"])
        self.assertFalse(self.edit([add("label","ok"),add("button","ok")])["success"])
        self.assertFalse(self.edit([add("button","ok")],
            [dict(op="appendText",newText="function onClick{{cid:missing}}() end")])["success"])
        self.assertEqual(self.snapshot(),before)

    def test_every_designer_variant_resolves_to_a_registered_prefix(self):
        prefixes=io.read_json(io.SKILL/"catalogs/controls/widget-id-prefixes.json")["prefixes"]
        builder=page_builder.Builder()
        for name,entry in builder.entries.items():
            self.assertIn(entry["widgetType"],prefixes,name)
        self.assertEqual(allocate("bt",{"bt3","bt20other"},'ui:set("bt23",1) -- bt8x'),"bt24")
        self.assertEqual(prefixes[builder.entries["line-chart"]["widgetType"]],"ch")
        self.assertEqual(prefixes[builder.entries["lcd"]["widgetType"]],"lc")
        result=self.edit([add("line-chart","curve"),add("lcd","meter",410)])
        self.assertEqual(result["files"][0]["tempRefMap"],dict(curve="ch1",meter="lc1"))


if __name__=="__main__":
    unittest.main(verbosity=2)
