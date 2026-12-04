"""Maintainer-only fresh native component capability export, never import test oracle files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "native-exporter", "cache", "run-output", "skill-output", "qt"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--expected-cache-sha256", required=True)
    args = parser.parse_args()
    canonical_skill = Path(__file__).resolve().parents[2]
    skill = args.skill_output.resolve()
    if skill == canonical_skill or not (skill / "catalogs/package.json").is_file():
        raise ValueError("Export only into an existing independent staged skill copy")
    if args.run_output.exists() or not args.run_output.parent.is_dir():
        raise ValueError("Native run output must be new, with an existing owned parent")
    for relative in ("catalogs/devices/wizard-initial.json", "catalogs/devices/wizard-initial-provenance.json"):
        if (skill / relative).exists():
            raise ValueError("Refusing to overwrite exported device capabilities")
    if sha(args.cache) != args.expected_cache_sha256.lower():
        raise ValueError("Frozen cache hash mismatch")
    executable_before = sha(args.native_exporter)
    environment = os.environ.copy()
    environment["PATH"] = str(args.qt / "bin") + os.pathsep + environment.get("PATH", "")
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(args.qt / "plugins/platforms")
    environment.pop("QT_PLUGIN_PATH", None)
    command = [str(args.native_exporter.resolve()), "--cache", str(args.cache.resolve()),
               "--output", str(args.run_output.resolve()), "--all-profiles", "--export-capabilities"]
    prefix = args.run_output.parent / args.run_output.name
    stdout_path, stderr_path = Path(str(prefix) + ".stdout.log"), Path(str(prefix) + ".stderr.log")
    receipt_path = Path(str(prefix) + "-process.json")
    if stdout_path.exists() or stderr_path.exists() or receipt_path.exists():
        raise ValueError("Refusing to overwrite native export evidence")
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        process = subprocess.run(command, cwd=args.repo, env=environment,
                                 stdout=stdout, stderr=stderr, timeout=240)
    receipt = {"command": command, "actualExitCode": process.returncode,
               "cacheSha256": sha(args.cache), "executableSha256": sha(args.native_exporter)}
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    if process.returncode != 0:
        raise ValueError("Native capability export failed; evidence retained: " + str(receipt_path))
    native_path = args.run_output / "device-wizard-capabilities.json"
    native = json.loads(native_path.read_text(encoding="utf-8"))
    if native.get("status") != "PASS" or native.get("kind") != "tn-hmi-device-wizard-initial-capabilities":
        raise ValueError("Unexpected native export schema/result")
    if native.get("cacheSha256") != args.expected_cache_sha256.lower() or sha(args.cache) != native["cacheSha256"]:
        raise ValueError("Cache changed during export")
    if native.get("executableSha256") != executable_before or sha(args.native_exporter) != executable_before:
        raise ValueError("Native exporter binary changed during export")
    for relative, expected in native["sourceSha256"].items():
        if sha(args.repo / relative) != expected:
            raise ValueError("Native source drift; preserve and establish a new baseline: " + relative)
    index = json.loads((skill / "catalogs/devices/index.json").read_text(encoding="utf-8"))
    drivers = {row["driverId"]: row for row in index["drivers"]}
    keys = set()
    for profile in native["profiles"]:
        key = (profile["driverId"], profile["modelCode"], profile["protocol"])
        if key in keys or key[0] not in drivers:
            raise ValueError("Ambiguous/unknown native profile")
        keys.add(key)
        metadata = skill / "catalogs/devices" / drivers[key[0]]["file"]
        # Native parser normalizes CRLF/CR. Preserve file-byte identity separately;
        # do not rewrite the staged or canonical metadata merely for line endings.
        metadata_text = metadata.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        if hashlib.sha256(metadata_text.encode("utf-8")).hexdigest() != profile["metadataSha256"]:
            raise ValueError("Staged metadata differs from native frozen cache: " + key[0])
        profile["metadataTextSha256"] = profile.pop("metadataSha256")
        profile["metadataFileSha256"] = sha(metadata)
        if any(k in profile["deviceDefaults"] for k in ("deviceId", "location", "deviceCode", "displayName", "enabled", "featureFlags")):
            raise ValueError("Business identity leaked into new-device defaults")
    if not keys:
        raise ValueError("Empty native capability export")
    target = skill / "catalogs/devices/wizard-initial.json"
    target.write_text(json.dumps(native, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    provenance = {"schemaVersion": 1, "kind": "fresh-native-component-export",
                  "capabilitySha256": sha(target), "cacheSha256": native["cacheSha256"],
                  "sourceSha256": native["sourceSha256"], "executableSha256": executable_before,
                  "actualExitCode": process.returncode, "profileCount": len(keys),
                  "metadataTextLanguage": native["metadataTextLanguage"],
                  "oracleFilesRead": False, "runtimeOrCommunicationValidated": False}
    (skill / "catalogs/devices/wizard-initial-provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"success": True, "profiles": len(keys), "output": str(target),
                      "manifestRefreshRequiredInStaging": True}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
