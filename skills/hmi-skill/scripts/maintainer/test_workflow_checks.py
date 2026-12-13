"""Offline acceptance uses the same rules on staged and saved source views."""

import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build
import hmi_tasks as io
from project_changes import Snapshot
from workflow_checks import evaluate, MAX_CHECKS, validate


def raw(doc):
    return json.dumps(doc, ensure_ascii=False).encode("utf8")


def json_check(parts, value):
    return dict(kind="json", path="pages/home.tui", pathComponents=parts, equals=value)


def widget_check(**fields):
    return dict(kind="widget", pageId="Home", widgetId="description_label", **fields)


def link_check(source=None, target=None):
    source = source or dict(kind="widget", id="description_label", pageId="Home")
    target = target or dict(kind="point", id="1001", deviceId="0")
    return dict(kind="link", source=source, target=target, relation="read")


def lua_check(**fields):
    return dict(dict(kind="lua", path="pages/home.lua", contains="keep-private"), **fields)


class WorkflowChecksTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.site = Path(owner.name).resolve() / "line"
        self.entry = build(self.site)
        self.page = self.site / "pages/home.tui"
        self.lua = self.page.with_suffix(".lua")
        self.device = self.site / "device/local_hmi.json"

    def check(self, checks, *, staged=None, snapshot=None):
        return evaluate(snapshot or Snapshot(self.entry), [dict(id="first", checks=checks)], staged)

    def test_exact_json_types_and_missing_value(self):
        doc = io.read_json(self.page)
        doc["acceptance"] = dict(sequence=[True, 2.0, None], name="私有文本")
        staged = {self.page: raw(doc)}
        checks = [json_check(["acceptance"], doc["acceptance"]),
                  json_check(["acceptance", "sequence"], [1, 2.0, None]),
                  json_check(["acceptance", "sequence", 1], 2),
                  json_check(["acceptance", "sequence", 2], None),
                  json_check(["acceptance", "missing"], None)]
        results = self.check(checks, staged=staged)
        self.assertEqual([row["passed"] for row in results], [True, False, False, True, False])
        self.assertEqual(results[-1]["code"], "value_missing")
        self.assertNotIn("私有文本", str(results))
        self.assertTrue(all(set(row) == {"taskId", "index", "kind", "passed", "code"} for row in results))

    def test_staged_content_and_disk_snapshot_produce_the_same_receipt(self):
        doc = io.read_json(self.page)
        doc["widgets"][1]["props"]["text"] = "staged check value"
        doc["widgets"][1]["props"]["readDevice"]["address"] = "2"
        staged = {self.page: raw(doc), self.lua: b'return error("must never run")'}
        checks = [json_check(["widgets", 1, "props", "text"], "staged check value"),
                  widget_check(pathComponents=["props", "text"], equals="staged check value"),
                  link_check(target=dict(kind="point", id="2002")),
                  lua_check(contains="must never run")]
        saved = Snapshot(self.entry)
        before = {path: path.read_bytes() for path in staged}
        self.assertFalse(any(row["passed"] for row in self.check(checks, snapshot=saved)))
        staged_results = self.check(checks, staged=staged, snapshot=saved)
        self.assertTrue(all(row["passed"] for row in staged_results))
        self.assertEqual(before, {path: path.read_bytes() for path in staged})
        for path, content in staged.items():
            path.write_bytes(content)
        self.assertEqual(staged_results, self.check(checks))
        self.assertFalse(any(row["passed"] for row in self.check(checks, snapshot=saved)))

    def test_absence_requires_a_valid_unique_page_and_widget_list(self):
        missing = widget_check(present=False)
        self.assertFalse(self.check([missing])[0]["passed"])
        for doc in (None, dict(ui_code="home"), dict(ui_code="home", widgets=[{}])):
            staged = {self.page: None if doc is None else raw(doc)}
            self.assertFalse(self.check([missing], staged=staged)[0]["passed"])
        staged = {self.page: raw(dict(ui_code="home", widgets=[]))}
        self.assertTrue(self.check([missing], staged=staged)[0]["passed"])
        for invalid in (dict(missing, equals=None), dict(missing, present=0), dict(missing, pathComponents=[])):
            with self.assertRaises(ValueError):
                validate([dict(id="check", checks=[invalid])])

    def test_widget_checks_fail_on_duplicate_ids(self):
        doc = io.read_json(self.page)
        doc["widgets"].append(dict(doc["widgets"][1], widgetId="DESCRIPTION_LABEL"))
        self.assertEqual(self.check([widget_check()], staged={self.page: raw(doc)})[0]["code"],
                         "widget_ambiguous")
        extra_page = self.page.with_name("conflicting.tui")
        results = self.check([widget_check(), link_check()], staged={extra_page: raw(doc)})
        self.assertEqual(results[0]["code"], "page_ambiguous")
        self.assertFalse(results[1]["passed"])

    def test_only_resolved_effective_links_pass(self):
        page_lua_read = link_check(source=dict(kind="page", id="home"))
        self.assertTrue(all(row["passed"] for row in self.check([link_check(), page_lua_read])))
        staged = {self.lua: b'local id = "1001"\nreturn ui:readByID(id)\n'}
        self.assertEqual(self.check([page_lua_read], staged=staged)[0]["code"], "link_missing")
        doc = io.read_json(self.page)
        doc["widgets"][1]["props"]["readDevice"]["enabled"] = False
        self.assertEqual(self.check([link_check()], staged={self.page: raw(doc)})[0]["code"], "link_missing")
        device = io.read_json(self.device)
        device["points"][1]["address"] = device["points"][0]["address"]
        self.assertEqual(self.check([link_check()], staged={self.device: raw(device)})[0]["code"], "link_missing")
        device["points"][1]["pointId"] = device["points"][0]["pointId"]
        self.assertEqual(self.check([page_lua_read], staged={self.device: raw(device)})[0]["code"],
                         "endpoint_ambiguous")
        device["deviceId"] = "1"
        device["points"].pop()
        self.assertEqual(self.check([link_check()], staged={self.device.with_name("other.json"): raw(device)})[0]["code"],
                         "endpoint_ambiguous")

    def test_check_receipts_follow_task_and_check_order(self):
        tasks = [dict(id="first", checks=[widget_check(), lua_check()]),
                 dict(id="empty", checks=[]), dict(id="last", checks=[link_check()])]
        results = evaluate(Snapshot(self.entry), tasks)
        self.assertEqual([(row["taskId"], row["index"], row["kind"]) for row in results],
                         [("first", 0, "widget"), ("first", 1, "lua"), ("last", 0, "link")])

    def test_negative_lua_check_requires_known_readable_file(self):
        check = lua_check(contains="absent literal", present=False)
        self.assertTrue(self.check([check])[0]["passed"])
        self.assertEqual(self.check([check], staged={self.lua: None})[0]["code"], "source_missing")
        for content in (b'\xff', b'\x1bLua', b'return\x00', b'return fn(', b'--[[unclosed comment'):
            with self.subTest(content=content):
                self.assertEqual(self.check([check], staged={self.lua: content})[0]["code"], "source_invalid")
        self.assertEqual(self.check([dict(check, path="unknown.lua")])[0]["code"], "source_missing")

    def test_manifest_layout_cannot_select_an_unpinned_directory(self):
        manifest = io.read_json(self.entry)
        manifest["paths"]["pages"] = "elsewhere"
        staged = {self.entry: raw(manifest)}
        check = dict(json_check(["paths", "pages"], "elsewhere"), path=self.entry.name)
        results = self.check([check, link_check()], staged=staged)
        self.assertTrue(all(row["code"] == "source_invalid" for row in results))

    def test_invalid_inputs_raise_without_exposing_literals(self):
        for bad_path in ("../escape.lua", "pages/../home.lua", "pages//home.lua", "pages/./home.lua",
                         "C:/escape.lua", "pages/a.lua:stream", "pages\\home.lua", "/pages/home.lua",
                         "pages/NUL.lua", "pages/a /home.lua"):
            with self.subTest(path=bad_path), self.assertRaises(ValueError):
                self.check([lua_check(path=bad_path)])
        for bad_check in (json_check([True], 1), json_check([-1], 1), json_check([], float("inf")),
                          json_check([], {1: "wrong"}), lua_check(contains=""), lua_check(present=1),
                          widget_check(pathComponents=["x"]), dict(link_check(), relation=[])):
            with self.subTest(check=bad_check), self.assertRaises(ValueError):
                self.check([bad_check])
        with self.assertRaises(ValueError):
            validate([dict(id="first", checks=[lua_check()] * (MAX_CHECKS + 1))])
        with self.assertRaises(ValueError):
            validate([dict(id="first", checks=[]), dict(id="FIRST", checks=[])])
        with self.assertRaises(ValueError):
            self.check([lua_check()], staged={self.site / "pages" / ".." / "ignored.lua": b"x"})
        malformed = {self.page: b'{"keep-private": 1, "keep-private": 2}'}
        results = self.check([json_check([], {}), widget_check(), link_check()], staged=malformed)
        self.assertTrue(all(row["code"] == "source_invalid" for row in results))
        self.assertNotIn("keep-private", str(results))


if __name__ == "__main__":
    unittest.main()
