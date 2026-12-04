"""Read-only checker regression from actual wizard capability snapshots; no model, TN or communication calls."""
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
    parser.add_argument("--first-model-write", type=Path)
    parser.add_argument("--final-model-file", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refusing existing regression report")
    spec = importlib.util.spec_from_file_location("station_checker_under_test", args.skill / "scripts/hmi.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    capability_file = args.skill / "catalogs/devices/wizard-initial.json"
    capability = read(capability_file)
    assert capability["status"] == "PASS" and capability["kind"] == "tn-hmi-device-wizard-initial-capabilities"
    records, focused, failures = [], [], []
    with tempfile.TemporaryDirectory(prefix="hmi-station-precedence-") as temp:
        project = Path(temp) / "project"
        shutil.copytree(args.skill / "assets/starter", project)
        device_file = project / "device/1001.json"
        manifest = project / "project.tnp"
        starter_hashes = {p.relative_to(project).as_posix(): digest(p) for p in project.rglob("*") if p.is_file()}

        def check_bytes(data):
            device_file.write_bytes(data)
            before = digest(device_file)
            result = checker.check(manifest)
            assert digest(device_file) == before, "checker modified source"
            return result, before

        def check_object(device):
            return check_bytes(json.dumps(device, ensure_ascii=False, indent=2).encode("utf-8"))

        for profile in capability["profiles"]:
            device = deepcopy(profile["deviceDefaults"])
            # Only test-owned business identity and an explicit safe disabled state
            # are added; all native configuration fields remain untouched.
            device.update(deviceId="1001", displayName="Wizard fixture", deviceCode="TEST_ONLY",
                          location={"locationId": "fixture", "displayName": "Fixture", "locationCode": "FIXTURE"},
                          enabled=False, featureFlags=0)
            result, input_hash = check_object(device)
            records.append({"driverId": profile["driverId"], "model": profile["modelCode"], "protocol": profile["protocol"],
                            "success": result["success"], "errors": result["errors"], "warnings": result["warnings"],
                            "deviceInputSha256": input_hash})
        abb_profile = next(p for p in capability["profiles"] if p["driverId"] == "abb_ac500_modbus_tcp" and p["modelCode"] == "AC500")
        abb = deepcopy(abb_profile["deviceDefaults"])
        abb.update(deviceId="1001", displayName="ABB fixture", deviceCode="ABB_TEST",
                   location={"locationId": "fixture", "displayName": "Fixture", "locationCode": "FIXTURE"},
                   enabled=False, featureFlags=0)
        result, _ = check_object(abb)
        ok = result["success"] and any("station_parameter_precedence" in w for w in result["warnings"])
        focused.append({"case": "native_station0_driver_parameter1_is_nonfatal", "passed": ok, "result": result})
        if not ok: failures.append(focused[-1])
        equal = deepcopy(abb)
        equal["connection"]["stationNumber"] = 1
        result, _ = check_object(equal)
        ok = result["success"] and not any("station_parameter_precedence" in w for w in result["warnings"])
        focused.append({"case": "equal_values_no_false_station_warning", "passed": ok, "result": result})
        if not ok: failures.append(focused[-1])
        bad_port = deepcopy(abb)
        bad_port["driverProperties"]["extProperties"]["tcp_port"] = "1502"
        result, _ = check_object(bad_port)
        ok = not result["success"] and any("connection.port and extProperties.tcp_port must match" in e for e in result["errors"])
        focused.append({"case": "tcp_alias_mismatch_still_fatal", "passed": ok, "result": result})
        if not ok: failures.append(focused[-1])
        bad_type = deepcopy(abb)
        bad_type["connection"]["port"] = "502"
        result, _ = check_object(bad_type)
        ok = not result["success"] and any("TCP port must be an integer" in e for e in result["errors"])
        focused.append({"case": "tcp_port_type_still_fatal", "passed": ok, "result": result})
        if not ok: failures.append(focused[-1])
        for label, path in (("actual_first_model_write", args.first_model_write), ("actual_final_model_file", args.final_model_file)):
            if path is not None:
                original_hash = digest(path)
                result, copied_hash = check_bytes(path.read_bytes())
                ok = result["success"] and original_hash == copied_hash and digest(path) == original_hash
                if label == "actual_first_model_write":
                    ok = ok and any("station_parameter_precedence" in w for w in result["warnings"])
                focused.append({"case": label, "passed": ok, "sourceSha256": original_hash, "sourceUnmodified": digest(path) == original_hash, "result": result})
                if not ok: failures.append(focused[-1])
        assert all(digest(project / name) == expected for name, expected in starter_hashes.items())
    native_nonpassing = [r for r in records if not r["success"]]
    # Other catalog/checker contradictions are reported, not normalized away or
    # silently accepted to make all 360 cases green.
    report = {"focusedRegressionPassed": not failures, "focused": focused, "focusedFailures": failures,
              "wizardProfiles": len(records), "wizardSourceChecksPassed": len(records) - len(native_nonpassing),
              "wizardSourceChecksNotPassing": native_nonpassing, "wizardChecks": records,
              "nativeCapabilitySha256": digest(capability_file), "checkerSha256": digest(args.skill / "scripts/hmi.py"),
              "allInputNativeConfigurationFieldsPreserved": True, "modelRequestOrCommunicationExecuted": False,
              "scope": "Tool/source regression only; profile failures remain visible and are not model or communication results"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("wizardChecks", "focused")}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
