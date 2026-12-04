"""A demonstrated static input warning, not native keyboard/runtime acceptance."""
import copy
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hmi


class EditFractionalInitialValueTest(unittest.TestCase):
    def check(self, props, **state):
        widget = {"props": props, **state}
        original = copy.deepcopy(widget)
        warnings = []
        hmi.validate_edit_fractional_initial_value(widget, "air/ac_set_edit", warnings)
        self.assertEqual(widget, original)
        return warnings

    def test_explicit_integer_rejects_decimal_even_with_nested_real_or_text_content(self):
        for token in ("uint16", "int32", "bcd16", "bool"):
            warnings = self.check({"dataFormat": token, "contentType": "text", "value": "0.72",
                                   "formatConfig": {"dataFormat": "real32", "precision": 2}})
            self.assertEqual(len(warnings), 1)
            self.assertIn("air/ac_set_edit", warnings[0])
            self.assertIn("keyboard validation rejects", warnings[0])

    def test_initial_fallback_uses_value_then_text_then_default_and_keeps_zero(self):
        self.assertEqual(self.check({"dataFormat": "uint16", "value": 0, "text": "0.72"}), [])
        self.assertEqual(len(self.check({"dataFormat": "uint16", "value": "", "text": "0.72"})), 1)
        self.assertEqual(len(self.check({"dataFormat": "uint16", "defaultValue": 0.72})), 1)
        self.assertEqual(self.check({"dataFormat": "uint16", "value": "1.0"}), [])

    def test_explicit_formats_are_not_guessed_from_binding_or_display(self):
        for props in ({"dataFormat": "real32", "decimalPlaces": 2, "value": "0.72"},
                      {"dataFormat": "string", "value": "0.72"},
                      {"dataFormat": "", "value": "0.72"},
                      {"value": "0.72", "readDevice": {"type": "UINT16"}},
                      {"dataFormat": "uint16", "value": "pending"},
                      {"dataFormat": "uint16", "value": "NaN"},
                      {"dataFormat": "uint16", "value": True}):
            self.assertEqual(self.check(props), [])

    def test_non_numeric_or_non_editable_routes_are_not_flagged(self):
        base = {"dataFormat": "uint16", "value": "0.72"}
        for extra in ({"readOnly": True}, {"multiline": True}, {"inputMode": "password"},
                      {"contentType": "file"}, {"contentType": "directory"}):
            self.assertEqual(self.check({**base, **extra}), [])
        self.assertEqual(self.check(base, readOnly=True), [])


if __name__ == "__main__":
    unittest.main()
