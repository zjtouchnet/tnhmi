import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hmi import validate_navigation_props, validate_single_combo_parallel_lists


class NavigationSemantics(unittest.TestCase):
    def test_single_combo_parallel_ids_warn_without_mutation(self):
        props = {'items': ['手动', '自动'], 'value': ['manual', 'auto'],
                 'multiSelect': False, 'extension': {'preserve': True}}
        original = copy.deepcopy(props)
        warnings = []
        validate_single_combo_parallel_lists(props, 'case.tui: mode', warnings)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(props, original)
        self.assertIn('case.tui: mode', warnings[0])

    def test_combo_ids_scalar_and_legacy_definitions_stay_allowed(self):
        for props in ({'items': [{'id': 'manual', 'name': '手动'}], 'value': 'manual'},
                      {'items': ['手动'], 'value': '手动'},
                      {'items': ['手动'], 'value': ['手动']},
                      {'items': ['手动'], 'value': ['manual'], 'multiSelect': True},
                      {'value': [{'id': 'manual', 'name': '手动'}]}):
            original = copy.deepcopy(props)
            warnings = []
            validate_single_combo_parallel_lists(props, 'case.tui: mode', warnings)
            self.assertEqual(warnings, [])
            self.assertEqual(props, original)

    def test_valid_dock(self):
        warnings = []
        validate_navigation_props('dock', {'buttons': [], 'dockMargins': {'left': 8}}, 'dock', warnings)
        self.assertEqual(warnings, [])

    def test_unconsumed_dock_fields_do_not_mutate(self):
        props = {'items': [{'id': 'alarm'}], 'dockMargins': 8, 'customExtension': True}
        original = copy.deepcopy(props)
        warnings = []
        validate_navigation_props('dock', props, 'dock', warnings)
        self.assertEqual(props, original)
        self.assertEqual(len(warnings), 2)
        self.assertIn('props.buttons', warnings[0])
        self.assertIn('fallback', warnings[1])

    def test_tree_recursive_aliases_and_correct_key(self):
        warnings = []
        validate_navigation_props('tree', {'nodes': [{'id': 'root', 'isforder': True,
            'children': [{'id': 'leaf', 'isfolder': False}]}]}, 'tree', warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("'leaf'", warnings[0])
        self.assertIn('isforder', warnings[0])

    def test_unknown_extensions_and_empty_placeholders_are_allowed(self):
        warnings = []
        validate_navigation_props('tree', {'nodes': [], 'extension': {'isFolder': 1}}, 'tree', warnings)
        validate_navigation_props('toolbar', {'items': ['Home']}, 'toolbar', warnings)
        self.assertEqual(warnings, [])


if __name__ == '__main__':
    unittest.main()
