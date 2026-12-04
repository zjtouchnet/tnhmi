"""Portable content/retrieval guards only; no Lua/SQLite/runtime execution."""
import importlib.util
import json
from pathlib import Path
import re
import unittest

SKILL=Path(__file__).resolve().parents[2]
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))

class LuaDatabaseExampleTest(unittest.TestCase):
    def test_selected_scenarios_and_standalone_files_agree(self):
        docs={r['id']:r for r in read(SKILL/'catalogs/lua/scenarios_v2.json')['documents']}
        for name in ['sqlite','file']:
            record=docs['scenario.'+name]
            for field,relative in [('code',f'examples_v2/{name}.lua'),('codeEn',f'examples_v2/en/{name}.lua')]:
                self.assertEqual(record[field].rstrip(),(SKILL/'catalogs/lua'/relative).read_text(encoding='utf8').rstrip())
            for field,pathKey in [('markdownContent','markdown'),('markdownEnContent','markdownEn')]:
                self.assertEqual(record[field],(SKILL/'catalogs/lua'/record[pathKey]).read_text(encoding='utf8'))

    def test_shared_project_receiver_is_not_reopened_by_examples(self):
        bad=re.compile(r'(?m)^\s*(?:if\s+not\s+)?ldb:(?:login|logout|setSQLiteDB)\s*\(')
        for record in read(SKILL/'catalogs/lua/api_examples_v2_src/LuaSQLite.json')['examples']:
            for key in ['code','codeEn']:
                self.assertIsNone(bad.search(record[key]),record['apiId'])
        code=(SKILL/'catalogs/lua/examples_v2/sqlite.lua').read_text(encoding='utf8')
        self.assertIn('CTNLuaSQLiteUtil()',code)
        self.assertIsNone(bad.search(code))

    def test_exact_lookup_serves_corrected_binding_example(self):
        spec=importlib.util.spec_from_file_location('sqlite_example_api',SKILL/'scripts/lua_api.py')
        api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
        result=api.lookup('LuaSQLite.setSQLiteDB',1)
        self.assertTrue(result['success']);self.assertTrue(result['examples'])
        code=result['examples'][0]['code']
        self.assertNotIn(':login(',code)
        self.assertIn("projectQuery:setSQLiteDB('local_db')",code)

if __name__=='__main__':unittest.main()
