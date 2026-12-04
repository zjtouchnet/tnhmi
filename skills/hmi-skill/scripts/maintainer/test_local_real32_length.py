"""Read-only JSON validation checks; these do not execute the native runtime."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
script = Path(__file__).resolve().parents[1] / "hmi.py"
spec = importlib.util.spec_from_file_location("local_real32_checker", script)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class LocalReal32LengthTests(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(os.environ["TN_HMI_TEST_TMP"]).resolve(strict=True)
        self.temp = tempfile.TemporaryDirectory(prefix="local-scalar-", dir=self.scratch)
        self.root = Path(self.temp.name)
        self.addCleanup(self.cleanup)
        (self.root / "pages").mkdir()
        (self.root / "device").mkdir()

    def cleanup(self):
        self.root.resolve().relative_to(self.scratch)
        self.assertFalse(self.root.is_symlink())
        self.assertFalse(any(p.is_symlink() for p in self.root.rglob("*")))
        self.temp.cleanup()

    def check(self, length, mirror, data_type="REAL32", device_id="0", segment="LW", bit=-1):
        manifest = dict(schemaVersion=1, projectId="LOCAL_SCALAR_CHECK", name="Scalar check",
                        displayName="Scalar check", homePageId="home",
                        build=dict(target="windows", minimumRuntimeSchema=1),
                        history=dict(groups=[]), events=dict(schemaVersion=1, events=[],
                        customEventTypes=[], customSubEventTypes=[], settings={}), recipes=[],
                        paths=dict(pages="pages", devices="device", buildOutput="build/project.xdp"))
        point = dict(pointId="1001", name="probe", segment=segment, address="200",
                     dataType=data_type, length=length, accessMode="readWrite",
                     fields=dict(data_len=mirror, bit_start=bit))
        device = dict(schemaVersion=1, deviceId=device_id, displayName="Probe", points=[point], members=[])
        if device_id != "0":
            device.update(driverId="modbus_tcp", driver=dict(name="modbus_tcp", code="modbus_tcp",
                          file="modbus_tcp.dll", companyName="Modbus"), interfaceId="modbus_tcp",
                          interface=dict(mode=2, code=3), enabled=False, featureFlags=0,
                          connection=dict(ipAddress="127.0.0.1", port=1502, stationNumber=0),
                          driverProperties=dict(extProperties=dict(model="Modbus TCP", protocol="tcp")))
        device_name = "local_hmi" if device_id == "0" else device_id
        docs = {"project.tnp": manifest, f"device/{device_name}.json": device,
                "pages/home.tui": dict(ui_code="home", pageWidth=800, pageHeight=480, widgets=[], bindings=[])}
        for name, data in docs.items():
            (self.root / name).write_text(json.dumps(data), encoding="utf8")
        before = {name: (self.root / name).read_bytes() for name in docs}
        result = checker.check(self.root / "project.tnp")
        self.assertFalse(result["nativeValidationExecuted"])
        for name, data in before.items():
            self.assertEqual(data, (self.root / name).read_bytes(), "Checker rewrote source")
        return result

    def test_scalar_one_keeps_two_word_type_without_warning(self):
        r = self.check(1, 1)
        self.assertTrue(r["success"], r["errors"])
        self.assertFalse(any("local_real32_scalar_length" in w for w in r["warnings"]))

    def test_equal_word_count_mirrors_warn_without_rewriting_legacy_file(self):
        r = self.check(2, 2)
        self.assertTrue(r["success"], r["errors"])
        self.assertEqual(sum("local_real32_scalar_length" in w for w in r["warnings"]), 1)

    def test_mismatch_explains_scalar_unit_instead_of_choosing_wrong_side(self):
        r = self.check(1, 2)
        self.assertFalse(r["success"])
        self.assertTrue(any("fields.data_len must match length" in e and
                            "both lengths are 1" in e for e in r["errors"]))

    def test_rw_has_same_local_scalar_scope(self):
        r = self.check(2, 2, segment="RW")
        self.assertTrue(any("local_real32_scalar_length" in w for w in r["warnings"]))

    def test_string_and_bitfield_lengths_are_not_forced_to_one(self):
        for args in [(20, 20, "STRING", "0", "LW", -1),
                     (8, 8, "UINT16", "0", "LW", 0)]:
            with self.subTest(args=args):
                r = self.check(*args)
                self.assertTrue(r["success"], r["errors"])
                self.assertFalse(any("local_real32_scalar_length" in w for w in r["warnings"]))

    def test_external_driver_length_is_not_forced_to_local_scalar_unit(self):
        r = self.check(2, 2, "REAL32", "1001", "4x", -1)
        self.assertTrue(r["success"], r["errors"])
        self.assertFalse(any("local_real32_scalar_length" in w for w in r["warnings"]))


if __name__ == "__main__":
    unittest.main()
