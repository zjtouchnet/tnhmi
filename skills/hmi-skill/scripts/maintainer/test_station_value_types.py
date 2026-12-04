"""Station numeric validity is independent from cross-layer equality; no TN/model/network calls."""
import argparse
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refusing to overwrite regression evidence")
    spec = importlib.util.spec_from_file_location("station_type_checker", args.skill / "scripts/hmi.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    profiles = json.loads((args.skill / "catalogs/devices/wizard-initial.json").read_text(encoding="utf-8"))["profiles"]
    def fixture(driver, model):
        device = deepcopy(next(p["deviceDefaults"] for p in profiles if p["driverId"] == driver and p["modelCode"] == model))
        device.update(deviceId="1001", displayName="Type fixture", deviceCode="TYPE_TEST", enabled=False, featureFlags=0,
                      location={"locationId": "fixture", "displayName": "Fixture", "locationCode": "FIXTURE"})
        return device
    records = []
    with tempfile.TemporaryDirectory(prefix="hmi-station-value-types-") as temp:
        root = Path(temp) / "project"
        shutil.copytree(args.skill / "assets/starter", root)
        file = root / "device/1001.json"
        def run(name, device, must_pass, warning=None):
            data = json.dumps(device, ensure_ascii=False, allow_nan=True).encode("utf-8")
            file.write_bytes(data)
            try:
                result = checker.check(root / "project.tnp")
            except ValueError as error:
                # The CLI also reports strict JSON parse failures as nonzero.
                result = {"success": False, "errors": [str(error)], "warnings": []}
            passed = result["success"] == must_pass and file.read_bytes() == data
            if warning is not None:
                passed &= any("station_parameter_precedence" in w for w in result["warnings"]) == warning
            records.append({"case": name, "passed": passed, "expectedCheckSuccess": must_pass,
                            "actualCheckSuccess": result["success"], "errors": result["errors"], "warnings": result["warnings"],
                            "sourceUnmodified": file.read_bytes() == data,
                            "inputSha256": hashlib.sha256(data).hexdigest()})
        for label, value in (("abc", "abc"), ("bool", True), ("null", None), ("fraction", 1.5), ("nan", float("nan"))):
            for layer in ("base", "declared-driver-parameter"):
                device = fixture("abb_ac500_modbus_tcp", "AC500")
                if layer == "base": device["connection"]["stationNumber"] = value
                else: device["driverProperties"]["extProperties"]["dev_addr"] = value
                run(layer + "_" + label + "_must_reject", device, False)
        for number, (base, parameter) in enumerate(((0, "1"), (" 0 ", "+1"), (0.0, 1.0), (-1, "2"))):
            device = fixture("abb_ac500_modbus_tcp", "AC500")
            device["connection"]["stationNumber"] = base
            device["driverProperties"]["extProperties"]["dev_addr"] = parameter
            run("legal_numeric_difference_" + str(number), device, True, True)
        for number, (base, parameter) in enumerate(((1, "1"), ("+1", 1.0))):
            device = fixture("abb_ac500_modbus_tcp", "AC500")
            device["connection"]["stationNumber"] = base
            device["driverProperties"]["extProperties"]["dev_addr"] = parameter
            run("legal_numeric_equivalence_" + str(number), device, True, False)
        for label, unknown in (("text", "vendor-specific"), ("typed-map", {"opaque": [1, "a"]})):
            device = fixture("ab_df1", "SLC 5/03")
            device["driverProperties"]["extProperties"]["dev_addr"] = unknown
            device["driverProperties"]["extProperties"]["vendor.custom"] = {"values": [1, False, "x"]}
            run("undeclared_dev_addr_" + label + "_preserved", device, True)
    failures = [r for r in records if not r["passed"]]
    report = {"success": not failures, "checks": len(records), "cases": records, "failures": failures,
              "checkerSha256": hashlib.sha256((args.skill / "scripts/hmi.py").read_bytes()).hexdigest(),
              "modelOrCommunicationExecuted": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"success": not failures, "checks": len(records), "failureCases": [r["case"] for r in failures],
                      "output": str(args.output)}, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
