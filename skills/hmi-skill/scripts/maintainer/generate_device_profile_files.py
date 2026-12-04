"""Generate deterministic, file-only device profile projections for hmi-skill."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_ROOT))

import device_defaults

PROTOCOL_INTERFACE = {"tcp": "Ethernet", "com": "COM"}
DRIVER_ID = re.compile(r"^[A-Za-z0-9_-]+$")
MODE_REJECTIONS = (OSError, ValueError, KeyError, TypeError)


def profile_filename(model_code, protocol):
    if not isinstance(model_code, str) or not model_code:
        raise ValueError("Native profile has an empty or non-string modelCode")
    if protocol not in PROTOCOL_INTERFACE:
        raise ValueError("Unsupported native profile protocol: " + str(protocol))
    encoded = quote(model_code, safe="-_.~", encoding="utf-8", errors="strict")
    digest = hashlib.sha256((model_code + "\0" + protocol).encode("utf-8")).hexdigest()[:16]
    return encoded + "--" + protocol + "--" + digest + ".json"


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def build_documents(skill_root=SKILL_ROOT):
    skill_root = Path(skill_root).resolve()
    catalog = device_defaults.read_json(skill_root / "catalogs/devices/index.json")
    capability = device_defaults.read_json(skill_root / device_defaults.CAPABILITY)
    drivers = {}
    for entry in catalog["drivers"]:
        driver_id = entry.get("driverId")
        if not isinstance(driver_id, str) or not DRIVER_ID.fullmatch(driver_id):
            raise ValueError("Driver ID cannot be used as a portable directory name")
        key = driver_id.casefold()
        if key in drivers:
            raise ValueError("Duplicate driverId in device index: " + driver_id)
        for field in ("file", "driverFile"):
            if not isinstance(entry.get(field), str) or not entry[field]:
                raise ValueError("Missing original " + field + " for driver " + driver_id)
        drivers[key] = entry

    profiles_by_driver = {key: [] for key in drivers}
    documents = {}
    seen_profiles = set()
    seen_paths = set()
    typed_mode_outputs = 0
    unavailable_modes = []
    native_profiles = capability.get("profiles")
    if not isinstance(native_profiles, list) or not native_profiles:
        raise ValueError("Native capability has no profiles")

    ordered_profiles = sorted(
        native_profiles,
        key=lambda row: (row.get("driverId", "").casefold(), row.get("modelCode", "").casefold(), row.get("protocol", "")),
    )
    for native in ordered_profiles:
        driver_id = native.get("driverId")
        model_code = native.get("modelCode")
        protocol = native.get("protocol")
        interface = PROTOCOL_INTERFACE.get(protocol)
        if not isinstance(driver_id, str) or not isinstance(model_code, str) or interface is None:
            raise ValueError("Native profile identity is incomplete or unsupported")
        driver_key = driver_id.casefold()
        driver = drivers.get(driver_key)
        if driver is None or driver["driverId"] != driver_id:
            raise ValueError("Native profile driverId does not match the device index: " + str(driver_id))
        profile_key = (driver_id.casefold(), model_code.casefold(), protocol)
        if profile_key in seen_profiles:
            raise ValueError("Duplicate native driver/model/interface profile")
        seen_profiles.add(profile_key)

        modes = {}
        selection = None
        for mode in device_defaults.MODES:
            try:
                projection = device_defaults.create_defaults(skill_root, driver_id, model_code, interface, mode)
            except MODE_REJECTIONS as error:
                projection = {
                    "projectionUnavailable": True,
                    "errorType": type(error).__name__,
                    "errorMessage": str(error),
                }
                unavailable_modes.append(
                    {
                        "driverId": driver_id,
                        "modelCode": model_code,
                        "interfaceName": interface,
                        "mode": mode,
                        "errorType": type(error).__name__,
                        "errorMessage": str(error),
                    }
                )
            else:
                current = projection["selection"]
                if (current["driverId"], current["modelCode"], current["transportProtocol"]) != (
                    driver_id,
                    model_code,
                    protocol,
                ):
                    raise ValueError("Generated projection does not match the native profile identity")
                if selection is not None and current != selection:
                    raise ValueError("Projection modes disagree on the selected profile identity")
                selection = current
                typed_mode_outputs += 1
            modes[mode] = projection

        interface_name = selection["interfaceName"] if selection else interface

        relative_directory = Path(driver_id)
        relative_profile = relative_directory / profile_filename(model_code, protocol)
        output_key = relative_profile.as_posix().casefold()
        if output_key in seen_paths:
            raise ValueError("Case-insensitive profile filename collision: " + relative_profile.as_posix())
        seen_paths.add(output_key)

        profile_document = {
            "schemaVersion": 1,
            "driverId": driver_id,
            "modelCode": model_code,
            "interfaceName": interface_name,
            "transportProtocol": protocol,
            "file": driver["file"],
            "driverFile": driver["driverFile"],
            "wizardInitial": modes["wizardInitial"],
            "metadataPreset": modes["metadataPreset"],
        }
        documents[relative_profile.as_posix()] = _json_bytes(profile_document)
        profiles_by_driver[driver_key].append(
            {
                "modelCode": model_code,
                "interfaceName": interface_name,
                "transportProtocol": protocol,
                "profileFile": relative_profile.name,
            }
        )

    for driver_key, entry in drivers.items():
        driver_id = entry["driverId"]
        profiles = sorted(
            profiles_by_driver[driver_key],
            key=lambda row: (row["modelCode"].casefold(), row["transportProtocol"]),
        )
        index_document = {
            "schemaVersion": 1,
            "driverId": driver_id,
            "file": entry["file"],
            "driverFile": entry["driverFile"],
            "profiles": profiles,
        }
        documents[(Path(driver_id) / "index.json").as_posix()] = _json_bytes(index_document)

    expected_keys = {
        (row["driverId"].casefold(), row["modelCode"].casefold(), row["protocol"])
        for row in native_profiles
    }
    if seen_profiles != expected_keys or len(seen_profiles) != len(native_profiles):
        raise ValueError("Native profile coverage is ambiguous or incomplete")
    return documents, len(native_profiles), len(drivers), typed_mode_outputs, unavailable_modes


def resolve_output(value, skill_root=SKILL_ROOT):
    skill_root = Path(skill_root).resolve()
    path = Path(value)
    if not path.is_absolute():
        path = skill_root / path
    path = Path(os.path.abspath(path))
    try:
        relative = path.relative_to(skill_root)
    except ValueError as error:
        raise ValueError("Output directory must stay within the selected skill root") from error
    if not relative.parts:
        raise ValueError("Output directory cannot be the skill root itself")
    current = skill_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Refusing an output path through a symlink")
    return path


def write_documents(output_root, documents):
    output_root = Path(output_root)
    if output_root.is_symlink():
        raise ValueError("Refusing a symlink output directory")
    if output_root.exists() and not output_root.is_dir():
        raise ValueError("Output path exists and is not a directory")

    mismatches = []
    for relative, content in documents.items():
        target = output_root / relative
        parent = target.parent
        blocked_parent = False
        while parent == output_root or output_root in parent.parents:
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                mismatches.append(relative + " (blocked parent directory)")
                blocked_parent = True
                break
            if parent == output_root:
                break
            parent = parent.parent
        if blocked_parent:
            continue
        if target.is_symlink():
            mismatches.append(relative + " (symlink)")
        elif target.exists() and (not target.is_file() or target.read_bytes() != content):
            mismatches.append(relative)
    if mismatches:
        preview = ", ".join(mismatches[:8])
        if len(mismatches) > 8:
            preview += ", ..."
        raise ValueError("Refusing to overwrite inconsistent output: " + preview)

    created = 0
    for relative, content in documents.items():
        target = output_root / relative
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as stream:
                stream.write(content)
            created += 1
        except FileExistsError:
            if target.is_symlink() or not target.is_file() or target.read_bytes() != content:
                raise ValueError("Output changed during generation: " + relative)
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Output directory; relative paths resolve from the skill root")
    parser.add_argument("--skill-root", type=Path, default=SKILL_ROOT, help="Input hmi-skill root (defaults to this package)")
    args = parser.parse_args()

    skill_root = args.skill_root.resolve()
    output_root = resolve_output(args.output, skill_root)
    manifest_path = skill_root / "catalogs/package.json"
    source_manifest_sha256 = device_defaults.digest(manifest_path)
    documents, profile_count, driver_count, typed_mode_outputs, unavailable_modes = build_documents(skill_root)
    if device_defaults.digest(manifest_path) != source_manifest_sha256:
        raise ValueError("Source package manifest changed during generation")
    created = write_documents(output_root, documents)
    manifest = device_defaults.read_json(manifest_path)
    print(
        json.dumps(
            {
                "success": True,
                "skillVersion": manifest.get("skillVersion"),
                "sourceManifestSha256": source_manifest_sha256,
                "drivers": driver_count,
                "profiles": profile_count,
                "modesCovered": profile_count * len(device_defaults.MODES),
                "typedModeOutputs": typed_mode_outputs,
                "projectionUnavailableModes": len(unavailable_modes),
                "unavailableModes": unavailable_modes,
                "jsonFiles": len(documents),
                "createdFiles": created,
                "output": str(output_root),
                "runtimeOrCommunicationValidated": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MODE_REJECTIONS as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
