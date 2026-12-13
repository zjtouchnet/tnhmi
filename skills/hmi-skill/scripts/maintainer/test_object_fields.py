"""Verify semantic field paths and constraints against saved HMI examples."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import hmi_tasks as io
from object_fields import describe, validate


ASSETS = SCRIPTS.parent / "assets"


def read_native(path):
    return io.strict_json((ASSETS / path).read_bytes())


class ObjectFieldTests(unittest.TestCase):
    def assert_error(self, code, kind, obj, field, value):
        with self.assertRaises(io.TaskError) as ctx:
            validate(kind, obj, field, value)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(ctx.exception.details, {})
        return str(ctx.exception)

    def test_saved_sample_paths_and_value_types(self):
        base = "examples/pump-station-business/"
        project = read_native(base + "project.tnp")
        device = read_native(base + "device/1001.json")
        page = read_native("starter/pages/home.tui")
        widget = page["widgets"][0]
        cases = [
            ("project", project, "displayName", ["displayName"], "string", "泵站验证"),
            ("page", page, "width", ["pageWidth"], "number", 1420.5),
            ("page", page, "height", ["pageHeight"], "number", 820),
            ("page", page, "backgroundColor", ["backgroundColor"], "string", "#80ABCDEF"),
            ("widget", widget, "text", ["props", "text"], "string", "运行总览\n水泵"),
            ("widget", widget, "x", ["x"], "number", -1.25),
            ("device", device, "displayName", ["displayName"], "string", "备用 PLC"),
            ("point", device["points"][0], "displayName", ["displayName"], "string", "出口压力"),
            ("point", device["points"][0], "description", ["description"], "string", "压力读数"),
            ("history", project["history"]["groups"][0], "name", ["name"], "string", "水位记录"),
            ("alarm", project["events"]["events"][0], "name", ["name"], "string", "泵站报警"),
            ("alarm", project["events"]["events"][0], "message", ["message"], "string", "检查泵站状态"),
            ("pid", project["pidLoops"][0], "description", ["description"], "string", "压力回路"),
            ("recipe", project["recipes"][0], "description", ["description"], "string", "进水配方"),
        ]
        for kind, obj, field, path, value_type, replacement in cases:
            with self.subTest(kind=kind, field=field):
                before = deepcopy(obj)
                current = obj
                for part in path:
                    current = current[part]
                self.assertEqual(describe(kind, obj)[field], dict(
                    pathComponents=path, type=value_type, writable=True, value=current))
                self.assertEqual(validate(kind, obj, field, replacement), path)
                self.assertEqual(before, obj)

    def test_native_read_only_fields_and_missing_paths(self):
        local = read_native("starter/device/local_hmi.json")
        page = read_native("starter/pages/home.tui")
        widget = page["widgets"][0]
        project = read_native("examples/pump-station-business/project.tnp")
        for kind, obj, field, replacement in [
            ("device", local, "displayName", "本地设备新名称"),
            ("device", dict(local, deviceId="local_hmi"), "displayName", "本地设备新名称"),
            ("point", local["points"][0], "name", "new_point"),
            ("widget", widget, "id", "new_widget"),
            ("widget", widget, "readOnly", True),
            ("pid", project["pidLoops"][0], "name", "新回路名称"),
            ("recipe", project["recipes"][0], "id", "new_recipe"),
        ]:
            with self.subTest(kind=kind, field=field):
                self.assertFalse(describe(kind, obj)[field]["writable"])
                self.assert_error("read_only_field", kind, obj, field, replacement)
        for kind, obj, field in [("page", page, "windowTitleText"), ("page", page, "pageWidth"),
                                 ("widget", widget, "props.text"), ("point", local["points"][0], "address")]:
            with self.subTest(kind=kind, field=field):
                self.assertNotIn(field, describe(kind, obj))
                self.assert_error("unknown_field", kind, obj, field, "replacement")

    def test_secrets_scripts_and_runtime_configuration_are_unavailable(self):
        sensitive = "test_value_do_not_expose"
        page = dict(displayName="页面", lifecycle={"initScriptBase64": sensitive}, rightLevel=3)
        device = dict(deviceId="1001", displayName="设备", connection=dict(password=sensitive))
        point = dict(pointId="1001", name="point", address="0", sampling=dict(enabled=True),
                     fields=dict(script=sensitive, accountToken=sensitive))
        widget = dict(widgetId="caption", widgetType="label", props=dict(
            text="静态文字", script=sensitive, writeDevice=dict(address=sensitive)))
        for kind, obj, hidden in [("page", page, "rightLevel"), ("device", device, "connection"),
                                  ("point", point, "fields"), ("widget", widget, "props")]:
            with self.subTest(kind=kind, field=hidden):
                self.assertNotIn(sensitive, json.dumps(describe(kind, obj)))
                self.assertNotIn(sensitive, self.assert_error("unknown_field", kind, obj, hidden, sensitive))
        for kind in ("user", "role", "permission", "script", "template", "simulation", "other"):
            self.assertEqual(describe(kind, dict(name=sensitive, description=sensitive)), {})
        for widget_type in ("edit", "mult_edit", "sci_edit", "unknown_control", "label", []):
            edit = dict(widget, widgetType=widget_type, props=dict(text=sensitive, inputMode="password"))
            self.assertNotIn("text", describe("widget", edit))
            self.assertNotIn(sensitive, json.dumps(describe("widget", edit)))
            self.assert_error("unknown_field", "widget", edit, "text", sensitive)

    def test_type_and_range_validation(self):
        page = dict(displayName="原名", pageWidth=1280, pageHeight=720, backgroundColor="#FFFFFF",
                    backgroundOpacity=1, windowTitleText="旧名称")
        widget = dict(widgetType="label", x=1, y=1, z=1, width=120, props=dict(text="旧内容"))
        invalid = [("page", page, "width", value) for value in (True, 19, 20001, "1280", float("nan"), None)]
        invalid += [("page", page, "displayName", value) for value in ("", " untrimmed ", "换\n行", "A" * 257)]
        invalid += [("page", page, "backgroundColor", value) for value in ("#12345", "url(example)", {})]
        invalid += [("page", page, "backgroundOpacity", value) for value in (False, -0.01, 1.01)]
        invalid += [("widget", widget, "width", value) for value in (0, -1, 16385)]
        invalid += [("widget", widget, "x", value) for value in (float("inf"), 10**400, 1e308)]
        invalid += [("widget", widget, "y", -20001), ("widget", widget, "z", 10000)]
        invalid += [("widget", widget, "text", value) for value in ("\0", "\ud800", "C" * 4097, [])]
        for kind, obj, field, replacement in invalid:
            with self.subTest(kind=kind, field=field):
                self.assert_error("invalid_field_value", kind, obj, field, replacement)
        self.assertEqual(validate("page", page, "width", 20), ["pageWidth"])
        self.assertEqual(validate("page", page, "width", 20000), ["pageWidth"])
        self.assertEqual(validate("page", page, "backgroundOpacity", 0), ["backgroundOpacity"])
        self.assertEqual(validate("widget", widget, "width", 16384), ["width"])
        self.assertEqual(validate("widget", widget, "x", 20000), ["x"])
        self.assertEqual(validate("widget", widget, "z", -9999), ["z"])
        self.assertEqual(validate("widget", widget, "text", ""), ["props", "text"])

    def test_preview_is_bounded_and_unchanged_uses_original_value(self):
        current = "文本" * 400
        obj = dict(widgetType="label", props=dict(text=current))
        meta = describe("widget", obj)["text"]
        self.assertLessEqual(len(meta["value"]), 160)
        self.assertTrue(meta["value"].endswith("…"))
        self.assertTrue(meta["truncated"])
        self.assert_error("unchanged_field", "widget", obj, "text", current)
        self.assertEqual(validate("widget", obj, "text", current, allow_unchanged=True), ["props", "text"])
        self.assertEqual(validate("widget", obj, "text", meta["value"]), ["props", "text"])
        meta["pathComponents"].append("tampered")
        self.assertEqual(describe("widget", obj)["text"]["pathComponents"], ["props", "text"])
        self.assertEqual(describe("widget", {"widgetType": "label", "props": {"text": {"lua": current}}}),
                         {"widgetType": dict(pathComponents=["widgetType"], type="string",
                                             writable=False, value="label")})


if __name__ == "__main__":
    unittest.main()
