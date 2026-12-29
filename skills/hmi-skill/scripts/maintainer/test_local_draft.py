"""Exercise the model/authoring boundary with local fixtures only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_draft as draft


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.dest = self.root / "result"
        self.reply = self.root / "answer.jsonl"
        self.spec = dict(name="Demo", displayName="演示", size=[1280,800],
                         cycle=dict(localPoints=[["level","液位","INT16"]]),
                         pages=[dict(page=dict(ui_code="home",displayName="总览"),
                                     design=dict(metrics=[["reading","液位","level"]]))])
        self.lua = "function advance(s,dt) s.level=s.level+dt end"
        self.text = "```json\n" + json.dumps(self.spec) + "\n```\n\n```lua\n" + self.lua + "\n```"
        self.events = [
            dict(type="session",sessionId="session-1"),
            dict(type="status",phase="turn_start",turn=1),
            dict(type="status",phase="step_start",step=1,turn=1),
            dict(type="text",text=self.text[:7]), dict(type="text",text=self.text[7:]),
            dict(type="status",phase="step_end",step=1,turn=1),
            dict(type="status",phase="turn_end",turn=1,reason=dict(kind="completed")),
            dict(type="final",sessionId="session-1",reason=dict(kind="completed"),text=self.text)]
        self.save(self.events)

    def save(self, events):
        self.reply.write_bytes(b"\r\n".join(json.dumps(e).encode() for e in events))

    def invoke(self, *args, success=True):
        cmd = [sys.executable,"-B",Path(draft.__file__).with_name("project_builder.py"),
               self.dest,"--reply",self.reply,*args]
        result = subprocess.run(cmd,capture_output=True,timeout=60)
        self.assertEqual(result.returncode, 0 if success else 1, (result.stderr, result.stdout[:240]))
        if not success:
            self.assertEqual(list(self.root.iterdir()), [self.reply])
        return json.loads(result.stdout)

    def test_completed_answer_and_review_identity(self):
        spec, lua, digest = draft.read_reply(self.reply)
        self.assertEqual((spec,lua), (self.spec,self.lua))
        self.assertEqual(digest, hashlib.sha256(self.reply.read_bytes()).hexdigest())
        self.assertTrue(self.invoke("--reply-sha256",digest)["success"])
        self.assertIn(self.lua, (self.dest/"pages/home.lua").read_text("utf8"))

    def test_rejects_partial_mixed_and_tool_sessions(self):
        for events in (self.events[:-1], self.events[1:], self.events*2,
                       self.events[:2]+[dict(type="tool_call")]+self.events[2:]):
            self.save(events)
            with self.assertRaises(ValueError):
                draft.read_reply(self.reply)
        for i, delta in ((-1,dict(reason={"kind":"length"})),(-2,dict(reason={"kind":"cancelled"})),
                         (-1,dict(sessionId="other")),(-2,dict(turn=2)),(3,dict(text="changed"))):
            events = self.events.copy()
            events[i] = dict(events[i], **delta)
            self.save(events)
            with self.assertRaises(ValueError):
                draft.read_reply(self.reply)

    def test_plain_text_and_trailing_commands(self):
        path = self.root/"draft.md"
        path.write_bytes(self.text.replace("\n","\r\n").encode("utf-8-sig"))
        self.assertEqual(draft.read_reply(path)[:2],(self.spec,self.lua))
        for text in (self.text[:-1], self.text*2, "unexpected\n"+self.text, self.text+"\nrun",
                     self.text.replace("\n\n","\nrun\n"), self.text.replace(self.lua,""),
                     self.text.replace(self.lua,"\0"), self.text.replace('{"name"', '{"name":"x","name"'),
                     self.text.replace('{"name"', '{"sharedLua":"x","name"'),
                     self.text.replace('1280', '1e1000'),self.text.replace('1280', 'NaN')):
            path.write_bytes(text.encode())
            with self.assertRaises(ValueError):
                draft.read_reply(path)
        path.write_bytes(b" "*(draft.LIMIT+1))
        with self.assertRaises(ValueError):
            draft.read_reply(path)

    def test_no_write_on_review_mismatch_or_mixed_sources(self):
        digest = draft.read_reply(self.reply)[2]
        self.reply.write_bytes(self.reply.read_bytes()+b"\n")
        self.assertIn("changed",self.invoke("--reply-sha256",digest,success=False)["error"])
        self.invoke("--shared-lua",self.root/"other.lua",success=False)
        self.invoke("--require-stop","off=run",success=False)

    def test_process_guide_excludes_unsafe_and_unrelated_gallery_hits(self):
        from unittest.mock import patch
        item = dict(complete=True, sourceLibrary="system", reviewRequired=False,
                    presetReadRequired=False, isMultiState=False, fileCount=1,
                    recommendedWidgetType="picture", shortFileName="drive.svg", title="Drive")
        rows = [dict(query="Drive", id="0", items=[item, dict(item, reviewRequired=True,
                                                            shortFileName="unverified.svg")])]
        with patch("picture_lookup.Lookup._canonical_native", return_value=rows):
            guide = draft.file_guide(False, ["Drive"], process=True)
            self.assertIn("drive.svg", guide)
            self.assertNotIn("unverified.svg", guide)
            self.assertIn("stageSignals", guide)
            prompt = draft.prompt("Local task", process_subjects=["Drive"])
            self.assertIn("drive.svg", prompt)
            self.assertTrue(prompt.endswith("Local task"))
            self.assertNotIn("project_builder.py", prompt)
            with self.assertRaisesRegex(ValueError, "separately"):
                draft.prompt("Local task", interlock=True, process_subjects=["Drive"])
            rows[0]["query"] = "Other"
            with self.assertRaisesRegex(ValueError, "does not match"):
                draft.file_guide(False, ["Drive"], process=True)

    def test_file_guide_rejects_non_names(self):
        for names in ([], ["pump"] * 13, ["a" * 101], ["a;b"], ["pump\npress"], ["-x"]):
            with self.assertRaises(ValueError):
                draft.file_guide(True, names)

    def test_local_check_cannot_be_skipped(self):
        self.reply = self.reply.rename(self.root/"draft.md")
        self.reply.write_bytes(self.text.replace("s.level","s.wrong").encode())
        self.assertIn("Undeclared",self.invoke(success=False)["error"])

    def test_repair_requires_rejection_for_the_exact_reply(self):
        failure = self.root/"failure.json"
        result = self.invoke("--require-stop","off=run",success=False)
        failure.write_bytes(json.dumps(result).encode())
        prompt = draft.repair_prompt("keep this",self.reply,failure)
        self.assertIn("keep this",prompt)
        error = prompt.split("输入与诊断\n")[-1].splitlines()[0]
        self.assertEqual(result["error"], json.loads(error)["error"])
        spec, lua, _ = draft.read_reply(self.reply)
        self.assertEqual(spec, json.loads(prompt.split("```json\n")[-1].split("\n```")[0]))
        self.assertTrue(prompt.endswith("```lua\n" + lua.rstrip() + "\n```"))
        self.assertNotIn(str(self.root),prompt)
        for changes in (dict(success=True),dict(replySha256="bad"),dict(error="")):
            failure.write_bytes(json.dumps(dict(result,**changes)).encode())
            with self.assertRaises(ValueError):
                draft.repair_prompt("keep this",self.reply,failure)

    def test_measured_feedback_needs_successful_build_and_matching_request(self):
        built, feedback = self.root/"built.json", self.root/"feedback.json"
        result = self.invoke()
        built.write_bytes(json.dumps(result).encode())
        data = dict(success=False, replySha256=result["replySha256"], level="lua-test",
                    requestSha256=hashlib.sha256(b"task").hexdigest(),
                    steps="click", expected="1", actual="0")
        feedback.write_bytes(json.dumps(data).encode())
        prompt = draft.repair_prompt("task", self.reply, feedback, built)
        self.assertIn('"actual":"0"', prompt)
        data["preserve"] = "Do not reset when still blocked"
        feedback.write_bytes(json.dumps(data).encode())
        prompt = draft.repair_prompt("task", self.reply, feedback, built)
        self.assertIn(data["preserve"], prompt)
        self.assertIn("首行必须是 ```json", prompt)
        for changes in (dict(actual="1"),dict(level="build"),dict(steps=" "),dict(preserve=" "),
                        dict(replySha256="stale"),dict(requestSha256="bad")):
            feedback.write_bytes(json.dumps(dict(data,**changes)).encode())
            with self.assertRaises(ValueError):
                draft.repair_prompt("task", self.reply, feedback, built)
        feedback.write_bytes(json.dumps(data).encode())
        built.write_bytes(json.dumps(dict(result, success=False)).encode())
        with self.assertRaises(ValueError):
            draft.repair_prompt("task", self.reply, feedback, built)

    def test_logic_revision_pins_spec(self):
        new = self.root/"new.md"
        for original, replacement, accepted in (("+dt","+2*dt",True),("1280","1281",False)):
            new.write_bytes(self.text.replace(original,replacement).encode())
            p = subprocess.run([sys.executable,"-B",draft.__file__,"inspect",new,
                                "--same-spec-as",self.reply], capture_output=True)
            self.assertEqual(p.returncode == 0, accepted, p.stderr)

    def test_checklist_uses_only_actual_ids(self):
        pair = ["p", "running", ["start", "On"], ["stop", "Off"], "bad", "running"]
        spec = {"cycle": {"localPoints": [["running","state","BOOL"],["qty","units","UINT32"]]},
                "pages": [{"design": {"pairs": [pair], "actions": [["clear","Reset"]]}}, None]}
        before = json.dumps(spec)
        self.assertEqual(list(draft.checklist(spec).values()),
                         [["clear"], ["cmd_start"], ["cmd_stop"], ["bad", "running"], {"qty":"units"}])
        self.assertEqual(json.dumps(spec), before)
        spec["cycle"]["actions"] = dict(clear={"running": False})
        self.assertIn(["cmd_clear"], draft.checklist(spec).values())
        spec["cycle"].update(resetOnly={"running":"clear"}, actions={"clear":"guarded"})
        self.assertIn(["running"], draft.checklist(spec).values())
        self.assertEqual(draft.checklist(spec)["resetOnly 的值仅选实际复位按钮 ID"], ["clear"])
        del spec["cycle"]["resetOnly"]
        del spec["cycle"]["actions"]
        spec["pages"] = [None, {}, {"design": {"pairs": [[], {}, ["x"]]}}]
        self.assertEqual(list(draft.checklist(spec).values()), [[], [], []])

    def test_interlock_repair_excludes_auto_commands(self):
        data = {"cycle":{"interlock":"exclusive","localPoints":[]},
                "pages":[{"design":{"actions":[["fill","Add"],["confirm","Confirm"],["reset","Reset"]],
                                    "pairs":[["A","run",["go","Start"],["stop","Stop"]]]}}]}
        hints = draft.checklist(data)
        self.assertEqual(hints["cycle.actions 全部键（仅这些）"], ["fill"])
        self.assertEqual(hints["Lua 禁写的自动命令"], ["cmd_go","cmd_confirm","cmd_reset"])
        self.assertIn("alarmActive",hints["Lua 必写函数"])
        data["cycle"]["periodic"] = {}
        periodic = draft.checklist(data)
        self.assertNotIn("advance", periodic["Lua 必写函数"])
        self.assertIn("advance", periodic["Lua 禁写的自动命令"])
        guide=draft.prompt("paired",interlock=True)
        self.assertIn("resetAllowed",guide)
        self.assertNotIn("resetOnly 作为",guide)
        self.assertTrue(guide.endswith("paired"))

    def test_interlock_shortcuts_are_owned(self):
        self.spec["cycle"]["interlock"] = "exclusive"
        self.spec["pages"][0]["design"].update(eventPanel=True, groupStop=["halt","Stop"])
        hints = draft.checklist(self.spec, ["halt"])
        self.assertEqual(hints["cycle.actions 全部键（仅这些）"], [])
        self.assertFalse(any("需补" in key or "漏掉" in key for key in hints))
        self.spec["pages"][0]["design"]["eventPanel"] = "withRuns"
        self.assertEqual(draft.checklist(self.spec, ["halt"]), hints)

    def test_repair_collects_missing_buttons_and_unresolved_pair_subjects(self):
        from unittest.mock import patch
        spec = {"cycle":{"interlock":"parallel","localPoints":[]},
                "pages":[{"design":{"eventPanel":"withRuns", "pairPictures":{
                    "a":{"subject":"Drive"}, "b":{"subject":"Drive"}, "c":"x.png"}}}]}
        reply = self.root/"control.md"
        reply.write_text("```json\n"+json.dumps(spec)+"\n```\n```lua\n-- test\n```", encoding="utf8")
        receipt = self.root/"check.json"
        failure = dict(success=False, error="Missing page for required display @confirm",
                       replySha256=draft.read_reply(reply)[2])
        receipt.write_text(json.dumps(failure), encoding="utf8")
        with patch("picture_lookup.resolve_subjects", side_effect=ValueError(
                "No verified static image. Drive → Belt drive")) as lookup:
            draft.repair_prompt("task", reply, receipt)
            lookup.assert_not_called()
            text = draft.repair_prompt("task", reply, receipt, require_pair_pictures=True)
            self.assertEqual(lookup.call_args.args[1], ["Drive"])
            self.assertIn("Belt drive", text)
            self.assertIn('["confirm","reset"]', text)
            failure["error"] = "No verified static image. Drive"
            receipt.write_text(json.dumps(failure), encoding="utf8")
            draft.repair_prompt("task", reply, receipt, require_pair_pictures=True)
            lookup.assert_called_once()

    def test_prompt_lists_ambiguous_subjects_without_assigning_images(self):
        import sqlite3
        from unittest.mock import patch
        path = self.root / "vocabulary.db"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE bs_file(ai_subject TEXT)")
        db.executemany("INSERT INTO bs_file VALUES (?)", [(n,) for n in
                       ("卧式压滤机 / Horizontal Filter Press", "立式压滤机 / Vertical Filter Press",
                        "不合规:压滤机", "卧式压滤机", "其他控制器")])
        db.commit()
        with patch("picture_db.database_path", return_value=path) as source:
            draft.prompt("压滤机")
            source.assert_not_called()
            self.assertNotIn("卧式压滤机", draft.prompt("压滤机", require_pair_pictures=True))
            db.execute("CREATE INDEX idx_bs_file_ai_subject_color ON bs_file(ai_subject)")
            db.close()
            text = draft.prompt("压滤机", require_pair_pictures=True)
            self.assertIn('["卧式压滤机", "立式压滤机"]', text)
            self.assertNotIn("不合规", text)
            self.assertNotIn("立式压滤机", draft.prompt("卧式压滤机", require_pair_pictures=True))
            self.assertIn("Vertical Filter Press", draft.prompt("filter press", require_pair_pictures=True))
            for interlock in (True, False):
                guide = draft.file_guide(interlock, ["压滤机", "其他控制器"])
                self.assertIn('["卧式压滤机", "立式压滤机"]', guide)
                self.assertTrue(guide.endswith(draft._guide(interlock)))
                self.assertIn("--spec spec.json", guide)
                self.assertNotIn("不合规", guide)
            self.assertNotIn("立式压滤机", draft.file_guide(True, ["卧式压滤机"]))
        self.spec["cycle"]["interlock"] = "parallel"
        self.spec["pages"][0]["design"]["eventPanel"] = "withControls"
        hints = draft.checklist(self.spec, ["confirm", "reset"])
        self.assertFalse(any("必须显式" in k or "漏掉" in k for k in hints))
        self.assertEqual(hints["cycle.actions 全部键（仅这些）"], [])

    def test_required_equipment_uses_only_the_request_until_build(self):
        from unittest.mock import patch
        with patch("picture_lookup.resolve_subjects", return_value={"Drive":"motor.svg"}) as lookup:
            for interlock in (True, False):
                text = draft.prompt("request", interlock=interlock, require_pair_pictures=True)
                self.assertIn("pairPictures", text)
                self.assertIn('"subject"', text)
                self.assertTrue(text.endswith("request"))
            lookup.assert_not_called()
            text = draft.prompt("request", require_pair_pictures=True, pair_subjects=["Drive"])
            self.assertIn("motor.svg", text)
            self.assertNotIn("省略该项", text)
            lookup.assert_called_once()

    def test_equipment_prompt_is_opt_in(self):
        from unittest.mock import patch
        with patch("picture_lookup.resolve_subjects",return_value={"Drive":"motor.svg"}) as lookup:
            plain = draft.prompt("base",interlock=True)
            self.assertNotIn("pairPictures", plain)
            lookup.assert_not_called()
            visual = draft.prompt("base",interlock=True,pair_subjects=["Drive"])
            self.assertTrue(visual.endswith("base"))
            self.assertIn("motor.svg",visual)
            lookup.assert_called_once()
            for invalid in ([""], ["x"]*13, ["x"*101]):
                with self.assertRaises(ValueError):
                    draft.prompt("base",pair_subjects=invalid)
            lookup.assert_called_once()

    def test_missing_controls_survive_early_rejection(self):
        self.spec["cycle"]["interlock"] = "parallel"
        self.spec["pages"][0]["design"].update(
            pairs=[["A","run",["go","Start"],["halt","Stop"]]],
            metrics=[["l","Lock","locked"],["a","Ack","ack"]],
            actions=[["add","Refill"],["confirm","Confirm"]])
        reply = self.root/"bad.md"
        reply.write_text("```json\n"+json.dumps(self.spec)+"\n```\n```lua\n"+self.lua+"\n```","utf8")
        failure = self.root/"rejected.json"
        args = [sys.executable,"-B",Path(draft.__file__).with_name("project_builder.py"),
                self.dest,"--reply",reply,"--require-action","stopLine","--require-action","go"]
        run = subprocess.run(args,capture_output=True,timeout=30)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(self.dest.exists())
        failure.write_bytes(run.stdout)
        self.assertEqual(json.loads(run.stdout)["requiredActions"], ["stopLine","go"])
        prompt = draft.repair_prompt("stop both",reply,failure)
        self.assertIn('["add","stopLine"]',prompt)
        self.assertIn('["active"]',prompt)
        self.assertNotIn('["add","stopLine","go"]',prompt)

    def test_draft_patch_leaves_permission_settings_alone(self):
        patch = draft.dsh_patch()
        for plugin in ("tool-fs", "tool-fs-search", "tool-pwsh", "tool-bash", "tool-web", "tool-working-directory"):
            self.assertIn("- id: "+plugin+"\n  disabled: true", patch)
        for field in ("permission", "sandbox", "apiKey", "!!js"):
            self.assertNotIn(field, patch)

    def test_prompt_stops_before_host_commands(self):
        self.assertRaises(ValueError,draft.prompt,"   ")
        result = draft.prompt("双机培训")
        self.assertIn("cycle.localPoints",result)
        self.assertTrue(result.endswith("双机培训"))
        self.assertNotIn("project_builder.py",result)


if __name__ == "__main__":
    unittest.main()
