"""Regression tests for preserving QVariant types across native JSON export."""
import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parent / "refresh_catalogs.py"
SPEC = importlib.util.spec_from_file_location("refresh_catalogs_native_types", SCRIPT)
REFRESH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REFRESH)


def field_map(data):
    return {tuple(field["pathComponents"]): field
            for field in REFRESH.default_property_fields(data)}


class NativeDefaultTypesTest(unittest.TestCase):
    def test_pipe_scale_is_fractional_but_direction_is_integral(self):
        fields = field_map({"requestedType": "pipe", "defaultProperties": {
            "pipe.flow_particle_size_scale": 1, "pipe.flow_direction": 1}})
        self.assertEqual(fields["props", "pipe.flow_particle_size_scale"]["type"], "number")
        self.assertEqual(fields["props", "pipe.flow_direction"]["type"], "integer")

    def test_native_type_beats_json_integer_lexeme_and_preserves_strings(self):
        data = {
            "requestedType": "sample",
            "defaultProperties": {
                "gain": 5,
                "count": 5,
                "enabled": True,
                "stringFlag": "1",
                "empty": [],
                "dotted.key": 5,
            },
            "defaultPropertyTypes": [
                {"pathComponents": ["props"], "type": "object", "qtType": "QVariantMap"},
                {"pathComponents": ["props", "gain"], "type": "number", "qtType": "double"},
                {"pathComponents": ["props", "count"], "type": "integer", "qtType": "int"},
                {"pathComponents": ["props", "enabled"], "type": "boolean", "qtType": "bool"},
                {"pathComponents": ["props", "stringFlag"], "type": "string", "qtType": "QString"},
                {"pathComponents": ["props", "empty"], "type": "array", "qtType": "QVariantList"},
                {"pathComponents": ["props", "dotted.key"], "type": "number", "qtType": "double"},
            ],
        }
        fields = field_map(data)
        self.assertEqual(fields[("props", "gain")]["type"], "number")
        self.assertEqual(fields[("props", "gain")]["qtType"], "double")
        self.assertEqual(fields[("props", "count")]["type"], "integer")
        self.assertEqual(fields[("props", "enabled")]["type"], "boolean")
        self.assertEqual(fields[("props", "stringFlag")]["type"], "string")
        self.assertEqual(fields[("props", "dotted.key")]["type"], "number")
        self.assertEqual(fields[("props", "empty")]["type"], "array")
        self.assertFalse(any(path[:2] == ("props", "empty") and len(path) > 2
                             for path in fields))

    def test_api_widening_keeps_linear_gauge_and_numeric_indicator_contracts(self):
        linear_fields = []
        defaults = {key: value for key, value in (
            ("minValue", 0), ("maxValue", 2), ("value", 1), ("step", 5),
            ("majorTickStep", 10), ("scaleOffsetFromFrame", 0))}
        linear_types = [{"pathComponents": ["props", key], "type": "integer", "qtType": "int"}
                        for key in defaults]
        linear_fields.extend(REFRESH.default_property_fields({
            "requestedType": "linear-gauge",
            "defaultProperties": defaults,
            "defaultPropertyTypes": linear_types,
        }))
        by_path = {tuple(field["pathComponents"]): field for field in linear_fields}
        for key in defaults:
            field = by_path[("props", key)]
            self.assertEqual(field["type"], "number", key)
            self.assertIn("configureLinearGauge", field["typeEvidence"])
            self.assertEqual(field["qtType"], "int")

        numeric = field_map({
            "requestedType": "numeric-indicator",
            "defaultProperties": {"value": 5},
            "defaultPropertyTypes": [
                {"pathComponents": ["props", "value"], "type": "integer", "qtType": "int"},
            ],
        })[("props", "value")]
        self.assertEqual(numeric["type"], "number")
        self.assertIn("doubleProp", numeric["typeEvidence"])

    def test_container_phase_accepts_fractional_presets_without_widening_other_fields(self):
        controls = SCRIPT.parents[2] / "catalogs/controls"
        native = REFRESH.load(controls / "authoritative/container.json")
        phase = field_map(native)[("props", "phase")]
        packaged = REFRESH.load(controls / "fields/container.json")["fields"]
        self.assertEqual(phase, next(f for f in packaged if f["pathComponents"] == ["props", "phase"]))
        self.assertEqual((phase["type"], phase["default"], phase["qtType"]), ("number", 0, "qlonglong"))
        self.assertEqual(field_map(dict(native, requestedType="other"))[("props", "phase")]["type"], "integer")

        spec = importlib.util.spec_from_file_location("phase_hmi", SCRIPT.parents[1] / "hmi.py")
        hmi = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hmi)
        for value in (0, 0.0, 0.25, 1.0):
            self.assertTrue(hmi.matches_catalog_type(value, phase["type"]))
        for invalid in (False, "0.25", None, float("inf")):
            self.assertFalse(hmi.matches_catalog_type(invalid, phase["type"]))

    def test_older_snapshots_keep_lexical_fallback(self):
        fields = field_map({
            "requestedType": "legacy",
            "defaultProperties": {"integer": 5, "fraction": 0.5, "flag": False},
        })
        self.assertEqual(fields[("props", "integer")]["type"], "integer")
        self.assertEqual(fields[("props", "fraction")]["type"], "number")
        self.assertEqual(fields[("props", "flag")]["type"], "boolean")


if __name__ == "__main__":
    unittest.main(verbosity=2)
