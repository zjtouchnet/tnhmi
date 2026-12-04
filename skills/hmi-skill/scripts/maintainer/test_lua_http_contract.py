"""Check real offline HTTP lookup results; not a substitute for native execution."""
import importlib.util
import json
from pathlib import Path
import unittest

SKILL = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('lua_api', SKILL / 'scripts/lua_api.py')
API = importlib.util.module_from_spec(spec)
spec.loader.exec_module(API)


class HttpLookupContract(unittest.TestCase):
    def test_every_registered_method_is_queryable_with_an_exact_signature(self):
        contract = json.loads((SKILL / 'catalogs/lua/http_client_contract.json').read_text(encoding='utf-8'))
        for method in contract['methods']:
            with self.subTest(method=method['name']):
                result = API.lookup('CTNHttpUtil.' + method['name'], 1)
                self.assertEqual(result['signatures'][0]['signature'], method['signature'])
                self.assertEqual(result['signatures'][0]['returnType'], method['returnType'])
                self.assertFalse(result['executionPerformed'])
                self.assertTrue(result['examples'])

    def test_response_is_not_a_boolean_or_http_status(self):
        result = API.lookup('CTNHttpUtil.get', 1)
        self.assertEqual(result['signatures'][0]['returnType'], 'CIntent')
        self.assertTrue(result['semanticReviewAvailable'])
        self.assertIn('references/logic/lua-http-client.md',
                      [item['reference'] for item in result['sourceReviewedSemantics']])
        self.assertFalse(result['executionPerformed'])

    def test_cpp_only_overloads_are_not_invented_as_lua_methods(self):
        for name in ('execute', 'upload', 'transportOk'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                API.lookup('CTNHttpUtil.' + name)


if __name__ == '__main__':
    unittest.main()
