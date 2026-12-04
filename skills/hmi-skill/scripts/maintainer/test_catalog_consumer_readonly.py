"""Real consumer subprocess regression: normal Python and isolated -I -B, no TN/LLM/network."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*") if p.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refusing to overwrite consumer regression evidence")
    source = args.skill.resolve()
    protected = {p.relative_to(source).as_posix(): digest(p) for p in source.rglob("*.pyc")}
    original_manifest = digest(source / "catalogs/package.json")
    args.output.mkdir(parents=True)
    copied = (args.output / "copied-skill").resolve()
    # Do not delete old cache files. Build a fresh independent copy without
    # carrying pre-existing bytecode into the experiment.
    excluded = json.loads((source / "catalogs/package.json").read_text(encoding="utf-8")).get("consumerExcludedPaths", [])
    def excluded_from_consumer(directory, names):
        parent = Path(directory)
        return [name for name in names if name == "__pycache__" or name.endswith(".pyc")
                or (parent / name).relative_to(source).as_posix() in excluded]
    shutil.copytree(source, copied, ignore=excluded_from_consumer)
    initial = snapshot(copied)
    environment = os.environ.copy()
    removed_keys = []
    for key in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"):
        if key in environment:
            removed_keys.append(key)
            environment.pop(key)
    command_tail = [str(copied / "scripts/catalog.py"), "devices", "show", "abb_ac500_modbus_tcp",
                    "--model", "AC500", "--interface", "Ethernet", "--draft-mode", "wizardInitial"]
    cases = []
    for label, flags, valid in (("normal-python-valid", [], True), ("isolated-python-valid", ["-I", "-B"], True),
                                ("normal-python-negative", [], False), ("isolated-python-negative", ["-I", "-B"], False)):
        arguments = list(command_tail)
        if not valid:
            arguments[arguments.index("--model") + 1] = "missing-model"
        command = [sys.executable, *flags, *arguments]
        before = snapshot(copied)
        process = subprocess.run(command, cwd=args.output, env=environment, capture_output=True, timeout=60)
        after = snapshot(copied)
        (args.output / (label + ".stdout.log")).write_bytes(process.stdout)
        (args.output / (label + ".stderr.log")).write_bytes(process.stderr)
        try:
            result = json.loads(process.stdout.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            result = None
        expected_exit = 0 if valid else 1
        functional = process.returncode == expected_exit and isinstance(result, dict) and result.get("success") is valid
        created = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        changed = sorted(p for p in set(before) & set(after) if before[p] != after[p])
        cases.append({"case": label, "command": command, "actualExitCode": process.returncode,
                      "functionalResultPassed": functional, "readOnly": before == after,
                      "createdFiles": created, "removedFiles": removed, "changedFiles": changed,
                      "stderr": process.stderr.decode("utf-8", errors="replace"),
                      "result": result,
                      "passed": functional and before == after})
    final = snapshot(copied)
    protected_after = {p.relative_to(source).as_posix(): digest(p) for p in source.rglob("*.pyc")}
    source_unchanged = protected == protected_after and digest(source / "catalogs/package.json") == original_manifest
    report = {"success": all(c["passed"] for c in cases) and initial == final and source_unchanged,
              "cases": cases, "copiedSkill": str(copied), "copyStartedWithoutBytecode": not any(p.endswith(".pyc") for p in initial),
              "normalChildInterpreterFlags": [], "removedEnvironmentKeys": removed_keys,
              "packagedConsumerExcludedPathsApplied": excluded,
              "PYTHONDONTWRITEBYTECODEAbsentInChildEnvironment": "PYTHONDONTWRITEBYTECODE" not in environment,
              "initialFileHashes": initial, "finalFileHashes": final,
              "allFilesUnchangedAcrossQueries": initial == final,
              "protectedOriginalBytecode": protected, "originalManifestSha256": original_manifest,
              "originalManifestAndBytecodeUnmodified": source_unchanged,
              "modelNativeUiDllOrNetworkCalls": False}
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"success": report["success"], "report": str(args.output / "report.json"),
                      "cases": [{k: c[k] for k in ("case", "actualExitCode", "functionalResultPassed", "createdFiles", "passed")} for c in cases]}, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
