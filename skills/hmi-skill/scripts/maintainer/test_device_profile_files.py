"""Compare every generated profile mode with the typed source helper."""

import json
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from generate_device_profile_files import (
    PROTOCOL_INTERFACE,
    SKILL_ROOT,
    MODE_REJECTIONS,
    device_defaults,
    profile_filename,
    resolve_output,
)


def typed_equal(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(typed_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(typed_equal(a, b) for a, b in zip(left, right))
    return left == right


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-root", type=Path, default=SKILL_ROOT, help="Input hmi-skill root (defaults to this package)")
    parser.add_argument("--output", default="catalogs/devices/profiles", help="Generated files; relative paths resolve from --skill-root")
    args = parser.parse_args()
    skill_root = args.skill_root.resolve()
    output_root = resolve_output(args.output, skill_root)
    manifest_path = skill_root / "catalogs/package.json"
    source_manifest_sha256 = device_defaults.digest(manifest_path)
    catalog = device_defaults.read_json(skill_root / "catalogs/devices/index.json")
    capability = device_defaults.read_json(skill_root / device_defaults.CAPABILITY)
    manifest = device_defaults.read_json(manifest_path)
    expected = {
        (row["driverId"].casefold(), row["modelCode"].casefold(), row["protocol"]): row
        for row in capability["profiles"]
    }
    assert len(expected) == len(capability["profiles"]), "native profile identities must be unique"

    actual = set()
    profile_files = 0
    compared_modes = 0
    typed_equal_modes = 0
    unavailable_modes = []
    for driver in catalog["drivers"]:
        driver_id = driver["driverId"]
        index_path = output_root / driver_id / "index.json"
        assert index_path.is_file(), "missing per-driver index: " + driver_id
        index = device_defaults.read_json(index_path)
        assert index["schemaVersion"] == 1
        assert index["driverId"] == driver_id
        assert index["file"] == driver["file"]
        assert index["driverFile"] == driver["driverFile"]

        indexed = set()
        for row in index["profiles"]:
            protocol = row["transportProtocol"]
            identity = (driver_id.casefold(), row["modelCode"].casefold(), protocol)
            assert identity in expected, "index references a non-native profile: " + repr(identity)
            assert identity not in actual, "profile is indexed more than once: " + repr(identity)
            assert protocol in PROTOCOL_INTERFACE
            assert row["interfaceName"] == PROTOCOL_INTERFACE[protocol]
            expected_name = profile_filename(row["modelCode"], protocol)
            assert row["profileFile"] == expected_name, "profile filename is not deterministic"

            profile_path = index_path.parent / row["profileFile"]
            profile = device_defaults.read_json(profile_path)
            assert profile["schemaVersion"] == 1
            assert profile["driverId"] == driver_id
            assert profile["modelCode"] == row["modelCode"]
            assert profile["interfaceName"] == row["interfaceName"]
            assert profile["transportProtocol"] == protocol
            assert profile["file"] == driver["file"]
            assert profile["driverFile"] == driver["driverFile"]

            for mode in device_defaults.MODES:
                try:
                    expected_mode = device_defaults.create_defaults(
                        skill_root, driver_id, row["modelCode"], row["interfaceName"], mode
                    )
                except MODE_REJECTIONS as error:
                    expected_mode = {
                        "projectionUnavailable": True,
                        "errorType": type(error).__name__,
                        "errorMessage": str(error),
                    }
                    unavailable_modes.append(
                        {
                            "driverId": driver_id,
                            "modelCode": row["modelCode"],
                            "interfaceName": row["interfaceName"],
                            "mode": mode,
                            "errorType": type(error).__name__,
                            "errorMessage": str(error),
                        }
                    )
                else:
                    # The canonical JSON wire format represents helper tuples as arrays.
                    expected_mode = json.loads(json.dumps(expected_mode, ensure_ascii=False, allow_nan=False))
                    typed_equal_modes += 1
                assert typed_equal(profile[mode], expected_mode), (
                    "source projection/rejection mismatch for "
                    + driver_id
                    + "/"
                    + row["modelCode"]
                    + "/"
                    + protocol
                    + "/"
                    + mode
                )
                compared_modes += 1
            indexed.add(identity)
            actual.add(identity)
            profile_files += 1

        expected_for_driver = {key for key in expected if key[0] == driver_id.casefold()}
        assert indexed == expected_for_driver, "per-driver index coverage mismatch: " + driver_id

    assert actual == set(expected), "generated profile coverage differs from native capability"
    json_files = len(catalog["drivers"]) + profile_files
    assert profile_files == len(capability["profiles"])
    assert compared_modes == profile_files * len(device_defaults.MODES)
    assert device_defaults.digest(manifest_path) == source_manifest_sha256, "source package manifest changed during test"
    print(
        json.dumps(
            {
                "success": True,
                "skillVersion": manifest.get("skillVersion"),
                "sourceManifestSha256": source_manifest_sha256,
                "drivers": len(catalog["drivers"]),
                "profiles": profile_files,
                "modesCovered": compared_modes,
                "typedEqualModes": typed_equal_modes,
                "projectionUnavailableModes": len(unavailable_modes),
                "unavailableModes": unavailable_modes,
                "jsonFiles": json_files,
                "comparison": "JSON-typed equality for results or exact source rejection for each mode",
                "aiOrRuntimeValidation": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
