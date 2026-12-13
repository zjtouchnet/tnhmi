"""Exercise actual designer-compatible .tnp data without starting an HMI or writing files."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import hmi
from project_parameters import validate_parameters

PUMP = SCRIPTS.parent / "assets/examples/pump-station-business/project.tnp"


class ParameterChecks(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(PUMP.read_text(encoding="utf-8-sig"))
        self.recipe = self.doc["recipes"][0]
        self.record = self.recipe["records"][0]
        self.target = self.recipe["plcTargets"][0]
        self.loop = self.doc["pidLoops"][0]

    def errors(self):
        errors = []
        validate_parameters(self.doc, {"0": {}}, errors)
        return "\n".join(errors)

    def test_staged_check_keeps_original_example(self):
        original = PUMP.read_bytes()
        result = hmi.check(PUMP)
        self.assertTrue(result["success"], result["errors"])
        self.record["values"]["batchSetpoint"] = 65536
        self.loop["cycleMs"] = 99
        result = hmi.check(PUMP, staged={PUMP: json.dumps(self.doc).encode()})
        self.assertFalse(result["success"])
        errors = "\n".join(result["errors"])
        self.assertIn("recipes[0].records[0].values.batchSetpoint", errors)
        self.assertIn("pidLoops[0].cycleMs", errors)
        self.assertEqual(PUMP.read_bytes(), original)

    def test_recipe_declarations_and_selection(self):
        self.doc["recipes"].append(dict(self.recipe, recipeId=" BATCH_RECIPE "))
        self.recipe["parameters"].append(dict(self.recipe["parameters"][0], fieldName="BATCHSETPOINT"))
        self.recipe["records"].append(dict(self.record, recordName="another"))
        errors = self.errors()
        for name in ("duplicate recipeId", "duplicate fieldName", "records[1].selected"):
            self.assertIn(name, errors)

    def test_record_values_use_exact_keys_and_objects(self):
        for wrong in ('{"batchSetpoint":50}', {"BatchSetpoint": 50}, {"renamed": 50}):
            self.record["values"] = wrong
            self.assertIn("records[0].values", self.errors())
        for allowed in ({}, {"batchSetpoint": ""}, {"batchSetpoint": 0}):
            self.record["values"] = allowed
            self.assertEqual(self.errors(), "")

    def test_recipe_scalar_boundaries(self):
        for kind, good, bad in (
            ("BOOL", [True, False, 0, 1, "tRuE"], ["yes", 2, None]),
            ("UINT16", [0, 65535, "65535"], [-1, 65536, True, 1.5, "1.0"]),
            ("INT64", [str(-2**63), 2**53-1], [str(-2**63-1), 2**53]),
            ("UINT64", [str(2**64-1)], [str(2**64), 2**53, "-1"]),
            ("BCD16", ["9999"], ["10000"]),
            ("HEX16", ["0xffff", 65535], ["0x10000", 65536]),
            ("BIN16", ["0b01", "1"*16], ["2", "0"*17]),
            ("FLOAT", [0, "-1.0e-3"], ["NaN", "1e40", False]),
            ("REAL64", ["1e40"], ["1e320"]),
            ("STRING", ["a"], [1, ["a"]]),
        ):
            self.recipe["parameters"][0]["dataType"] = kind
            for valid, value in [(True, v) for v in good] + [(False, v) for v in bad]:
                with self.subTest(kind=kind, value=value):
                    self.record["values"]["batchSetpoint"] = value
                    if valid:
                        self.assertEqual(self.errors(), "")
                    else:
                        self.assertIn("values.batchSetpoint", self.errors())

    def test_target_references_width_and_timing(self):
        self.recipe["parameters"][0].update(displayWidth=0, decimalPlaces=-1)
        self.target.update(deviceId="missing", timeoutSeconds=0, addressUnitBytes=0)
        self.target["mappings"][0].update(fieldName="renamed", dataLength=-1)
        self.target["mappings"].append(dict(self.target["mappings"][1]))
        errors = self.errors()
        for name in ("displayWidth", "decimalPlaces", "missing device", "timeoutSeconds", "addressUnitBytes",
                     "mappings[0].fieldName", "mappings[0].dataLength", "mappings[2].fieldName"):
            self.assertIn(name, errors)

    def test_disabled_loop_still_checks_configuration(self):
        self.loop.update(pv={}, out={}, cycleMs=60001, kp=-1, pvTimeoutMs=99, outMin=100, sp={"source": "device"})
        self.loop["mode"]["enabled"] = True
        errors = self.errors()
        for name in ("pv.deviceId", "out.address", "cycleMs", "kp", "pvTimeoutMs", "outMin", "sp.address", "mode.address"):
            self.assertIn("pidLoops[0]." + name, errors)

    def test_enabled_writers_only_and_local_bit_overlap(self):
        self.loop["enabled"] = True
        second = deepcopy(self.loop)
        second.update(id="other", name="Other", enabled=False)
        self.doc["pidLoops"].append(second)
        self.assertEqual(self.errors(), "")
        second["enabled"] = True
        self.assertIn("conflict with pidLoops[0].out", self.errors())
        # The FLOAT at LW22 reaches LW23, but not LW24.
        second["out"].update(deviceId="Local HMI", segment="LW_BIT", address="23.5", type="BOOL")
        self.assertIn("pidLoops[1].out", self.errors())
        second["out"]["address"] = "24.0"
        self.assertEqual(self.errors(), "")

    def test_status_conflict_and_modbus_register_width(self):
        self.loop["enabled"] = True
        self.loop["out"].update(deviceId="Ext", segment="4x", address="4X100", type="DOUBLE")
        status = dict(self.loop["out"], deviceId="ext", address="103", type="UINT16")
        self.loop["statusOutput"].update(enabled=True, address=status)
        self.assertIn("statusOutput.address: PID write address conflict", self.errors())
        for device, address in (("ext", "104"), ("ext2", "103")):
            status.update(deviceId=device, address=address)
            self.assertEqual(self.errors(), "")

    def test_malformed_nested_sections_return_indexed_errors(self):
        self.doc["pidLoops"].append(None)
        self.recipe["plcTargets"] = {}
        self.recipe["records"] = [[]]
        errors = self.errors()
        for name in ("pidLoops[1]", "recipes[0].plcTargets", "recipes[0].records[0]"):
            self.assertIn(name, errors)


if __name__ == "__main__":
    unittest.main()
