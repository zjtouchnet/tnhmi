"""Verify every exported record against the bundled declaration source, not invocation behavior."""
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import unittest

SKILL = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("lua_api", SKILL / "scripts/lua_api.py")
API = importlib.util.module_from_spec(spec)
spec.loader.exec_module(API)

class LuaCatalogParity(unittest.TestCase):
    def test_picture_table_methods_are_published_on_ui(self):
        signatures = {
            "setJsonValue": "setJsonValue(cid: string, json: string)",
            "setHelpValue": "setHelpValue(cid: string, values: CSelectHelp)",
        }
        for name, signature in signatures.items():
            row = API.lookup("CUILuaUtil." + name, 0)["signatures"][0]
            self.assertEqual(row["signature"], signature)
            self.assertEqual(row["returnType"], "boolean")

    def test_type_lookup_routes_to_bounded_published_methods_without_changing_type(self):
        result = API.lookup("CLuaTreeUtil", 1)
        self.assertEqual(result["signatures"][0]["origin"], "published_type")
        self.assertEqual(result["methodSearch"], "python scripts/lua_api.py --search CLuaTreeUtil. --limit 10")
        methods = API.search("CLuaTreeUtil.", 10)
        self.assertTrue(methods["success"])
        self.assertLessEqual(len(methods["results"]), 10)
        for item in methods["results"]:
            exact = API.lookup(item["apiId"], 0)
            self.assertEqual(exact["apiId"], item["apiId"])
            self.assertNotIn("methodSearch", exact)

    def test_reviewed_tree_examples_replace_bad_historical_rows_without_changing_signatures(self):
        overrides = API.read_json(SKILL / "catalogs/lua-api/semantic-overrides.json")["overrides"]
        reviewed = next(o for o in overrides if "CLuaTreeUtil.setHelp" in o["apiIds"])
        for method in ("CLuaTreeUtil.setHelp", "CLuaTreeUtil.setHelpSort"):
            result = API.lookup(method, 1)
            self.assertEqual(result["exampleSource"], "source-reviewed-override")
            self.assertEqual(result["examples"], reviewed["examplesByApiId"][method])
            self.assertEqual(result["signatures"][0]["returnType"], "nil")
            self.assertFalse(result["executionPerformed"])
            limited = API.lookup(method, 0)
            self.assertEqual(limited["examples"], [])
            self.assertEqual(limited["exampleCount"], 1)
            self.assertTrue(limited["examplesTruncated"])
        legacy = API.read_json(SKILL / "catalogs/lua/api_examples_v2_src/CLuaGridUtil.json")["examples"]
        grid = API.lookup("CLuaGridUtil.setHelp", 1)
        self.assertEqual(grid["exampleSource"], "historical-catalog")
        self.assertEqual(grid["examples"][0]["code"], next(x["code"] for x in legacy if x["apiId"] == "CLuaGridUtil.setHelp"))

    def test_all_source_records_exported_exactly(self):
        source = (SKILL / "catalogs/source-contracts/designer/src/editor/lua/LuaApiCatalogData.inc.txt").read_text(encoding="utf-8-sig")
        expected = []
        for line in source.splitlines():
            raw = line.strip().rstrip(",")
            if raw.startswith("{"):
                values = json.loads("[" + raw[1:-1] + "]")
                self.assertEqual(len(values), 7)
                expected.append(tuple(values))
        index = API.read_json(SKILL / "catalogs/lua-api/index.json")
        actual = []
        for group in index["namespaces"]:
            data = API.read_json(SKILL / "catalogs/lua-api" / group["file"])
            self.assertEqual(data["namespace"], group["namespace"])
            self.assertEqual(len(data["entries"]), group["entryCount"])
            for row in data["entries"]:
                actual.append((group["namespace"], row["name"], row["signature"], row["returnType"], row["kindCode"], row["owner"], row["origin"]))
        self.assertEqual(Counter(actual), Counter(expected))
        self.assertEqual(len(actual), int(re.search(r"// Entries: (\d+)", source)[1]))
        self.assertEqual(index["entryCount"], len(actual))

    def test_media_output_signatures_and_review_are_real(self):
        rows = API.lookup("CTNLuaInfer.getClasses", 1)
        self.assertEqual(rows["signatures"][0]["signature"], "getClasses(help: CSelectHelp)")
        self.assertEqual(rows["signatures"][0]["returnType"], "boolean")
        self.assertTrue(rows["semanticReviewAvailable"])
        self.assertEqual(rows["semanticReviewDate"], "2026-10-03")
        self.assertFalse(rows["executionPerformed"])
        self.assertTrue(rows["examples"])
        self.assertEqual(API.lookup("CTNLuaPlayer.fastForward", 0)["signatures"][0]["signature"], "fastForward(seconds: number = 10)")
        self.assertEqual(API.lookup("CTNLuaPlayer.getPosition", 0)["signatures"][0]["returnType"], "number")
        with self.assertRaises(ValueError):
            API.lookup("CTNLuaPlayer.isSupported")

if __name__ == "__main__":
    unittest.main()
