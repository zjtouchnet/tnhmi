"""Offline checks plus comparison against a separately executed native verification.

This maintainer test may read a verification report. Consumer helpers and the
capability exporter never read this file or receive its path.
"""
import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re
import shutil
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, required=True)
    parser.add_argument("--native-verification", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refusing to overwrite test evidence")
    spec = importlib.util.spec_from_file_location("tested_device_defaults", args.skill / "scripts/device_defaults.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    native = helper.read_json(args.native_verification)
    capability = helper.read_json(args.skill / helper.CAPABILITY)
    assert native["status"] == "PASS" and native["allProfilesRequested"]
    assert native["cacheSha256"] == capability["cacheSha256"]
    assert native["executableSha256"] == capability["executableSha256"]
    assert native["sourceSha256"] == capability["sourceSha256"]
    assert len(native["cases"]) == len(capability["profiles"])
    records, failures = [], []

    def equal_typed(left, right):
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            return left.keys() == right.keys() and all(equal_typed(left[k], right[k]) for k in left)
        if isinstance(left, list):
            return len(left) == len(right) and all(equal_typed(a, b) for a, b in zip(left, right))
        return left == right

    sensitive_pattern = re.compile(r"password|passwd|secret|token|api[_-]?key|credential", re.I)
    driver_index = helper.read_json(args.skill / "catalogs/devices/index.json")
    driver_files = {row["driverId"]: row["file"] for row in driver_index["drivers"]}

    def check_sensitive_projection(projection):
        ext = projection["deviceDefaults"]["driverProperties"]["extProperties"]
        expected = sorted(k for k, v in ext.items()
                          if sensitive_pattern.search(k) and v is not None and v != "")
        entries = projection["sensitiveDefaultFields"]
        assert sorted(item["fieldName"] for item in entries) == expected
        readiness = projection["readiness"]
        assert readiness["requiresSensitiveDefaultReview"] is bool(expected)
        if expected:
            assert readiness["requiresSemanticConfirmation"]
        for item in entries:
            assert item["path"] == "driverProperties.extProperties." + item["fieldName"]
            assert item["origin"] in ("selectedInterfaceDefault", "globalParameterDefault",
                                       "nativeWizardInitialValue", "metadataProjectionValue")
            assert item["sourceMetadataFile"] == "catalogs/devices/" + driver_files[
                projection["selection"]["driverId"]]
            assert item["sourceMetadataSha256"] == projection["identity"]["metadataSha256"]
            assert helper.digest(args.skill / item["sourceMetadataFile"]) == item["sourceMetadataSha256"]
            assert item["nonEmptyDefault"] is True and item["userProvided"] is False
            assert item["requiresOperatorReviewBeforeCommunication"] is True
            assert not any(key.casefold() in ("value", "default", "rawvalue", "secretvalue")
                           for key in item)
            assert item["path"] not in readiness["requiresUserValues"]
            expected_warning = ("metadata_default_not_user_credential"
                                if item["origin"] in ("selectedInterfaceDefault", "globalParameterDefault")
                                else "native_initial_not_user_credential")
            assert any(w.get("code") == expected_warning and w.get("path") == item["path"]
                       and w.get("sourceMetadataSha256") == item["sourceMetadataSha256"]
                       and "value" not in w and "default" not in w for w in projection["warnings"])
        return [item["path"] for item in entries]

    for case in native["cases"]:
        identity = (case["driverId"], case["model"], "Ethernet" if case["protocol"] == "tcp" else "COM")
        row = {"driverId": identity[0], "model": identity[1], "interface": identity[2]}
        try:
            expected = {k: v for k, v in case["device"].items() if k not in helper.BUSINESS_FIELDS}
            wizard = helper.create_defaults(args.skill, *identity, "wizardInitial")
            assert equal_typed(wizard["deviceDefaults"], expected), "wizard differs from separate native run"
            row["wizardInitialSensitivePaths"] = check_sensitive_projection(wizard)
            row["wizardInitialNeedsValues"] = wizard["readiness"]["requiresUserValues"]
            wizard_port = wizard["deviceDefaults"]["connection"]["port"]
            maximum_port = 65535 if case["protocol"] == "tcp" else 256
            if not 1 <= wizard_port <= maximum_port:
                assert "connection.port" in row["wizardInitialNeedsValues"]
                assert any(w["code"] == "wizard_port_requires_user_value" and w["value"] == wizard_port for w in wizard["warnings"])
            else:
                assert "connection.port" not in row["wizardInitialNeedsValues"]
            try:
                preset = helper.create_defaults(args.skill, *identity, "metadataPreset")
            except ValueError as error:
                numeric_keys = ("tcp_port",) if case["protocol"] == "tcp" else ("com_port", "baud_rate", "data_bits", "stop_bits")
                missing_numbers = [key for key in numeric_keys if key in case["selectedInterfaceDefaults"]
                                   and not re.fullmatch(r"[+-]?\d+", str(case["selectedInterfaceDefaults"][key]).strip())]
                if str(error) not in ["Invalid integer metadata: " + key for key in missing_numbers]:
                    raise
                records.append({**row, "status": "UNSUPPORTED_METADATA_PRESET", "wizardInitial": "PASS",
                                "metadataPreset": "REJECTED_WITHOUT_GUESSED_NUMBER", "reason": str(error),
                                "rawValues": {key: case["selectedInterfaceDefaults"][key] for key in missing_numbers}})
                continue
            draft = preset["deviceDefaults"]
            row["metadataPresetSensitivePaths"] = check_sensitive_projection(preset)
            assert not set(helper.BUSINESS_FIELDS) & set(draft)
            assert draft["driver"]["file"] == expected["driver"]["file"]
            assert all(type(v) is int for v in draft["limits"].values())
            ext = draft["driverProperties"]["extProperties"]
            assert type(ext["max_read"]) is int and type(ext["max_write"]) is int
            assert not set(helper.FIXED) & set(ext)
            assert all(type(v) is str for k, v in ext.items() if k not in ("max_read", "max_write"))
            raw_defaults = case["selectedInterfaceDefaults"]
            for observation in case["metadataToSavedObservations"]:
                if observation["metadataKind"] == "parameterDefault":
                    key = observation["metadataKey"]
                    if key.casefold() not in set(helper.FIXED) | {"model", "max_read", "max_write"}:
                        assert ext[key] == raw_defaults.get(key, observation["metadataValue"]), "metadata parameter precedence: " + key
                if observation["metadataKind"] == "selectedInterfaceLimit":
                    key = observation["savedPath"].split(".")[-1]
                    assert draft["limits"][key] == observation["metadataValue"]
            for key, value in raw_defaults.items():
                if "timeout" in key.casefold():
                    assert ext[key] == value
            undeclared = [o["metadataField"] for o in preset["transferLimitOrigins"] if not o["declared"]]
            for projection in (wizard, preset):
                for origin in projection["transferLimitOrigins"]:
                    if not origin["declared"]:
                        assert origin["kind"] == "nativeParserDefault" and origin["projectedValue"] == 0
                        assert "DevicePluginMetadata.cpp::parsePluginMetaDefinition" in origin["source"]
                        assert any(w["code"] == "transfer_limit_not_declared" and w["metadataField"] == origin["metadataField"]
                                   and w["declared"] is False for w in projection["warnings"])
            assert not preset["readiness"]["completeDevice"]
            assert not preset["readiness"]["runtimeOrCommunicationValidated"]
            if identity[0] == "siemens_s7_mpi_ppi":
                assert any(c["code"] == "protocol_key_semantic_collision" for c in preset["conflicts"])
            if identity[0] == "dlt_645" and identity[1] == "DL/T 645-2007":
                metadata_sections = helper._metadata(
                    args.skill / "catalogs/devices/dlt_645.meta.txt")
                password_parameters = [r for r in metadata_sections.get("params", [])
                                       if len(r) >= 3 and r[0].casefold() == "password"]
                password_interface_defaults = [r for r in metadata_sections.get("defaults", [])
                                               if len(r) >= 4 and r[0].casefold() == identity[1].casefold()
                                               and r[1].casefold() == identity[2].casefold()
                                               and r[2].casefold() == "password"]
                assert len(password_parameters) == 1
                assert len(password_interface_defaults) <= 1
                expected_password_origin = ("selectedInterfaceDefault" if password_interface_defaults
                                            else "globalParameterDefault")
                expected_password_default = (password_interface_defaults[0][3]
                                             if password_interface_defaults
                                             else password_parameters[0][2])
                for projection in (wizard, preset):
                    password_path = "driverProperties.extProperties.password"
                    password_entries = [item for item in projection["sensitiveDefaultFields"]
                                        if item["path"] == password_path]
                    assert len(password_entries) == 1
                    assert password_entries[0]["origin"] == expected_password_origin
                    assert projection["deviceDefaults"]["driverProperties"]["extProperties"]["password"] == expected_password_default
                    assert any(w.get("code") == "metadata_default_not_user_credential"
                               and w.get("path") == password_path for w in projection["warnings"])
            if case["protocol"] == "tcp" and not draft["connection"]["ipAddress"]:
                assert "connection.ipAddress" in preset["readiness"]["requiresUserValues"]
            if case["protocol"] == "com" and draft["connection"]["port"] == 0:
                assert "connection.port" in preset["readiness"]["requiresUserValues"]
            row.update(status="PASS", metadataPresetNeedsValues=preset["readiness"]["requiresUserValues"],
                       undeclaredTransferLimits=undeclared,
                       metadataPresetConflictCodes=[c["code"] for c in preset["conflicts"]])
        except Exception as error:
            row.update(status="FAIL", error=str(error))
            failures.append(row)
        records.append(row)

    negatives = []
    # Isolated metadata selection mutations exercise the exact projection branch.
    # No package, source metadata, native evidence or model project is rewritten.
    source_sections = helper._metadata(args.skill / "catalogs/devices/abb_ac500_modbus_tcp.meta.txt")
    for label, operation, warning_fields in (
            ("missing_both_limit_columns_warn", lambda row: row[:4], {"max_read", "max_write"}),
            ("missing_write_limit_column_warn", lambda row: row[:5], {"max_write"}),
            ("negative_read_limit_rejected", lambda row: row[:4] + ["-1", row[5]], None),
            ("negative_write_limit_rejected", lambda row: row[:5] + ["-1"], None),
            ("empty_read_limit_rejected", lambda row: row[:4] + ["", row[5]], None),
            ("empty_write_limit_rejected", lambda row: row[:5] + [""], None),
            ("nonnumeric_read_limit_rejected", lambda row: row[:4] + ["auto", row[5]], None),
            ("missing_limits_row_rejected", lambda row: None, None)):
        sections = deepcopy(source_sections)
        selected = next(i for i, row in enumerate(sections["model_segment_sets"]) if row[1:3] == ["AC500", "Ethernet"])
        replacement = operation(sections["model_segment_sets"][selected])
        if replacement is None:
            sections["model_segment_sets"].pop(selected)
        else:
            sections["model_segment_sets"][selected] = replacement
        try:
            selection = helper._selection(sections, "AC500", "Ethernet")
            origins = selection[-1]
            actual_fields = {o["metadataField"] for o in origins if not o["declared"]}
            passed = warning_fields is not None and actual_fields == warning_fields and all(
                o["kind"] == "nativeParserDefault" and o["projectedValue"] == 0
                and "DevicePluginMetadata.cpp::parsePluginMetaDefinition" in o["source"]
                for o in origins if not o["declared"])
            negatives.append({"case": label, "passed": passed, "behavior": "explicit_parser_default_origin", "origins": origins})
        except ValueError as error:
            passed = warning_fields is None
            negatives.append({"case": label, "passed": passed, "rejected": True, "reason": str(error)})
        if not passed:
            failures.append({"case": label, "error": "Limit declaration guard/origin contract failed"})
    def rejected(label, root, driver="abb_ac500_modbus_tcp", model="AC500", interface="Ethernet", mode="wizardInitial"):
        try:
            helper.create_defaults(root, driver, model, interface, mode)
        except (ValueError, KeyError, TypeError, OSError) as error:
            negatives.append({"case": label, "rejected": True, "reason": str(error)})
        else:
            negatives.append({"case": label, "rejected": False})
            failures.append({"case": label, "error": "Invalid input accepted"})

    for label, overrides in (("unknown_driver", {"driver": "missing"}),
                             ("unknown_model", {"model": "not-AC500"}),
                             ("wrong_interface", {"interface": "COM"}),
                             ("missing_selector", {"model": None}),
                             ("builtin_not_plugin", {"driver": "local_hmi"}),
                             ("unknown_mode", {"mode": "combined"})):
        rejected(label, args.skill, **overrides)

    with tempfile.TemporaryDirectory(prefix="hmi-device-default-negative-") as temp:
        root = Path(temp)
        shutil.copytree(args.skill / "catalogs/devices", root / "catalogs/devices")
        shutil.copy2(args.skill / "catalogs/package.json", root / "catalogs/package.json")
        def mutate(relative, action, reseal=False, rebind_capability=False):
            path = root / relative
            original = path.read_bytes()
            manifest_path = root / "catalogs/package.json"
            original_manifest = manifest_path.read_bytes()
            provenance_path = root / helper.PROVENANCE
            original_provenance = provenance_path.read_bytes()
            data = helper.read_json(path)
            action(data)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            if rebind_capability:
                provenance = helper.read_json(provenance_path)
                provenance["capabilitySha256"] = helper.digest(path)
                provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
            if reseal:
                manifest = helper.read_json(manifest_path)
                manifest["filesSha256"][relative] = helper.digest(path)
                manifest["filesSha256"][helper.PROVENANCE] = helper.digest(provenance_path)
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            return lambda: (path.write_bytes(original), provenance_path.write_bytes(original_provenance), manifest_path.write_bytes(original_manifest))
        restore = mutate(helper.CAPABILITY, lambda d: d.update(schemaVersion=999))
        rejected("tampered_file_hash", root)
        restore()
        restore = mutate("catalogs/devices/index.json", lambda d: next(x for x in d["drivers"] if x["driverId"] == "abb_ac500_modbus_tcp").pop("driverFile"), True)
        rejected("missing_binary_identity", root)
        restore()
        restore = mutate(helper.PROVENANCE, lambda d: d.update(cacheSha256="0" * 64), True)
        rejected("provenance_cache_drift", root)
        restore()
        restore = mutate(helper.CAPABILITY, lambda d: d["profiles"].append(deepcopy(next(x for x in d["profiles"] if x["driverId"] == "abb_ac500_modbus_tcp" and x["modelCode"] == "AC500"))), True, True)
        rejected("ambiguous_profile", root)
        restore()
        restore = mutate(helper.CAPABILITY, lambda d: next(x for x in d["profiles"] if x["driverId"] == "abb_ac500_modbus_tcp" and x["modelCode"] == "AC500")["deviceDefaults"]["driverProperties"]["extProperties"].update(dev_addr=1), True, True)
        rejected("typed_parameter_corruption", root)
        restore()
        restore = mutate(helper.CAPABILITY, lambda d: next(x for x in d["profiles"] if x["driverId"] == "abb_ac500_modbus_tcp" and x["modelCode"] == "AC500")["deviceDefaults"].update(enabled=True), True, True)
        rejected("business_decision_leakage", root)
        restore()

    report = {"success": not failures, "level": "offline-helper-plus-separate-native-component-comparison",
              "profiles": len(records), "cases": records, "negativeChecks": negatives, "failures": failures,
              "wizardInitialPassed": sum(r["status"] in ("PASS", "UNSUPPORTED_METADATA_PRESET") for r in records),
              "metadataPresetAvailable": sum(r["status"] == "PASS" for r in records),
              "metadataPresetUnsupported": [r for r in records if r["status"] == "UNSUPPORTED_METADATA_PRESET"],
              "realProfilesWithUndeclaredTransferLimits": [r for r in records if r.get("undeclaredTransferLimits")],
              "wizardInitialNeedsPortValue": [r for r in records if "connection.port" in r.get("wizardInitialNeedsValues", [])],
              "nativeVerificationSha256": helper.digest(args.native_verification),
              "nativeCapabilitySha256": helper.digest(args.skill / helper.CAPABILITY),
              "modelOrCommunicationTestExecuted": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"success": not failures, "profiles": len(records), "wizardInitialPassed": report["wizardInitialPassed"],
                      "metadataPresetAvailable": report["metadataPresetAvailable"], "metadataPresetUnsupported": report["metadataPresetUnsupported"],
                      "negativeChecks": len(negatives),
                      "failures": failures, "output": str(args.output)}, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
