"""Verify offline Lua references and metadata without launching a Lua host."""

import base64
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_script_facts import extract


class ProjectScriptFactTests(unittest.TestCase):
    def saved_lua(self, code):
        return extract("pages/filename_not_page_id.lua", "lua", code)

    def test_literal_calls_report_references_without_payloads(self):
        facts = self.saved_lua(b'''-- ui:readByID("comment")\r
local s = [=[ ui:writeByID("long_string", 10) ]=]\r
obj.ui:readByID("other_receiver")\r
ui:readByID("temperature")\r
ui:writeByID("pump", "private-string")\r
ui:set("label", "private-value")\r
ui:openDialog("trends", input, output)\r
ui:read("0", "LW", "010", "UINT16", 1)\r
ui:write(1, "LB", "11", false, "BOOL", 1)\r
''')
        self.assertEqual(facts["nodes"], [])
        self.assertEqual(facts["reviews"], [])
        self.assertEqual([(row["line"], row["relation"], row["target"]) for row in facts["links"]], [
            (4, "read", {"kind": "point", "id": "temperature"}),
            (5, "write", {"kind": "point", "id": "pump"}),
            (6, "uses", {"kind": "widget", "id": "label", "pageId": ""}),
            (7, "navigate", {"kind": "page", "id": "trends"}),
            (8, "read", {"kind": "address", "deviceId": "0", "segment": "LW", "address": "010"}),
            (9, "write", {"kind": "address", "deviceId": "1", "segment": "LB", "address": "11"}),
        ])
        for row in facts["links"]:
            self.assertEqual(row["source"], {"kind": "page", "id": ""})
            self.assertEqual(row["pathComponents"], [])
            self.assertNotIn("review", row)
        self.assertNotIn("private", json.dumps(facts))
        self.assertNotIn("filename_not_page_id", json.dumps(facts))

    def test_local_literals_aliases_and_typed_action_targets_need_review(self):
        facts = self.saved_lua(b'''local cmd = "pump"
local second = cmd
local target = "label"
local target_page = "trends"
local action <const> = "page.navigate"
local addr = 22
ui:readByID(second)
ui:set(target, output)
ui:executeAction(action, {target=target_page, arguments={secret="private"}})
ui:executeActions({
    {actionType="variable.write", parameters={target={deviceId="0", segment="LW", address=addr}}},
    {actionType="control.batchUpdate", parameters={updates={{target=target, value="private"}, {target="fixed"}}}},
})
ui:readByID("literal")
''')
        self.assertEqual(facts["reviews"], [])
        self.assertEqual([(row["line"], row["target"].get("id", row["target"].get("address")), row.get("review"))
                          for row in facts["links"]], [
            (7, "pump", True), (8, "label", True), (9, "trends", True), (10, "22", True),
            (10, "label", True), (10, "fixed", None), (14, "literal", None),
        ])
        self.assertNotIn("private", json.dumps(facts))

    def test_mutation_shadowing_and_runtime_expressions_are_dynamic(self):
        facts = self.saved_lua(b'''local mutated = "do_not_guess"
local shadowed = "do_not_guess"
local assigned = "do_not_guess"
local loop_item = "do_not_guess"
mutated, table[1], other = get_input()
function handler(shadowed) ui:readByID(shadowed) end
function assigned() end
for loop_item = 1, 2 do ui:readByID(loop_item) end
ui:readByID(mutated) ui:writeByID(assigned, "secret")
local dynamic = "custom" .. suffix
ui:readByID(dynamic)
ui:set(obj.widget, "secret")
ui:read("0", "LW", unknown, "INT16", 1)
ui:executeAction(some_action, {})
''')
        self.assertEqual(facts["links"], [])
        self.assertEqual(facts["reviews"], [
            {"code": "luaDynamicPoint", "count": 5, "lines": [6, 8, 9], "pathComponents": []},
            {"code": "luaDynamicWidget", "count": 1, "lines": [12], "pathComponents": []},
            {"code": "luaDynamicAddress", "count": 1, "lines": [13], "pathComponents": []},
            {"code": "luaDynamicAction", "count": 1, "lines": [14], "pathComponents": []},
        ])
        self.assertNotIn("do_not_guess", json.dumps(facts))
        self.assertNotIn("secret", json.dumps(facts))

    def test_scope_order_and_multiple_calls_on_the_same_line(self):
        facts = self.saved_lua(b'''ui:readByID(inner)
do
    local inner = "ok"
    ui:readByID(inner) ui:readByID("ok")
end
ui:readByID(inner)
if active then ui:set("optional", 1) end
''')
        self.assertEqual(facts["reviews"], [
            {"code": "luaDynamicPoint", "count": 2, "lines": [1, 6], "pathComponents": []},
        ])
        self.assertCountEqual([(row["line"], row["target"]["id"], row.get("review")) for row in facts["links"]], [
            (4, "ok", True), (4, "ok", None), (7, "optional", True),
        ])

    def test_page_lifecycle_uses_explicit_page_id_and_separate_locations(self):
        def encoded(raw):
            return base64.b64encode(raw).decode("ascii")

        facts = extract("pages/unrelated.tui", "page", {"ui_code": "home", "lifecycle": {
            "enable_init_script": True,
            "initScriptBase64": encoded(b'\xef\xbb\xbfui:set("status", "private")\rui:readByID(p)'),
            "closeScriptBase64": encoded(b'ui:openDialog("summary")\nui:readByID(p)'),
            "userTimerScriptBase64": "invalid base64!",
        }})
        self.assertEqual(facts["links"], [
            {"source": {"kind": "page", "id": "home"}, "target": {"kind": "widget", "id": "status", "pageId": "home"},
             "relation": "uses", "pathComponents": ["lifecycle", "initScriptBase64"], "line": 1},
            {"source": {"kind": "page", "id": "home"}, "target": {"kind": "page", "id": "summary"},
             "relation": "navigate", "pathComponents": ["lifecycle", "closeScriptBase64"], "line": 1, "review": True},
        ])
        self.assertEqual([(row["code"], row["lines"], row["pathComponents"]) for row in facts["reviews"]], [
            ("luaDynamicPoint", [2], ["lifecycle", "initScriptBase64"]),
            ("luaDynamicPoint", [2], ["lifecycle", "closeScriptBase64"]),
            ("luaEncoding", [1], ["lifecycle", "userTimerScriptBase64"]),
        ])

    def test_unusable_source_and_target_are_reported_without_echoing_them(self):
        cases = (
            (b'\xff', "luaEncoding"),
            (b'ui:readByID("unfinished"', "luaSyntaxReview"),
            (b'local ui = make_host()\nui:readByID("maybe")', "luaHostReview"),
            (b'ui:readByID("contains spaces and private content")', "luaDynamicPoint"),
        )
        for raw, code in cases:
            with self.subTest(code=code):
                self.assertEqual(self.saved_lua(raw), {"nodes": [], "links": [], "reviews": [
                    {"code": code, "count": 1, "lines": [1], "pathComponents": []},
                ]})


if __name__ == "__main__":
    unittest.main()
