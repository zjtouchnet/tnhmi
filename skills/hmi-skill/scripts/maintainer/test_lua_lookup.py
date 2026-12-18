"""Published-name discovery remains exact and non-executing."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("lua_api", SKILL / "scripts/lua_api.py")
MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MODULE)


class LuaLookupTest(unittest.TestCase):
    def test_signature_batch_reads_only_the_index_and_selected_owner_once(self):
        with patch.object(MODULE, "read_json", wraps=MODULE.read_json) as read:
            result = MODULE.signatures_for_queries(["ui:read", "ui:set"])
        self.assertEqual(result["count"], 2)
        self.assertEqual(len(read.call_args_list), 2)
        self.assertTrue(all(call.args[0].parent == MODULE.CATALOG for call in read.call_args_list))

    def test_file_batch_roundtrip_preserves_signatures_and_refuses_output_cursor(self):
        argv = [sys.executable, "-B", str(SKILL / "scripts/lua_api.py"), "--queries-file", "-"]
        names = ["CLuaChartUtil.setWnd", "CLuaChartUtil.setOption", "ui:read"]

        def run(*args):
            return subprocess.run([*argv, *args], input=json.dumps(names), capture_output=True,
                                  encoding="utf-8", timeout=15)

        first = run("--max-bytes", "1024")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        page = json.loads(first.stdout)
        self.assertTrue(page["nextCursor"])
        second = run("--max-bytes", "1024", "--cursor", page["nextCursor"])
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        self.assertEqual(json.loads(second.stdout)["start"], len(page["parts"]))
        with tempfile.TemporaryDirectory(prefix="lua-query-") as directory:
            path = Path(directory) / "queries.json"
            rejected = run("--output", str(path), "--cursor", page["nextCursor"])
            self.assertNotEqual(rejected.returncode, 0)
            self.assertFalse(path.exists())
            saved = run("--output", str(path))
            self.assertEqual(saved.returncode, 0, saved.stderr + saved.stdout)
            self.assertTrue(json.loads(saved.stdout)["success"])
            self.assertEqual(MODULE.read_json(path), MODULE.signatures_for_queries(names))
            self.assertNotEqual(run("--output", str(path)).returncode, 0)

    def test_grid_combo_delegate_lookup_preserves_signature_and_field_name_example(self):
        result = MODULE.lookup("CLuaGridUtil.setColComboDelegate", 1)
        self.assertTrue(result["success"])
        self.assertTrue(result["semanticReviewAvailable"])
        self.assertFalse(result["executionPerformed"])
        self.assertEqual(result["exampleSource"], "source-reviewed-override")
        example = result["examples"][0]
        self.assertIn(example["signature"], {item["signature"] for item in result["signatures"]})
        self.assertIn("'id', 'name', true, 0, 0)", example["code"])
        self.assertNotIn("'A001', '设备一', true", example["code"])
        self.assertEqual(MODULE.lookup("CSelectHelp.addStringLine2", 0)["signatures"][0]["returnType"], "boolean")
        for item in result["sourceReviewedSemantics"]:
            self.assertTrue((SKILL / item["reference"]).is_file())

    def test_grid_output_container_review_preserves_declared_overloads_and_example_scope(self):
        result = MODULE.lookup("CLuaGridUtil.GetSelectedValue", 1)
        declarations = {entry["signature"]:entry["returnType"] for entry in result["signatures"]}
        self.assertEqual(declarations["GetSelectedValue(field: string)"], "string")
        self.assertEqual(declarations["GetSelectedValue(help: CSelectHelp)"], "number")
        self.assertTrue(result["semanticReviewAvailable"])
        self.assertFalse(result["executionPerformed"])
        self.assertEqual(result["exampleSource"], "source-reviewed-override")
        self.assertEqual(result["examples"][0]["signature"], "GetSelectedValue(help: CSelectHelp)")
        self.assertIn(result["examples"][0]["signature"], declarations)
        for item in result["sourceReviewedSemantics"]:
            self.assertTrue((SKILL / item["reference"]).is_file())
        coords = MODULE.lookup("CLuaGridUtil.getSelectedItems", 0)
        self.assertTrue(coords["semanticReviewAvailable"])
        self.assertEqual(coords["signatures"][0]["returnType"], "number")
        self.assertEqual(coords["examples"], [])

    def test_control_name_miss_routes_to_existing_catalog_not_fake_lua_api(self):
        result = MODULE.search("function_key", 3)
        self.assertFalse(result["success"])
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["results"], [])
        self.assertFalse(result["executionPerformed"])
        alternative = result["alternativeLookup"]
        self.assertEqual(alternative["domain"], "control-configuration")
        self.assertEqual(alternative["requestedType"], "function_key")
        self.assertEqual(alternative["argv"],
                         ["python", "scripts/catalog.py", "controls", "show", "function_key"])
        index = json.loads((SKILL / "catalogs/controls/authoritative-index.json").read_text(encoding="utf-8"))
        self.assertTrue(any(item["requestedType"] == alternative["requestedType"]
                            for item in index["controls"]))
        prop = MODULE.search("actionType", 3)
        self.assertFalse(prop["success"])
        self.assertEqual(prop["results"], [])
        self.assertIn("routingHint", prop)
        self.assertNotIn("alternativeLookup", prop, "Do not guess a control owner for a generic property")
        miss = MODULE.search("noSuchOwner.GetCell", 3)
        self.assertFalse(miss["success"])
        self.assertNotIn("alternativeLookup", miss)
        self.assertNotIn("routingHint", miss)

    def test_checked_tree_aliases_share_reviewed_output_contract_without_invented_get(self):
        aliases = ("CLuaTreeUtil.getSelectedNodes", "CLuaTreeUtil.getSelected", "CLuaTreeUtil.getSelectedHelp")
        for name in aliases:
            result = MODULE.lookup(name, 0)
            self.assertTrue(result["success"])
            self.assertEqual(result["apiId"], name)
            self.assertFalse(result["executionPerformed"])
            self.assertTrue(any(set(item["apiIds"]) == set(aliases)
                                for item in result["sourceReviewedSemantics"]))
            self.assertEqual(result["signatures"][0]["returnType"], "number")
        example = MODULE.lookup(aliases[0], 1)
        self.assertEqual(example["exampleSource"], "source-reviewed-override")
        self.assertEqual(len(example["examples"]), 1)
        self.assertEqual(MODULE.lookup("CSelectHelp.valueString", 0)["signatures"][0]["returnType"], "string")
        for name in ("CSelectHelp.rows", "CSelectHelp.size"):
            result = MODULE.lookup(name, 0)
            self.assertTrue(result["semanticReviewAvailable"])
            self.assertEqual(result["signatures"][0]["returnType"], "number")
        with self.assertRaises(ValueError):
            MODULE.lookup("CSelectHelp.get", 0)

    def test_explicit_grid_owner_and_missing_method_route_without_inventing_api(self):
        expected = ["references/logic/lua-objects-and-tables.md", "references/pages/property-grid.md"]
        for query in ("CLuaGridUtil", "CLuaGridUtil.GetCell", "cluagridutil.SetCell"):
            result = MODULE.search(query, 2)
            self.assertEqual(result["semanticReferences"], expected)
            self.assertFalse(result["executionPerformed"])
            for relative in result["semanticReferences"]:
                self.assertTrue((SKILL / relative).is_file())
            if "." in query:
                self.assertFalse(result["success"])
                self.assertEqual(result["count"], 0)
                self.assertEqual(result["results"], [])
        self.assertEqual(MODULE.search("read", 2)["semanticReferences"], [])
        self.assertEqual(MODULE.search("noSuchOwner.GetCell", 2)["semanticReferences"], [])

    def test_quoted_batch_list_returns_specific_nonexecuting_correction(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/lua_api.py"),
                                 "--queries", "CLuaChartUtil.setWnd CLuaChartUtil.redraw"], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertFalse(data["success"])
        self.assertFalse(data["executionPerformed"])
        self.assertIn("separate argument", data["error"])
        self.assertIn("--queries CLuaChartUtil.setWnd CLuaChartUtil.redraw", data["error"])

    def test_exact_batch_returns_each_real_signature_without_examples(self):
        names = ["CLuaChartUtil.setWnd", "CLuaChartUtil.setOption", "ui:setProp"]
        result = MODULE.signatures_for_queries(names)
        self.assertTrue(result["success"])
        self.assertEqual(result["count"], 3)
        self.assertFalse(result["executionPerformed"])
        for item, name in zip(result["results"], names):
            self.assertEqual(item["signatures"], MODULE.lookup(name, 0)["signatures"])
            self.assertNotIn("examples", item)
        for bad in ([], names + names, ["noSuchOwner.noSuchApi"]):
            with self.assertRaises(ValueError):
                MODULE.signatures_for_queries(bad)

    def test_conflicting_batch_and_search_is_refused_without_execution(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/lua_api.py"),
                                 "--search", "read", "--queries", "ui:setProp"], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertFalse(data["success"])
        self.assertFalse(data["executionPerformed"])
        self.assertEqual(result.stderr, "")

    def test_wrong_subcommand_returns_actionable_json_without_lookup_execution(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/lua_api.py"),
                                 "show", "ui:setProp"], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertFalse(data["success"])
        self.assertFalse(data["executionPerformed"])
        self.assertEqual(data["usage"]["lookup"], "python scripts/lua_api.py <published-api>")

    def test_search_supplies_exact_declared_overloads_without_extra_lookup(self):
        result = MODULE.search("CUILuaUtil.read", 1)
        self.assertEqual(len(result["results"]), 1)
        item = result["results"][0]
        self.assertEqual(item["apiId"], "CUILuaUtil.read")
        exact = MODULE.lookup("ui:read", 0)
        signatures = [{k: entry[k] for k in ("signature", "returnType", "kindCode") if k in entry}
                      for entry in exact["signatures"]]
        self.assertEqual(item["signatures"], list({str(s): s for s in signatures}.values()))
        self.assertNotIn("examples", item)
        self.assertFalse(result["executionPerformed"])

    def test_bare_method_discovers_actual_ui_owner(self):
        result = MODULE.search("setClickEvent")
        item = next(item for item in result["results"] if item["apiId"] == "CUILuaUtil.setClickEvent")
        self.assertEqual(item["query"], "ui:setClickEvent")
        self.assertFalse(result["executionPerformed"])
        exact = MODULE.lookup(item["query"], 0)
        self.assertTrue(exact["success"])
        self.assertTrue(exact["signatures"])

    def test_search_does_not_invent_api_or_guess_ambiguous_read_owner(self):
        self.assertFalse(MODULE.search("noSuchMethod9x87")["success"])
        result = MODULE.search("read", 2)
        self.assertLessEqual(len(result["results"]), 2)
        self.assertTrue(result["truncated"])
        with self.assertRaises(ValueError):
            MODULE.lookup("setClickEvent")

    def test_invalid_limits_are_rejected(self):
        for limit in (0, 31):
            with self.assertRaises(ValueError):
                MODULE.search("read", limit)


if __name__ == "__main__":
    unittest.main()
