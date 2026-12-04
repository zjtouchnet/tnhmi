"""Offline regression tests for the generic Modbus TCP address-start check."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("hmi_modbus_tcp_address_check", SKILL / "scripts/hmi.py")
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)
PROFILES = json.loads((SKILL / "catalogs/devices/wizard-initial.json").read_text(encoding="utf-8"))["profiles"]


class GenericModbusTcpAddressCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hmi-modbus-address-check-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        shutil.copytree(SKILL / "assets/starter", self.project)
        self.device_file = self.project / "device/1001.json"

    @staticmethod
    def fixture(driver_id="modbus_tcp", model="Modbus TCP", address="0", address_base="0"):
        profile = next(item for item in PROFILES
                       if item["driverId"] == driver_id and item["modelCode"] == model)
        device = deepcopy(profile["deviceDefaults"])
        device.update(deviceId="1001", displayName="Address fixture", deviceCode="ADDRESS_TEST",
                      enabled=False, featureFlags=0,
                      location={"locationId": "fixture", "displayName": "Fixture", "locationCode": "FIXTURE"})
        device["connection"]["port"] = 502
        device["connection"]["ipAddress"] = "127.0.0.1"
        ext = device["driverProperties"]["extProperties"]
        if address_base is not _MISSING:
            ext["address_base"] = address_base
        else:
            ext.pop("address_base", None)
        device["points"] = [{
            "pointId": "900001",
            "name": "ProbeRegister",
            "displayName": "ProbeRegister",
            "description": "offline address-check fixture",
            "segment": "4x",
            "address": address,
            "dataType": "UINT16",
            "length": 1,
            "accessMode": "read",
        }]
        return device

    def check_device(self, device):
        encoded = json.dumps(device, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.device_file.write_bytes(encoded)
        result = CHECKER.check(self.project / "project.tnp")
        self.assertEqual(self.device_file.read_bytes(), encoded, "offline check must not rewrite the source")
        return result

    def assert_valid(self, device):
        result = self.check_device(device)
        self.assertTrue(result["success"], result["errors"])

    def assert_invalid(self, device, message):
        result = self.check_device(device)
        self.assertFalse(result["success"], result["errors"])
        self.assertTrue(any(message in error for error in result["errors"]), result["errors"])

    def test_generic_base_one_rejects_the_previous_failed_address(self):
        self.assert_invalid(self.fixture(address="1", address_base="1"),
                            "manual range for address_base=1")

    def test_generic_base_one_accepts_the_new_manual_first_register(self):
        self.assert_valid(self.fixture(address="40001", address_base="1"))

    def test_generic_base_zero_pdu_boundaries(self):
        for address in ("0", "65535"):
            with self.subTest(address=address):
                self.assert_valid(self.fixture(address=address, address_base="0"))
        self.assert_invalid(self.fixture(address="65536", address_base="0"),
                            "PDU offset range 0..65535")

    def test_generic_base_one_manual_bounds_and_five_digit_parser_limit(self):
        for address in ("40001", "99999"):
            with self.subTest(address=address):
                self.assert_valid(self.fixture(address=address, address_base="1"))
        self.assert_invalid(self.fixture(address="40000", address_base="1"),
                            "manual range for address_base=1")
        self.assert_invalid(self.fixture(address="100000", address_base="1"),
                            "1-5 digit ASCII decimal")

    def test_missing_base_uses_selected_metadata_default(self):
        capability = CHECKER.device_capability("modbus_tcp", "Modbus TCP", "Ethernet")
        self.assertEqual(capability["defaults"]["address_base"], "0")
        device = self.fixture(address="1", address_base=_MISSING)
        self.assertNotIn("address_base", device["driverProperties"]["extProperties"])
        self.assert_valid(device)

    def test_integral_numeric_and_text_bases_are_accepted_without_retyping(self):
        cases = ((0, "0"), (0.0, "0"), (" 0 ", "0"),
                 (1, "40001"), (1.0, "40001"), ("+1", "40001"),
                 (" 1 ", "40001"))
        for base, address in cases:
            with self.subTest(base=repr(base)):
                self.assert_valid(self.fixture(address=address, address_base=base))

    def test_outer_address_whitespace_is_accepted_but_not_normalized(self):
        self.assert_valid(self.fixture(address=" \t40001\r\n", address_base="1"))

    def test_malformed_generic_addresses_are_rejected(self):
        for address in ("40 001", "+40001", "0x9C41", "40001.0", "123456"):
            with self.subTest(address=address):
                self.assert_invalid(self.fixture(address=address, address_base="1"),
                                    "1-5 digit ASCII decimal")
        self.assert_invalid(self.fixture(address=40001, address_base="1"),
                            "address must be a nonempty string")

    def test_invalid_address_base_is_not_coerced(self):
        for base in (True, 2, 1.5, "2", None):
            with self.subTest(base=repr(base)):
                self.assert_invalid(self.fixture(address="40001", address_base=base),
                                    "address_base must resolve to 0 or 1")

    def test_vendor_specific_base_one_addresses_are_not_given_generic_rules(self):
        for driver_id, model in (("abb_ac500_modbus_tcp", "AC500"),
                                 ("schneider_modbus_tcp", "M340")):
            with self.subTest(driver=driver_id, model=model):
                self.assert_valid(self.fixture(driver_id, model, address="1", address_base="1"))


class _Missing:
    pass


_MISSING = _Missing()


if __name__ == "__main__":
    unittest.main(verbosity=2)
