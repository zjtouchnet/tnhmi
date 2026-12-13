"""Exercise intent matching against synthetic engineering entities only."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_intent import analyze


def entity(kind, identifier, name, path=None, **fields):
    return dict(kind=kind, id=identifier, name=name, path=path or kind + ".json",
                pathComponents=[kind, identifier], **fields)


class ProjectIntentTests(unittest.TestCase):
    def setUp(self):
        self.nodes = [
            entity("page", "overview", "联动总览", "pages/overview.tui"),
            entity("page", "maintenance", "日常维保", "pages/maintenance.tui"),
            entity("widget", "prod_reset", "复位按钮", pageId="overview", widgetType="Button"),
            entity("widget", "maint_reset", "复位按钮", pageId="maintenance", widgetType="Button"),
            entity("widget", "discharge_gauge", "排料称重仪表", pageId="maintenance", widgetType="LCD"),
            entity("device", "sinter_a", "一线烧结机", "device/a.json"),
            entity("device", "sinter_b", "二线烧结机", "device/b.json"),
            entity("point", "draft_a", "风箱负压", deviceId="sinter_a", segment="D", address="D120"),
            entity("point", "draft_b", "风箱负压", deviceId="sinter_b", segment="D", address="D120"),
            entity("point", "draft_aux", "备用风箱负压", deviceId="sinter_b", segment="D", address="D121"),
            entity("point", "tail_gas", "尾气换热温度", deviceId="sinter_a", segment="D", address="D123"),
            entity("alarm", "alarm_draft", "风箱负压", "alarm.json"),
            entity("history", "history_emission", "排放统计", "history.json"),
            entity("recipe", "mix_a", "坯料配方", "recipes.json"),
            entity("pid", "loop_ir", "红外干燥", "pid.json"),
            entity("template", "furnace", "辊道窑模板", "templates.json"),
        ]

    def check(self, text, intent, status, ids, **options):
        result = analyze(text, self.nodes, **options)
        self.assertEqual((result["intent"], result["status"]), (intent, status), text)
        self.assertEqual([node["id"] for node in result["matches"]], ids, text)
        for node in result["matches"]:
            self.assertTrue(any(node is original for original in self.nodes))
        self.assertEqual(bool(result["questions"]), status != "matched")
        self.assertTrue(result["steps"])
        return result

    def test_all_entity_kinds(self):
        for text, identifier in (
            ("查看联动总览页面", "overview"),
            ("定位 pages/maintenance.tui", "maintenance"),
            ("定位排料称重仪表", "discharge_gauge"),
            ("查找一线烧结机设备", "sinter_a"),
            ("查看告警 风箱负压", "alarm_draft"),
            ("查排放统计历史组", "history_emission"),
            ("找出坯料配方", "mix_a"),
            ("定位红外干燥回路", "loop_ir"),
            ("查找辊道窑模板", "furnace"),
        ):
            with self.subTest(text=text):
                self.check(text, "query", "matched", [identifier])

    def test_scoped_widgets_and_points(self):
        self.check("修改日常维保页面的复位按钮", "modify", "matched", ["maint_reset"])
        self.check("在联动总览上查看复位按钮", "query", "matched", ["prod_reset"])
        self.check("查二线烧结机的风箱负压点位", "query", "matched", ["draft_b"])
        self.check("查看一线烧结机的尾气换热", "query", "matched", ["tail_gas"])
        self.check("查看一线烧结机 尾气换热", "query", "matched", ["tail_gas"])
        self.check("查看二线烧结机的尾气换热", "query", "unresolved", [])
        self.check("查看联动总览页面的排料称重仪表", "query", "unresolved", [])

    def test_exact_name_over_shorter_match(self):
        self.check("查看备用风箱负压", "query", "matched", ["draft_aux"])
        self.check("查看复位按钮", "query", "ambiguous", ["prod_reset", "maint_reset"])
        self.check("查看风箱负压点位", "query", "ambiguous", ["draft_a", "draft_b"])
        self.check("查看风箱负压", "query", "ambiguous", ["draft_a", "draft_b", "alarm_draft"])
        self.check("查看一线烧结机的风箱负压报警", "query", "matched", ["alarm_draft"])

    def test_address_as_candidate_only(self):
        self.check("查二线烧结机 D120", "query", "matched", ["draft_b"])
        self.check("查 D120", "query", "ambiguous", ["draft_a", "draft_b"])
        result = self.check("将点位 D121 切换到 D123", "point_switch", "unresolved", [])
        self.assertNotIn("suggestedMapping", result)

    def test_exact_stable_ids_and_english(self):
        self.check("Edit widget MAINT_RESET.", "modify", "matched", ["maint_reset"])
        self.check("Find tail_gas_backup", "query", "unresolved", [])
        self.check("Show draft_aux and history_emission", "query", "matched", ["draft_aux", "history_emission"])
        self.nodes.extend([
            entity("page", "sort_hall", "Sorting Hall"),
            entity("widget", "sort_wt", "Belt Weight", pageId="sort_hall"),
            entity("widget", "prod_wt", "Belt Weight", pageId="overview"),
        ])
        self.check("Show Belt Weight widget in Sorting Hall", "query", "matched", ["sort_wt"])
        self.nodes.append(entity("history", "update_rate", "Update Rate"))
        self.check("Show Update Rate history", "query", "matched", ["update_rate"])

    def test_clear_point_switch_both_directions(self):
        for phrase in (
            "把点位 draft_a 切换到 draft_b。",
            "将一线烧结机的风箱负压改绑到二线烧结机的风箱负压",
            "将复位按钮绑定从 draft_a 切换到 draft_b",
            "把点位 draft_a 换成 draft_b",
            "点位重绑由 draft_a 改为 draft_b",
            "用 draft_b 替换 draft_a",
            "rebind the control from point draft_a to point draft_b",
            "replace draft_a with draft_b",
            "draft_a -> draft_b",
        ):
            with self.subTest(phrase=phrase):
                result = self.check(phrase, "point_switch", "matched", ["draft_a", "draft_b"])
                self.assertEqual(result["suggestedMapping"], {"draft_a": "draft_b"})

    def test_no_mapping_when_direction_or_identity_is_unclear(self):
        cases = (
            ("把点位风箱负压切换到备用风箱负压", "ambiguous", ["draft_a", "draft_b", "draft_aux"]),
            ("把绑定改到 draft_b", "unresolved", ["draft_b"]),
            ("将点位draft_a切换到不存在的点位", "unresolved", ["draft_a"]),
            ("将点位draft_a切换到draft_b或者其它点", "unresolved", ["draft_a"]),
            ("点位切换", "unresolved", []),
            ("从点位draft_a切换到draft_a", "unresolved", ["draft_a"]),
            ("不要从 draft_a 切换到 draft_b", "unresolved", ["draft_a", "draft_b"]),
        )
        for text, status, ids in cases:
            with self.subTest(text=text):
                self.assertNotIn("suggestedMapping", self.check(text, "point_switch", status, ids))

    def test_duplicate_point_ids_do_not_form_global_mapping(self):
        self.nodes.append(entity("point", "draft_a", "空仓探头", deviceId="sinter_b"))
        result = self.check("从一线烧结机的风箱负压切换到点位 draft_b", "point_switch", "unresolved", ["draft_a", "draft_b"])
        self.assertNotIn("suggestedMapping", result)

    def test_direction_inside_names_and_numeric_point_ids(self):
        self.nodes.extend([
            entity("point", "1001", "夹具到位信号", deviceId="sinter_a"),
            entity("point", "1002", "气缸到位信号", deviceId="sinter_a"),
        ])
        result = self.check("从夹具到位信号切换到气缸到位信号", "point_switch", "matched", ["1001", "1002"])
        self.assertEqual(result["suggestedMapping"], {"1001": "1002"})
        self.check("查询 1001", "query", "matched", ["1001"])
        self.check("把联动总览的延迟修改为1001", "modify", "unresolved", [])

    def test_limit_does_not_hide_ambiguity_and_input_is_not_echoed(self):
        before = deepcopy(self.nodes)
        self.check("查看复位按钮", "query", "ambiguous", ["prod_reset"], limit=1)
        self.check("查看复位按钮", "query", "ambiguous", [], limit=0)
        self.check("", "query", "unresolved", [])
        raw_script = "local CANARY_REQUEST = 'unknown'"
        self.assertNotIn("CANARY_REQUEST", json.dumps(analyze(raw_script, self.nodes)))
        self.assertEqual(self.nodes, before)

    def test_additional_entity_kinds_and_optional_alias(self):
        self.nodes.extend([
            entity("project", "ceramics", "陶瓷线", alias="Ceramics Line"),
            entity("simulation", "heat_profile", "升温曲线", alias="Heat Simulation"),
            entity("curve", "exhaust_chart", "炉尾曲线"),
            entity("point", "suction", "进料负压", deviceId="sinter_a", alias="Hopper Suction"),
        ])
        self.check("Show Ceramics Line project", "query", "matched", ["ceramics"])
        self.check("查看升温曲线仿真", "query", "matched", ["heat_profile"])
        self.check("查看炉尾曲线", "query", "matched", ["exhaust_chart"])
        self.check("Show point Hopper Suction", "query", "matched", ["suction"])

    def test_id_label_resolves_a_collision_between_name_and_id(self):
        self.nodes.append(entity("widget", "backup_reset", "maint_reset", pageId="maintenance"))
        self.check("Show maint_reset", "query", "ambiguous", ["maint_reset", "backup_reset"])
        self.check("Show widget ID: maint_reset", "query", "matched", ["maint_reset"])

    def test_many_duplicate_names_remain_ambiguous_when_limited(self):
        self.nodes = [entity("widget", str(index), "复位按钮") for index in range(5000)]
        self.check("查看复位按钮", "query", "ambiguous", ["0", "1"], limit=2)
        self.check("查看" + "复位按钮 " * 1000, "query", "unresolved", [])
        self.check("查看" + "复位按钮 " * 40, "query", "unresolved", [])


if __name__ == "__main__":
    unittest.main()
