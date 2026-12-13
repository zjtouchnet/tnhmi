"""Exercise saved Lua links and the guarded file transaction without running Lua."""

import base64
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from file_round import _json_patch, _lua_patch
from json_delta import _edit_lua
from project_lua_links import plan, scan


class ProjectLuaLinksTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent / "unused-project"
        self.manifest = self.root / "project.tnp"
        self.devices = self.root / "device"
        self.page = self.root / "pages/home.tui"
        self.script = self.page.with_suffix(".lua")
        self.device = self.devices / "local.json"
        self.docs = {
            self.manifest: {"paths": {"pages": "pages", "devices": "device"}},
            self.page: {"ui_code": "home", "widgets": [{"widgetId": "status"}]},
            self.root / "pages/other.tui": {"ui_code": "other", "widgets": [{"widgetId": "foreign"}]},
            self.device: {"deviceId": "0", "points": [
                {"pointId": "old", "segment": "LW", "address": "1", "accessMode": "readWrite"},
                {"pointId": "new", "segment": "LW", "address": "2", "accessMode": "readWrite"},
                {"pointId": "readonly", "segment": "LW", "address": "3", "accessMode": "read"},
                {"pointId": "12", "segment": "LW", "address": "4", "accessMode": "readWrite"},
            ]},
        }

    def scan(self):
        return scan(self.docs, self.manifest, self.devices)

    def plan(self, mapping=None):
        return plan(self.docs, self.manifest, self.devices, {"old": "new"} if mapping is None else mapping)

    def lifecycle(self, raw, enabled=True, path="initScriptBase64"):
        encoded = base64.b64encode(raw).decode("ascii")
        self.docs[self.page]["lifecycle"] = {"enable_init_script": enabled, path: encoded}
        return encoded

    def test_literal_links_comments_and_non_host_calls(self):
        self.docs[self.script] = b'''-- ui:readByID("comment")
--[=[ ui:set("long_comment", "ignored") ]=]
local a = [=[ ui:openDialog("long_string", input, output) ]=]
local b = "ui:readByID('ordinary_string')"
obj.ui:readByID('different_receiver')
ui:set("status", "DISCARD THIS VALUE")
ui:set("foreign", "DISCARD THIS VALUE")
ui:openDialog("other", input, output)
ui:openDialog("unknown_page", input, output)
ui:writeByID("unknown_point", "DISCARD THIS VALUE")
ui:readByID("old")
'''
        findings = self.scan()
        self.assertEqual([(row["code"], row["severity"], row["line"], row["target"]) for row in findings], [
            ("luaWidgetMissing", "error", 7, "foreign"),
            ("luaPageMissing", "error", 9, "unknown_page"),
            ("luaPointMissing", "error", 10, "unknown_point"),
        ])
        self.assertTrue(all(row["path"] == "pages/home.lua" and row["pathComponents"] == [] for row in findings))
        self.assertNotIn("DISCARD", json.dumps(findings))

    def test_typed_action_targets_and_addresses(self):
        self.docs[self.script] = b'''ui:executeAction("page.navigate", { ["target"] = "missing", arguments = {name="private value"} })
ui:executeAction("control.batchUpdate", {updates={{target="status"}, {target="missing_control", value="private value"}}})
ui:executeAction("variable.write", {target={deviceId="0", segment="LW", address="001"}, value="private value"})
ui:read("0", "LB", "299", "BOOL", 1)
ui:read("0", "LW", addr, "UINT16", 1)
ui:write("0", "LW", "32", "unrelated write", "UINT16", 1)
ui:executeActions({{actionType="control.update", parameters={target="missing_batch", value="private value"}}})
'''
        self.assertEqual([(row["code"], row["line"]) for row in self.scan()], [
            ("luaPageMissing", 1), ("luaWidgetMissing", 2), ("luaAddressReview", 5), ("luaWidgetMissing", 7),
        ])
        edits, reviews = self.plan()
        self.assertEqual(edits, {})
        self.assertEqual([(r["code"], r["line"]) for r in reviews], [("luaAddressReview", 3), ("luaAddressReview", 5)])
        self.assertEqual(reviews[0]["target"], {"deviceId": "0", "segment": "LW", "address": "001"})
        self.assertNotIn("private value", json.dumps(reviews))

    def test_lifecycle_and_invalid_encoding(self):
        self.lifecycle(b'ui:readByID("missing")\nui:set("status", "ignored")\nui:openDialog("other", x,y)', enabled=False)
        self.docs[self.page]["lifecycle"]["closeScriptBase64"] = "not base64 !"
        self.docs[self.script] = b"\xff"
        findings = self.scan()
        self.assertEqual([(r["code"], r["severity"], r["pathComponents"]) for r in findings], [
            ("luaEncoding", "review", []),
            ("luaPointMissing", "review", ["lifecycle", "initScriptBase64"]),
            ("luaEncoding", "review", ["lifecycle", "closeScriptBase64"]),
        ])

    def test_repeated_edits_and_existing_destination_are_reversible(self):
        raw = (b'\xef\xbb\xbfui:readByID("old")\r\nui:readByID("old")\r\n'
               b'ui:writeByID(\'old\', tostring(ui:readByID("old")))\r\n'
               b'-- ui:readByID("old")\r\nlocal ignored = \'ui:readByID("old")\'\r\n'
               b'local preexisting = ui:readByID("new")\r\n')
        self.docs[self.script] = raw
        orig = copy.deepcopy(self.docs)
        edits, reviews = self.plan()
        self.assertEqual(reviews, [])
        result, _ = _lua_patch(raw, edits[self.script], False, None)
        self.assertEqual(result, raw.replace(b'"old"', b'"new"', 3).replace(b"'old'", b"'new'"))
        inverse = [dict(c, oldText=c["newText"], newText=c["oldText"]) for c in edits[self.script]]
        self.assertEqual(_edit_lua(result, inverse), raw)
        self.assertEqual(self.docs, orig)

    def test_lifecycle_edit_preserves_encoding_and_other_page_fields(self):
        code = b'\xef\xbb\xbfui:writeByID("old", tonumber(x))\r\n-- "old"\r\n'
        previous = self.lifecycle(code)
        raw = json.dumps(self.docs[self.page], indent=2).encode("utf-8")
        edits, reviews = self.plan()
        self.assertEqual(reviews, [])
        change, = edits[self.page]
        self.assertEqual(change["oldValue"], previous)
        self.assertEqual(base64.b64decode(change["newValue"]), code.replace(b'"old"', b'"new"', 1))
        result, _ = _json_patch(raw, edits[self.page], False, None)
        expected = copy.deepcopy(self.docs[self.page])
        expected["lifecycle"]["initScriptBase64"] = change["newValue"]
        self.assertEqual(json.loads(result), expected)

    def test_dynamic_numeric_and_incompatible_directions_are_reviewed(self):
        self.docs[self.script] = b'''ui:writeByID("old", value)
ui:readByID("old")
ui:readByID("old" .. suffix)
ui:readByID(12)
ui:readByID("o\\108d")
'''
        edits, reviews = self.plan({"old": "readonly", "12": "new"})
        self.assertEqual([(r["code"], r["line"]) for r in reviews], [
            ("luaPointAccessReview", 1), ("luaDynamicPoint", 3),
            ("luaPointLiteralReview", 4), ("luaDynamicPoint", 5),
        ])
        self.assertEqual(_edit_lua(self.docs[self.script], edits[self.script]),
                         self.docs[self.script].replace(b'ui:readByID("old")', b'ui:readByID("readonly")'))

    def test_unpaired_module_and_shadowed_host_are_reviewed(self):
        self.docs[self.root / "pages/helper.lua"] = b'ui:set("other_widget", "value")\nui:readByID("old")'
        self.docs[self.script] = b'local ui = make_host()\nui:readByID("old")'
        self.assertEqual([r["code"] for r in self.scan()], ["luaWidgetScopeReview", "luaHostReview"])
        edits, reviews = self.plan()
        self.assertEqual(edits, {})
        self.assertEqual([r["code"] for r in reviews], ["luaUnpairedScript", "luaHostReview"])

    def test_cr_only_comments_and_nested_positioning(self):
        raw = b'-- ui:readByID("ignore")\rlocal s="" .. ui:readByID("old")\rlocal t={[ui:readByID("old")]=x}'
        self.docs[self.script] = raw
        self.assertEqual(self.scan(), [])
        edits, reviews = self.plan()
        self.assertEqual(reviews, [])
        self.assertEqual(_edit_lua(raw, edits[self.script]), raw.replace(b'"old"', b'"new"'))

    def test_unclosed_long_comment_or_string_never_yields_a_call(self):
        for raw in (b'--[=[ ui:readByID("old")', b'local s=[[ ui:readByID("old")', b'ui:readByID(,"old")'):
            with self.subTest(raw=raw):
                self.docs[self.script] = raw
                edits, reviews = self.plan()
                self.assertEqual(edits, {})
                self.assertEqual([r["code"] for r in reviews], ["luaSyntaxReview"])

    def test_conditional_control_links_remain_review_items(self):
        self.docs[self.script] = b'''function update()
    if cfg.kind == "timer" then
        ui:set("timer_value_0", "0")
        ui:readByID("missing_point")
    end
end
if present then ui:executeAction("control.update", {target="optional_widget"}) end
ui:set("required_widget", "ok")
'''
        self.assertEqual([(r["code"], r["severity"], r["line"]) for r in self.scan()], [
            ("luaWidgetConditionalReview", "review", 3),
            ("luaPointMissing", "error", 4),
            ("luaWidgetConditionalReview", "review", 7),
            ("luaWidgetMissing", "error", 8),
        ])

    def test_used_ids_only_include_generated_edits(self):
        self.docs[self.script] = b'ui:readByID("OLD")\r\n-- Mixed endings require review\n'
        self.lifecycle(b'ui:readByID("OLD")')
        used = set()
        edits, reviews = plan(self.docs, self.manifest, self.devices, {"Old": "new", "12": "readonly"}, used=used)
        self.assertEqual(set(edits), {self.page})
        self.assertEqual(used, {"Old"})
        self.assertEqual([r["code"] for r in reviews], ["luaAnchorReview"])
        del self.docs[self.page]["lifecycle"]
        used.clear()
        edits, _ = plan(self.docs, self.manifest, self.devices, {"Old": "new"}, used=used)
        self.assertEqual(edits, {})
        self.assertEqual(used, set())


if __name__ == "__main__":
    unittest.main()
