"""Exercise the portable skill using Python stdlib only; never invoke TN or network.

Run after refresh_catalogs.py, or use --skip-hashes while catalogs are being rebuilt.
The JSON report is retained; use --keep-workspace only when the copied package
and generated project are needed for diagnosis.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit


SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from maintainer.package import consumer_files


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strict_json(text):
    def reject_constant(value):
        raise ValueError("Non-JSON constant: " + value)
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            result[key] = value
        return result
    return json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_keys)


def read_json(path):
    return strict_json(path.read_text(encoding="utf-8-sig"))


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def has_fixed_machine_path(text):
    # A bare [a-z]:/ wrongly classified the trailing p:/ in http://.
    without_network_urls = re.sub(r"(?i)\b(?:https?|wss?)://[^\s\"'<>]+", "", text)
    return bool(re.search(r"(?i)(?:(?<![a-z0-9_])[a-z]:[\\/]|/Users/|/home/|/mnt/|\\\\[^\s\\]+\\)", without_network_urls))


def source_contract_index_errors(skill):
    root = (skill / "catalogs/source-contracts").resolve()
    entries = read_json(root / "index.json").get("files", [])
    errors, seen = [], set()
    if not isinstance(entries, list) or not entries:
        return ["Missing nonempty source-contract file index"], 0
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("Source-contract index entry is not an object")
            continue
        name, expected = entry.get("file"), entry.get("sha256")
        if not isinstance(name, str) or not name or name in seen:
            errors.append("Missing or duplicate source-contract file name")
            continue
        seen.add(name)
        target = (root / name).resolve()
        if (Path(name).is_absolute() or not target.is_relative_to(root)
                or not target.is_file()):
            errors.append("Missing or unsafe source-contract file: " + name)
        elif not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            errors.append("Invalid source-contract SHA-256: " + name)
        elif digest(target) != expected.lower():
            errors.append("Source-contract index hash mismatch: " + name)
    return errors, len(entries)


def package_checks(skill, skip_hashes):
    results = []
    def record(name, errors, **details):
        results.append({"name": name, "success": not errors, "errors": errors, **details})

    forbidden = [p.relative_to(skill).as_posix() for p in skill.rglob("*")
                 if p.is_file() and p.suffix.lower() in (".exe", ".dll")]
    record("no TN executable or DLL in package", forbidden)
    record("no static gallery snapshot in skill", ["catalogs/pictures"]
           if (skill / "catalogs/pictures").exists() else [])
    index_errors, indexed_files = source_contract_index_errors(skill)
    record("source-contract index matches bundled snapshots", index_errors,
           checked=indexed_files)

    link_errors, fence_errors = [], []
    links, fences = 0, 0
    for file in sorted(skill.rglob("*.md")):
        # Copied source contracts are .txt; inspect authored Markdown only.
        text = file.read_text(encoding="utf-8-sig")
        for match in re.finditer(r"(?ms)^```json\s*\n(.*?)^```\s*$", text):
            fences += 1
            try:
                strict_json(match.group(1))
            except (ValueError, TypeError) as error:
                fence_errors.append(f"{file.relative_to(skill)}: {error}")
        prose = re.sub(r"(?ms)^```[^\n]*\n.*?^```\s*$", "", text)
        destinations = re.findall(r"!?\[[^\]\n]*\]\((<[^>]*>|[^)\n]+)\)", prose)
        destinations += re.findall(r"(?m)^\s*\[[^\]]+\]:\s*(<[^>]*>|\S+)", prose)
        for destination in destinations:
            target_text = destination.strip()
            if target_text.startswith("<"):
                target_text = target_text[1:target_text.index(">")]
            else:
                target_text = re.split(r'\s+[\"\']', target_text, maxsplit=1)[0]
            parsed = urlsplit(target_text)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            links += 1
            target = (file.parent / unquote(parsed.path)).resolve()
            if not target.is_relative_to(skill) or not target.exists():
                link_errors.append(f"{file.relative_to(skill)}: {target_text}")
    record("relative Markdown links", link_errors, checked=links)
    record("JSON fenced examples", fence_errors, checked=fences)

    routing_errors = []
    task_index = read_json(skill / "catalogs/task-index.json")
    routed = 0
    task_ids = set()
    modes = {"designer-connected", "external-file"}
    for task in task_index.get("tasks", []):
        identity = task.get("id")
        if not identity or identity in task_ids:
            routing_errors.append("Missing or duplicate task id")
        task_ids.add(identity)
        if not task.get("title") or not task.get("keywords"):
            routing_errors.append(f"{identity}: missing retrieval title or aliases")
        if not set(task.get("entryModes", [])).issubset(modes) or not task.get("entryModes"):
            routing_errors.append(f"{identity}: invalid entryModes")
        for key in ("mustRead", "optionalRead", "searchDocuments", "connectedSearchDocuments"):
            for relative in task.get(key, []):
                routed += 1
                target = (skill / relative).resolve()
                if not target.is_relative_to(skill) or not target.is_file():
                    routing_errors.append(f"{task.get('id')}: {relative}")
        example = task.get("example")
        if example:
            routed += 1
            target = (skill / example).resolve()
            if not target.is_relative_to(skill) or not target.is_file():
                routing_errors.append(f"{task.get('id')}: {example}")
    record("machine task-index targets", routing_errors, checked=routed)
    mode_errors = []
    for relative, allowed in task_index.get("documentEntryModes", {}).items():
        target = (skill / relative).resolve()
        if not target.is_relative_to(skill) or not target.is_file() or not allowed or not set(allowed).issubset(modes):
            mode_errors.append(relative)
    record("knowledge document entry modes", mode_errors)

    # Static provenance and review classification are not native API acceptance.
    review_errors = []
    manifest = read_json(skill / "catalogs/package.json")
    review_ref = manifest.get("sourceReviewRef")
    if review_ref:
        target = (skill / review_ref).resolve()
        if not target.is_relative_to(skill) or not target.is_file():
            review_errors.append("Missing or unsafe source review record")
        else:
            review = read_json(target)
            if review.get("sourceHashesMeaning") != "frozen-export-inputs":
                review_errors.append("Source review must distinguish frozen input hashes")
            rows = review.get("sourceHashObservations", [])
            if {row.get("source") for row in rows} != set(manifest.get("sourceHashes", {})):
                review_errors.append("Source review does not cover frozen source hash entries")
            for row in rows:
                if row.get("frozenSha256") != manifest["sourceHashes"].get(row.get("source")):
                    review_errors.append("Frozen source hash changed without matching review")
    elif manifest.get("skillVersion", 0) >= 192:
        review_errors.append("Missing sourceReviewRef")
    record("frozen provenance review metadata", review_errors)

    example_errors = []
    project_examples = 0
    for directory in sorted((skill / "assets/examples").iterdir()):
        if not directory.is_dir() or not (directory / "project.tnp").is_file():
            continue
        project_examples += 1
        for required in ("README.md", "preview.png", "verification-summary.json"):
            if not (directory / required).is_file():
                example_errors.append(f"{directory.name}: missing {required}")
    cases = read_json(skill / "assets/examples/transformation-cases/cases.json")
    for case in cases.get("cases", []):
        target = ((skill / "assets/examples/transformation-cases") / case.get("base", "")).resolve()
        if not target.is_relative_to(skill / "assets/examples") or not target.is_file():
            example_errors.append(f"{case.get('id')}: invalid base")
    record("self-contained project and transformation examples", example_errors,
           projectExamples=project_examples, transformationCases=len(cases.get("cases", [])))

    # Provenance/maintainer docs may mention a source checkout. Only the
    # generation entry and starter must not require a fixed local machine path.
    path_errors = []
    generation_files = list((skill / "scripts").glob("*.py"))
    generation_files += [p for p in (skill / "assets/starter").rglob("*") if p.is_file()]
    generation_files += [p for p in (skill / "assets/examples").rglob("*")
                         if p.is_file() and p.suffix.lower() in (".md", ".json", ".tnp", ".tui", ".lua", ".py")]
    for file in generation_files:
        if has_fixed_machine_path(file.read_text(encoding="utf-8-sig")):
            path_errors.append(file.relative_to(skill).as_posix())
    record("no fixed-machine generation dependency", path_errors, checked=len(generation_files))

    if skip_hashes:
        results.append({"name": "package hashes", "success": True, "skipped": True,
                        "reason": "Explicit --skip-hashes; catalog refresh is not yet final"})
    else:
        errors = []
        manifest_file = skill / "catalogs/package.json"
        expected = read_json(manifest_file).get("filesSha256", {}) if manifest_file.exists() else {}
        if not isinstance(expected, dict) or not expected:
            errors.append("Missing nonempty catalogs/package.json filesSha256")
            expected = {}
        actual = {p.relative_to(skill).as_posix() for p in consumer_files(skill)
                  if p != manifest_file}
        for relative, wanted in expected.items():
            file = (skill / relative).resolve()
            if not file.is_relative_to(skill) or not file.is_file():
                errors.append("Missing or unsafe hash target: " + relative)
            elif digest(file) != wanted:
                errors.append("Hash mismatch: " + relative)
        errors += ["Unhashed package file: " + name for name in sorted(actual - set(expected))]
        record("package hashes", errors, checked=len(expected))
    return results


def standalone_environment(workspace):
    # Python -I still inherits application paths and the caller's profile.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("TN_HMI_", "DSH_"))}
    home = workspace / "empty-profile"
    home.mkdir()
    env.update(PYTHONDONTWRITEBYTECODE="1", USERPROFILE=str(home), HOME=str(home))
    for key in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        folder = home / key.lower()
        folder.mkdir()
        env[key] = str(folder)
    return env


def exercise(skill, workspace):
    script = skill / "scripts/hmi.py"
    env = standalone_environment(workspace)
    # Execute from a directory with no source repository. -I also excludes
    # PYTHONPATH/user site packages; only the copied skill is used.
    def run(*args):
        command = [sys.executable, "-B", "-I", str(script), *map(str, args)]
        completed = subprocess.run(command, cwd=workspace, env=env,
                                   capture_output=True, timeout=45)
        stdout = completed.stdout.decode("utf-8", errors="replace")
        stderr = completed.stderr.decode("utf-8", errors="replace")
        try:
            payload = strict_json(stdout)
        except ValueError:
            payload = None
        return {"exitCode": completed.returncode, "payload": payload,
                "stdout": stdout, "stderr": stderr}

    def run_script(name, *args):
        command = [sys.executable, "-B", "-I", str(skill / "scripts" / name), *map(str, args)]
        completed = subprocess.run(command, cwd=workspace, env=env,
                                   capture_output=True, timeout=45)
        stdout = completed.stdout.decode("utf-8", errors="replace")
        stderr = completed.stderr.decode("utf-8", errors="replace")
        try:
            payload = strict_json(stdout)
        except ValueError:
            payload = None
        return {"exitCode": completed.returncode, "payload": payload,
                "stdout": stdout, "stderr": stderr}

    results = []
    def record(name, execution, expected=True, condition=True):
        payload = execution["payload"]
        actual = (execution["exitCode"] == 0 and isinstance(payload, dict)
                  and payload.get("success") is True)
        valid_failure = (execution["exitCode"] != 0 and isinstance(payload, dict)
                         and payload.get("success") is False)
        passed = condition and (actual if expected else valid_failure)
        results.append({"name": name, "success": passed,
                        "expectedSuccess": expected, **execution})
        return passed

    project = workspace / "generated-project"
    if not record("init from copied package", run("init", project)):
        return results
    entry = project / "project.tnp"
    record("starter basic check", run("check", entry))
    record("check accepts a project directory", run("check", project))
    device_query = run_script("catalog.py", "devices", "show", "siemens_s7",
                              "--model", "S7-1200", "--interface", "Ethernet")
    device_condition = bool((device_query.get("payload") or {}).get("selection", {}).get("segments"))
    record("device query resolves exact model interface and segments", device_query,
           condition=device_condition)
    control_query = run_script("catalog.py", "controls", "show", "lcd")
    control_condition = ((control_query.get("payload") or {}).get("semanticCoverage", {}).get("status")
                         == "partial-specialized")
    record("control query includes semantic coverage", control_query, condition=control_condition)
    forbidden_pipe_query = run_script("catalog.py", "controls", "show", "pipeh")
    forbidden_pipe_payload = forbidden_pipe_query.get("payload") or {}
    record("control query rejects legacy pipeh and names pipe replacement",
           forbidden_pipe_query, expected=False,
           condition=forbidden_pipe_payload.get("replacement") == "pipe")
    dotted_query = run_script("catalog.py", "controls", "show", "color_button",
                              "--property", "target.type")
    dotted_components = ((dotted_query.get("payload") or {}).get("fields") or [{}])[0].get("pathComponents")
    record("control property query preserves a literal dotted key", dotted_query,
           condition=dotted_components == ["props", "target.type"])
    setting_query = run_script("catalog.py", "settings", "show", "mqtt_report_enabled")
    record("setting query resolves exact setName", setting_query)
    modbus_example = skill / "assets/examples/modbus-device-monitoring/project.tnp"
    record("packaged Modbus example passes deep check", run("check", modbus_example))
    modbus_device = skill / "assets/examples/modbus-device-monitoring/device/1001.json"
    modbus_baseline = modbus_device.read_bytes()
    try:
        broken = read_json(modbus_device)
        broken["driverProperties"]["extProperties"]["tcp_port"] = 1502
        save_json(modbus_device, broken)
        record("deep check rejects inconsistent duplicate TCP port", run("check", modbus_example),
               expected=False)
    finally:
        modbus_device.write_bytes(modbus_baseline)
    try:
        compatible = read_json(modbus_device)
        compatible["driverProperties"]["extProperties"]["dev_addr"] = "1"
        save_json(modbus_device, compatible)
        record("deep check accepts equivalent numeric station text", run("check", modbus_example))
    finally:
        modbus_device.write_bytes(modbus_baseline)
    try:
        broken = read_json(modbus_device)
        broken["driverProperties"]["extProperties"]["model"] = "invented-model"
        save_json(modbus_device, broken)
        record("deep check rejects unknown device model", run("check", modbus_example),
               expected=False)
    finally:
        modbus_device.write_bytes(modbus_baseline)
    before = {p.relative_to(project).as_posix(): digest(p) for p in project.rglob("*") if p.is_file()}
    result = run("init", project)
    after = {p.relative_to(project).as_posix(): digest(p) for p in project.rglob("*") if p.is_file()}
    record("init refuses overwrite without changes", result, expected=False, condition=before == after)

    manifest = read_json(entry)
    page_file = next((project / manifest["paths"]["pages"]).rglob("*.tui"))
    device_file = project / manifest["paths"]["devices"] / "local_hmi.json"
    lua_file = page_file.with_suffix(".lua")
    lua_text = (lua_file.read_text(encoding="utf-8-sig") if lua_file.exists() else "")
    lua_text += "\n-- portable skill preservation check\nlocal offline_marker = 'keep_exactly'\n"
    lua_file.write_text(lua_text, encoding="utf-8")
    page = read_json(page_file)
    page["offlineFutureField"] = {"number": 17, "flag": True, "nested": ["keep", {"v": 2}]}
    page["widgets"][0]["props"]["text"] = "独立包编辑验证"
    extra = copy.deepcopy(page["widgets"][0])
    extra["widgetId"] = "offline_added_label"
    extra["y"], extra["height"] = 240, 48
    extra["props"]["text"] = "新增控件"
    page["widgets"].append(extra)
    save_json(page_file, page)
    lua_hash = digest(lua_file)
    checked = run("check", entry)
    preserved = (digest(lua_file) == lua_hash
                 and read_json(page_file)["offlineFutureField"] == page["offlineFutureField"]
                 and len(read_json(page_file)["widgets"]) == len(page["widgets"]))
    record("edit text/add control preserves unknown data and Lua", checked, condition=preserved)
    baselines = {path: path.read_bytes() for path in (entry, page_file, device_file)}

    def case(name, path, mutate=None, raw=None, expected=False, warning=False):
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
        else:
            data = strict_json(baselines[path].decode("utf-8-sig"))
            mutate(data)
            save_json(path, data)
        try:
            execution = run("check", entry)
            condition = not warning or bool((execution.get("payload") or {}).get("warnings"))
            record(name, execution, expected=expected, condition=condition)
        finally:
            path.write_bytes(baselines[path])

    case("missing build rejected", entry, lambda x: x.pop("build", None))
    case("invalid history rejected", entry, lambda x: x.update(history={}))
    case("invalid events rejected", entry, lambda x: x.update(events=[]))
    case("invalid security rejected", entry, lambda x: x.update(security={"schemaVersion": 1}))
    case("device schema rejected", device_file, lambda x: x.update(schemaVersion=2))
    case("numeric device ID rejected", device_file, lambda x: x.update(deviceId=0))
    case("wrong local ID rejected", device_file, lambda x: x.update(deviceId="1001"))
    case("empty segment rejected", device_file, lambda x: x["points"][0].update(segment=""))
    case("duplicate point ID rejected", device_file,
         lambda x: x["points"].append(copy.deepcopy(x["points"][0])))
    case("missing member target rejected", device_file,
         lambda x: x.update(members=[{"memberId":"m.1","name":"M","pointId":"404"}]))
    case("outside page is warning", page_file, lambda x: x["widgets"][0].update(x=-1),
         expected=True, warning=True)
    case("registered common_pic basename accepted", page_file,
         lambda x: x.update(backgroundFillType="image", backgroundImage="000_lamp_standard_0.svg"),
         expected=True)
    case("image background requires a source", page_file,
         lambda x: x.update(backgroundFillType="image", backgroundImage=""))
    case("assets picture path rejected", page_file,
         lambda x: x.update(backgroundFillType="image", backgroundImage="assets/generated.png"))
    case("picture existence explicitly unverified without live database", page_file,
         lambda x: x.update(backgroundFillType="image", backgroundImage="ai_unverified_picture.png"),
         expected=True, warning=True)
    case("path traversal rejected", entry, lambda x: x["paths"].update(pages="../outside"))
    case("nonfinite number rejected", page_file, lambda x: x["widgets"][0].update(x=float("nan")))
    original = baselines[entry].decode("utf-8-sig")
    case("duplicate JSON keys rejected", entry,
         raw=original.replace("{", '{"schemaVersion":1,', 1))
    case("device object shape rejected", device_file, raw="[]")
    case("point object shape rejected", device_file, lambda x: x.update(points=[42]))
    case("props object shape rejected", page_file, lambda x: x["widgets"][0].update(props=[]))
    case("legacy pipeh widget rejected", page_file,
         lambda x: x["widgets"][0].update(widgetType="pipeh"))
    case("legacy pipev command key rejected", page_file,
         lambda x: x["widgets"][0]["props"].update({"bcg.commandKey": "pipev"}))
    case("manifest object shape rejected", entry, raw="[]")
    record("edited project still valid after negative cases", run("check", entry))
    local_query = run_script("catalog.py", "devices", "show", "local_hmi")
    record("builtin local HMI resolves without plugin metadata", local_query,
           condition=(local_query.get("payload") or {}).get("kind") == "builtin-local-device")
    context = run_script("authoring_context.py", "--tasks", "add-control", "--controls", "label", "pipe",
                         "--output", workspace / "authoring-context")
    parts = (context.get("payload") or {}).get("mustReadParts", [])
    record("bounded complete authoring context runs isolated", context,
           condition=bool(parts) and all(Path(part["path"]).is_file() and Path(part["path"]).stat().st_size <= 40001 for part in parts))
    tools_project = workspace / "builder-project"
    record("business template initializes without external dependencies", run("init", tools_project, "--template", "pump-station-business"))
    record("business template offline check", run("check", tools_project))
    builder_spec = workspace / "builder-spec.json"
    save_json(builder_spec, {"page": {"ui_code": "extra", "pageWidth": 800, "pageHeight": 480},
                            "widgets": [{"id": "builder_title", "type": "label", "props": {"text": "独立包生成"}},
                                        {"id": "builder_pipe", "type": "pipe", "x": 100, "y": 150}]})
    built_page = tools_project / "pages/extra.tui"
    record("page builder creates native page in Python isolated mode", run_script("page_builder.py", "create", "--spec", builder_spec, "--page", built_page))
    record("builder refuses overwrite", run_script("page_builder.py", "create", "--spec", builder_spec, "--page", built_page), expected=False)
    record("builder refuses stale inspected hash", run_script("page_builder.py", "update", "--spec", builder_spec, "--page", built_page, "--expected-sha256", "wrong"), expected=False)
    record("full project accepts builder-generated native page", run("check", tools_project))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Directory for report.json")
    parser.add_argument("--skip-hashes", action="store_true")
    parser.add_argument("--keep-workspace", action="store_true",
                        help="Retain the newly created isolated workspace for diagnosis")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(SKILL):
        raise ValueError("Output must be outside the skill package")
    output.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="tn-hmi-skill-standalone-"))
    copied = workspace / "hmi-skill"
    report = {"level": "isolated-offline-package", "nativeValidationExecuted": False,
              "networkUsed": False, "fullMaintainerPreviewCacheIncluded": False, "python": sys.version.split()[0],
              "workspace": str(workspace), "copiedSkill": str(copied),
              "workspaceKeepRequested": args.keep_workspace, "checks": []}
    try:
        for source in consumer_files(SKILL):
            target = copied / source.relative_to(SKILL)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        report["checks"] += package_checks(copied, args.skip_hashes)
        report["checks"] += exercise(copied, workspace)
    except Exception as error:
        report["checks"].append({"name": "verification execution", "success": False,
                                 "error": type(error).__name__ + ": " + str(error)})
    finally:
        if args.keep_workspace:
            cleanup_status = "retained_by_request" if workspace.exists() else "missing_after_requested_retention"
        elif workspace.exists():
            try:
                shutil.rmtree(workspace)
                cleanup_status = "removed"
            except Exception as error:
                cleanup_status = "failed"
                report["workspaceCleanupError"] = type(error).__name__ + ": " + str(error)
                report["checks"].append({"name": "temporary workspace cleanup", "success": False,
                                         "errors": [report["workspaceCleanupError"]]})
        else:
            cleanup_status = "already_absent"
    report["workspaceCleanupStatus"] = cleanup_status
    report["workspaceRetained"] = workspace.exists()
    report["success"] = (bool(report["checks"])
                         and all(c["success"] for c in report["checks"])
                         and cleanup_status != "failed"
                         and cleanup_status != "missing_after_requested_retention")
    report["passed"] = sum(bool(c["success"]) for c in report["checks"])
    report["total"] = len(report["checks"])
    save_json(output / "report.json", report)
    print(json.dumps({"success": report["success"], "passed": report["passed"],
                      "total": report["total"], "report": str(output / "report.json"),
                      "workspace": str(workspace),
                      "workspaceRetained": report["workspaceRetained"],
                      "workspaceCleanupStatus": cleanup_status}, ensure_ascii=False, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
