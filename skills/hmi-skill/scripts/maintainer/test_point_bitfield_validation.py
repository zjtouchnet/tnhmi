"""Offline JSON regression tests for source point and binding bit-fields."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "hmi.py"
SPEC = importlib.util.spec_from_file_location("hmi_point_bitfield_validation", SCRIPT)
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)
SKILL = SCRIPT.parents[1]
REPO = SKILL.parents[1]
QA_CURRENT = REPO / "outputs" / "qa-current"


class PointBitfieldValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            prefix="hmi-bitfield-check-", dir=str(QA_CURRENT))
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.pages = self.project / "pages"
        self.devices = self.project / "device"
        self.pages.mkdir(parents=True)
        self.devices.mkdir()
        self.manifest = self.project / "project.tnp"
        self.device_file = self.devices / "local_hmi.json"
        self.page_file = self.pages / "home.tui"
        self.manifest_data = self.manifest_object()

    @staticmethod
    def point(length=1, data_type="UINT16", fields=None):
        point = {
            "pointId": "1001",
            "name": "BitFieldProbe",
            "displayName": "Bit field probe",
            "description": "offline checker fixture",
            "segment": "LW",
            "address": "120",
            "dataType": data_type,
            "length": length,
            "accessMode": "readWrite",
        }
        if fields is not None:
            point["fields"] = fields
        return point

    @staticmethod
    def page(widgets=None):
        return {
            "ui_code": "home",
            "pageWidth": 800,
            "pageHeight": 480,
            "widgets": widgets or [],
            "bindings": [],
        }

    @staticmethod
    def manifest_object():
        return {
            "schemaVersion": 1,
            "projectId": "BITFIELD_CHECK",
            "name": "Bit field checker",
            "displayName": "Bit field checker",
            "homePageId": "home",
            "build": {"target": "windows", "minimumRuntimeSchema": 1},
            "history": {"groups": []},
            "events": {"schemaVersion": 1, "customEventTypes": [], "customSubEventTypes": [],
                       "events": [], "settings": {"history": {}, "presentation": {}}},
            "recipes": [],
            "paths": {"pages": "pages", "devices": "device",
                      "buildOutput": "build/project.xdp"},
        }

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")

    def check(self, point, widgets=None):
        self.write_json(self.manifest, self.manifest_data)
        self.write_json(self.device_file, {
            "schemaVersion": 1,
            "deviceId": "0",
            "displayName": "Local HMI",
            "points": [point],
            "members": [],
        })
        self.write_json(self.page_file, self.page(widgets))
        originals = {path: path.read_bytes()
                     for path in (self.manifest, self.device_file, self.page_file)}
        result = CHECKER.check(self.manifest)
        for path, contents in originals.items():
            self.assertEqual(path.read_bytes(), contents,
                             "offline checking must not rewrite project source")
        self.assertIs(result["nativeValidationExecuted"], False)
        return result

    def assert_valid(self, point, widgets=None):
        result = self.check(point, widgets)
        self.assertTrue(result["success"], result["errors"])

    def assert_invalid(self, point, message, widgets=None):
        result = self.check(point, widgets)
        self.assertFalse(result["success"], result["errors"])
        self.assertTrue(any(message in error for error in result["errors"]),
                        result["errors"])

    def test_valid_point_bitfield_and_cross_layer_integer_strings(self):
        self.assert_valid(self.point(
            length=3, fields={"data_len": "3", "bit_start": "4"}))

    def test_point_data_len_must_match_top_level_length_when_present(self):
        self.assert_invalid(
            self.point(length=3, fields={"data_len": 2, "bit_start": -1}),
            "fields.data_len must match length")

    def test_runtime_width_boundaries(self):
        self.assert_valid(self.point(length=1, fields={"data_len": 1, "bit_start": 15}))
        self.assert_invalid(
            self.point(length=2, fields={"data_len": 2, "bit_start": 15}),
            "bit range exceeds the 16-bit UINT16 value")
        self.assert_invalid(
            self.point(length=1, fields={"data_len": 1, "bit_start": 16}),
            "bit range exceeds the 16-bit UINT16 value")

    def test_integer_width_table_matches_each_runtime_family(self):
        for data_type, type_bits in (("INT8", 8), ("UINT8", 8),
                                     ("INT16", 16), ("UINT16", 16),
                                     ("INT32", 32), ("UINT32", 32),
                                     ("INT64", 64), ("UINT64", 64)):
            with self.subTest(data_type=data_type):
                self.assert_valid(self.point(
                    length=1, data_type=data_type,
                    fields={"data_len": 1, "bit_start": type_bits - 1}))
                self.assert_invalid(
                    self.point(length=2, data_type=data_type,
                               fields={"data_len": 2, "bit_start": type_bits - 1}),
                    f"bit range exceeds the {type_bits}-bit {data_type} value")

    def test_unsupported_runtime_bitfield_types_are_rejected(self):
        for data_type in ("BOOL", "BCD32", "REAL32", "REAL64"):
            with self.subTest(data_type=data_type):
                self.assert_invalid(
                    self.point(length=1, data_type=data_type,
                               fields={"data_len": 1, "bit_start": 0}),
                    "nonnegative bit start requires a runtime integer type")

    def test_missing_start_and_minus_one_keep_ordinary_arrays(self):
        self.assert_valid(self.point(length=32, fields={"data_len": 32}))
        self.assert_valid(self.point(length=32,
                                     fields={"data_len": 32, "bit_start": -1}))
        self.assert_valid(self.point(length=3, fields={"bit_start": 4}))
        self.assert_valid(self.point(length=3,
                                     fields={"data_len": None, "bit_start": 4}))

    @staticmethod
    def read_binding(type_present=True, length=2, bit_start=15, enabled=True):
        binding = {"enabled": enabled, "deviceId": "0", "segment": "LW",
                   "address": "120", "length": length, "bitStart": bit_start}
        if type_present:
            binding["type"] = "UINT16"
        return {
            "widgetId": "bit_value",
            "widgetType": "lcd",
            "x": 10,
            "y": 10,
            "width": 200,
            "height": 60,
            "props": {"value": "0", "readDevice": binding,
                      "source": {"type": "UINT16", "length": length,
                                 "bitStart": bit_start}},
        }

    @staticmethod
    def write_action_target(length=2, bit_start=15):
        return {
            "widgetId": "write_bit_value",
            "widgetType": "button",
            "x": 10,
            "y": 90,
            "width": 200,
            "height": 48,
            "props": {
                "interactions": {
                    "schemaVersion": 2,
                    "events": [{
                        "id": "write-bit-field",
                        "enabled": True,
                        "trigger": {"type": "click", "parameters": {}},
                        "steps": [{
                            "id": "write-bit-field",
                            "actionType": "variable.write",
                            "parameters": {"target": {
                                "deviceId": "0", "segment": "LW", "address": "120",
                                "type": "UINT16", "length": length,
                                "bitStart": bit_start,
                            }},
                            "execution": {"onError": "stopEvent", "retryCount": 0,
                                          "retryDelayMs": 0},
                        }],
                    }],
                },
            },
        }

    def test_enabled_read_binding_uses_its_own_type_and_length(self):
        point = self.point(length=1, fields={"data_len": 1, "bit_start": -1})
        self.assert_invalid(point,
                            "bit range exceeds the 16-bit UINT16 value",
                            [self.read_binding(type_present=True, length=2, bit_start=15)])

    def test_typeless_binding_does_not_infer_type_from_sibling_source(self):
        point = self.point(length=1, fields={"data_len": 1, "bit_start": -1})
        result = self.check(
            point, [self.read_binding(type_present=False, length=2, bit_start=15)])
        self.assertFalse(any("bit range" in error or "runtime integer type" in error
                             for error in result["errors"]), result["errors"])

    def test_disabled_binding_does_not_activate_bitfield_range_check(self):
        point = self.point(length=1, fields={"data_len": 1, "bit_start": -1})
        self.assert_valid(point, [self.read_binding(type_present=True, length=2,
                                                   bit_start=15, enabled=False)])

    def test_variable_write_action_target_uses_runtime_width_guard(self):
        point = self.point(length=1, fields={"data_len": 1, "bit_start": -1})
        self.assert_invalid(
            point, "bit range exceeds the 16-bit UINT16 value",
            [self.write_action_target(length=2, bit_start=15)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
