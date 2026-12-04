"""Malformed lang_tr cannot pass portable deep checking just because JSON parses."""
import base64
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('hmi_translation_check', Path(__file__).resolve().parents[1] / 'hmi.py')
hmi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hmi)


class TranslationCheckTest(unittest.TestCase):
    def encode(self, table):
        return base64.b64encode(json.dumps(table, ensure_ascii=False).encode()).decode()

    def errors(self, value):
        errors = []
        hmi.validate_page_translation(value, 'home.tui', errors)
        return errors

    def test_empty_and_valid(self):
        self.assertFalse(self.errors(''))
        self.assertFalse(self.errors(self.encode({'version': 1, 'items': [{'source': '压力', 'translations': {'cn': '压力', 'en': 'Pressure'}}]})))

    def test_truncated_or_non_utf8(self):
        for value in ('eyJpdGVtcyI6...', base64.b64encode(b'\xff').decode(), 'W10='):
            self.assertTrue(self.errors(value))

    def test_invalid_schema_types(self):
        for table in ({'version': True, 'items': []}, {'version': 1, 'items': [{'source': 'A', 'translations': {'en': 1}}]}):
            self.assertTrue(self.errors(self.encode(table)))

    def test_duplicate_sources_and_keys(self):
        item = {'source': 'A', 'translations': {'en': 'A'}}
        self.assertTrue(self.errors(self.encode({'version': 1, 'items': [item, item]})))
        raw = b'{"version":1,"version":1,"items":[]}'
        self.assertTrue(self.errors(base64.b64encode(raw).decode()))


if __name__ == '__main__':
    unittest.main()
