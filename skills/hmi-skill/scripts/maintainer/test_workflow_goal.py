"""Workflow goal splitting and automatic fragments against native project files."""
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build, put
from file_round import _json_patch
from project_changes import Snapshot
import workflow_checks
from workflow_goal import auto_task, expand


TITLE = "将页面 home 的控件 title_label 的文本改为“生产总览”"
DESCRIPTION = '将页面 home 的控件 description_label 的文本改为"状态（正常；待检查）"'


class ExpansionTests(unittest.TestCase):
    def test_explicit_list_entries_are_independent(self):
        for expression in (
            f"{TITLE}；{DESCRIPTION}",
            f"{TITLE}; {DESCRIPTION}",
            f"{TITLE}\n{DESCRIPTION}",
            f"1. {TITLE}\r\n2、{DESCRIPTION}",
            f"（1）{TITLE}\n（2）{DESCRIPTION}",
            f"- {TITLE}\n- {DESCRIPTION}",
        ):
            with self.subTest(expression=expression):
                self.assertEqual(expand(expression), [
                    dict(id="task1", request=TITLE, dependsOn=[]),
                    dict(id="task2", request=DESCRIPTION, dependsOn=[]),
                ])

    def test_explicit_sequence_retains_dependencies(self):
        start = '将页面 home 的控件 title_label 的文本改为“先复位，再检查；否则停机”'
        verify = "检查页面 home（状态；告警\n记录）"
        intent = expand(f"先{start}，再{DESCRIPTION}；然后{verify}")
        self.assertEqual(intent, [
            dict(id="task1", request=start, dependsOn=[]),
            dict(id="task2", request=DESCRIPTION, dependsOn=["task1"]),
            dict(id="task3", request=verify, dependsOn=["task2"]),
        ])

    def test_ambiguous_goal_stays_together(self):
        for goal in (
            f"{TITLE}；不要修改脚本",
            f"1. {TITLE}\n2. 其余控件保持原样",
            f"先{TITLE}，再调整它的字体",
            f"先{TITLE}，再将颜色改为红色",
            f"先{TITLE}，再检查上一项的效果",
            f"{TITLE}；如果状态正常，{DESCRIPTION}",
            f"{TITLE}；检查页面 home（状态；告警",
            f"{TITLE}；更新文本\n生产；状态",
            "将页面 home 的控件 title_label 的文本改为设备故障；检查备用电源",
            "修改页面 Lua\nlocal a = f(1); a = g(2)\n检查页面 home",
            "修改设备（要求 A；要求 B）",
            "将提示改为‘开始\n检查设备’",
            "说明\n```lua\nlocal a = 1; return a\n```\n检查页面 home",
        ):
            with self.subTest(goal=goal):
                self.assertEqual(expand(goal), [dict(id="task1", request=goal, dependsOn=[])])

    def test_oversized_input_is_rejected_without_truncation(self):
        for goal in ("", "x" * 2049, ";".join([TITLE] * 65), TITLE + "\0",
                     "先检查页面 home" + "\n" * 100_000 + "随后检查控件"):
            with self.subTest(length=len(goal)), self.assertRaises(ValueError):
                expand(goal)
        self.assertEqual(len(expand(";".join([TITLE] * 64))), 64)


class AutomaticFragmentTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Path(scratch.name).resolve() / "site"
        self.entry = build(self.site, pages=2)
        self.ui = self.site / "pages/home.tui"

    def proposal(self, request):
        return auto_task(Snapshot(self.entry), expand(request)[0])

    def test_native_patch_and_widget_acceptance_share_exact_target(self):
        request = TITLE.replace("生产总览", "  开机；步骤（1）  ")
        snapshot = Snapshot(self.entry)
        task = expand(request)[0]
        proposal = auto_task(snapshot, task)
        check = dict(kind="widget", pageId="home", widgetId="title_label",
                     pathComponents=["props", "text"], equals="  开机；步骤（1）  ")
        self.assertEqual(proposal["checks"], [check])
        self.assertEqual(proposal["acceptance"], [check])
        self.assertIs(proposal["resolved"], True)
        self.assertEqual(len(proposal["files"]), 1)
        file = proposal["files"][0]
        self.assertEqual(file["path"], "pages/home.tui")
        self.assertEqual(file["expectedSha256"], snapshot.hashes[self.ui])
        self.assertEqual(file["changes"], [
            dict(op="replace", pathComponents=["widgets", 0, "props", "text"],
                 oldValue=snapshot.documents[self.ui]["widgets"][0]["props"]["text"], newValue=check["equals"]),
        ])
        raw = self.ui.read_bytes()
        staged, _ = _json_patch(raw, file["changes"], False, None)
        checks = [dict(id=task["id"], checks=proposal["checks"])]
        self.assertFalse(workflow_checks.evaluate(snapshot, checks)[0]["passed"])
        self.assertTrue(workflow_checks.evaluate(snapshot, checks, {self.ui: staged})[0]["passed"])
        self.assertEqual(self.ui.read_bytes(), raw)
        snapshot.verify(snapshot.hashes)

        alternate = self.proposal(DESCRIPTION.replace("home", "unit_1"))
        self.assertEqual(alternate["files"][0]["path"], "pages/area/unit_1.tui")
        self.assertEqual(alternate["checks"][0]["equals"], "状态（正常；待检查）")

    def test_exact_ids_complete_command_and_string_value_required(self):
        for intent in (
            TITLE.replace("home", "HOME"),
            TITLE.replace("home", "missing"),
            TITLE.replace("title_label", "Title_Label"),
            TITLE.replace("title_label", "unknown"),
            TITLE + "，不要修改绑定",
            TITLE + "或同义内容",
            "把主页标题设置为生产总览",
            TITLE.replace("“生产总览”", "生产总览"),
            TITLE.replace("“生产总览”", r'"设备\"备用\""'),
        ):
            with self.subTest(intent=intent):
                self.assertIsNone(self.proposal(intent))

        snapshot = Snapshot(self.entry)
        page = snapshot.documents[self.ui]
        original = page["widgets"][0]["props"]["text"]
        self.assertIsNone(self.proposal(TITLE.replace("生产总览", original)))
        page["widgets"][0]["props"]["text"] = 12
        put(self.ui, page)
        self.assertIsNone(self.proposal(TITLE))

    def test_aliases_make_targets_ambiguous(self):
        snapshot = Snapshot(self.entry)
        page = snapshot.documents[self.ui]
        second = self.site / "pages/area/unit_1.tui"
        put(second, dict(snapshot.documents[second], ui_code="HOME"))
        self.assertIsNone(self.proposal(TITLE))

        put(second, snapshot.documents[second])
        page["widgets"].append(dict(page["widgets"][0], widgetId="TITLE_LABEL"))
        put(self.ui, page)
        self.assertIsNone(self.proposal(TITLE))


if __name__ == "__main__":
    unittest.main()
