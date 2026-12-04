"""Reject missing/cyclic hosted pages, not valid navigation round trips."""
import importlib.util
import copy
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'hmi.py'
spec = importlib.util.spec_from_file_location('hmi_hosted_graph', path)
hmi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hmi)


class HostedGraphTest(unittest.TestCase):
    def test_native_tab_rejects_non_array_without_changing_source(self):
        for value in ({'value': [{'id': 'details'}], 'Count': 1}, 'details', None, 1):
            definitions = {'home': [self.widget(props={'value': value, 'extension': {'keep': [1, True]}})],
                           'details': []}
            original = copy.deepcopy(definitions)
            errors, warnings = self.audit(definitions)
            self.assertEqual(len(errors), 1)
            self.assertIn('native page-entry array', errors[0])
            self.assertEqual(warnings, [])
            self.assertEqual(definitions, original)

    def test_native_tab_input_array_preserves_parameters_and_unknown_fields(self):
        definitions = {'home': [self.widget(props={'value': [
            {'id': 'details', 'name': '子页', 'params': [
                {'type': 'input', 'name': 'qa_token', 'value': 'QA_CHILD_PARAM_17'}],
             'futureEntry': {'keep': [1, True]}}], 'futureProp': {'keep': True}})], 'details': []}
        original = copy.deepcopy(definitions)
        errors, warnings = self.audit(definitions)
        self.assertEqual((errors, warnings), ([], []))
        self.assertEqual(definitions, original)

    def widget(self, kind='tab', props=None):
        return {'widgetId': 'host', 'widgetType': kind, 'props': props or {}}

    def audit(self, definitions):
        pages = {code: (code + '.tui', {'widgets': widgets}) for code, widgets in definitions.items()}
        errors, warnings = [], []
        hmi.validate_hosted_page_graph(pages, errors, warnings)
        return errors, warnings

    def test_valid_leaf_and_shared_template(self):
        errors, _ = self.audit({'home': [self.widget(props={'value': [{'id': 'DETAILS'}]})],
                               'details': [], 'list': [self.widget('ui_list', {'templateUiCode': 'details'})]})
        self.assertFalse(errors)

    def test_self_cycle(self):
        errors, _ = self.audit({'home': [self.widget(props={'value': [{'id': 'home'}]})]})
        self.assertIn('cycle', errors[0])

    def test_multi_page_cycle(self):
        errors, _ = self.audit({'a': [self.widget('list_view', {'templateUiCode': 'b'})],
                               'b': [self.widget('ui_list', {'titleTemplateUiCode': 'a'})]})
        self.assertIn('cycle', errors[0])

    def test_missing_target_and_hidden_stage(self):
        errors, warnings = self.audit({'home': [self.widget(props={'value': [{'id': 'missing'}, {'id': 'later', 'visible': False}]})]})
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(warnings), 1)

    def test_navigation_is_not_hosting(self):
        errors, _ = self.audit({'home': [self.widget('button', {'interactions': {'targetPageId': 'home'}})]})
        self.assertFalse(errors)

    def test_empty_placeholder_and_deep_acyclic_graph(self):
        pages = {str(i): [self.widget('ui_list', {'templateUiCode': str(i + 1)})] for i in range(1200)}
        pages['1200'] = [self.widget('tab', {'value': []})]
        errors, _ = self.audit(pages)
        self.assertFalse(errors)


if __name__ == '__main__':
    unittest.main()
