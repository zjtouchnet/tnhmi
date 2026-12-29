"""Verify ordered object workflow steps on an isolated native source copy."""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import hmi_tasks as io
from hmi import pending_file_edit
from object_catalog import Catalog
from project_changes import Snapshot
from project_impact import _inventory, _revision
import workflow_checks


_HASH = re.compile(r"[0-9a-f]{64}")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_REPORT_ID = re.compile(r"[\w.-]{1,128}")
_MAX_WORKER_BYTES = 2 * io.MAX_BYTES
_STEP_TIMEOUT = 270
_ROW_IDS = {"points": "pointId", "members": "memberId", "groups": "groupId", "events": "eventId",
            "pidLoops": "id", "recipes": "recipeId", "roles": "roleId", "permissions": "permissionId"}


def _source_size(path, maximum):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise io.TaskError("linked_path", "Use ordinary unlinked project source files")
    if info.st_size > maximum:
        raise io.TaskError("sequence_source_limit", "The isolated source exceeds the sequence size limit")
    return info.st_size


def _read(path, remaining):
    path = io.regular(path)
    maximum = min(io.MAX_BYTES, remaining)
    _source_size(path, maximum)
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise io.TaskError("sequence_source_limit", "The isolated source exceeds the sequence size limit")
    return raw


def _sources(paths):
    if len(paths) > workflow_checks.MAX_FILES:
        raise io.TaskError("sequence_source_limit", "The sequence has too many source files")
    remaining = workflow_checks.MAX_GRAPH_BYTES
    for path in paths:
        raw = _read(path, remaining)
        remaining -= len(raw)
        yield path, raw


def _original(snapshot, copy_to=None):
    if pending_file_edit(SimpleNamespace(command="workflow", project=snapshot.manifest)):
        raise io.TaskError("project_busy", "Wait for the current project writer")
    if set(_inventory(*snapshot.inventory, check_files=False)) != set(snapshot.hashes):
        raise io.TaskError("stale_workspace", "The original source inventory changed")
    for path, raw in _sources(snapshot.hashes):
        if io.sha(raw) != snapshot.hashes[path]:
            raise io.TaskError("stale_workspace", "The original project revision changed")
        if copy_to is not None:
            target = copy_to / path.relative_to(snapshot.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(raw)


def _clone_revision(manifest, hashes):
    return _revision({"projectKey": io.project_key(manifest)}, hashes)


def _environment(folder):
    # Block ambient gallery, designer, interpreter and Lua startup configuration.
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    env.update(TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder), HOME=str(folder),
               USERPROFILE=str(folder), TN_HMI_PICTURE_DATABASE=str(folder / "absent-picture-database"))
    lua = os.environ.get("TN_HMI_LUA_PATH")
    if lua:
        env["TN_HMI_LUA_PATH"] = str(io.regular(lua))
    return env


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _digest(value):
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _worker_error(error, step_ids, step_id):
    code = error.get("code")
    if not isinstance(code, str) or not _CODE.fullmatch(code):
        code = "sequence_step_failed"
    details = {key: error[key] for key in ("stepId", "conflictingStepId") if error.get(key) in step_ids}
    details.setdefault("stepId", step_id)
    if error.get("phase") in ("prepare", "plan", "apply"):
        details["phase"] = error["phase"]
    if type(error.get("operationIndex")) is int:
        details["operationIndex"] = error["operationIndex"]
    return io.TaskError(code, "The isolated workflow sequence was rejected", **details)


def _run_worker(manifest, folder, revision, steps):
    step_ids = [row["id"] for row in steps]
    payload = _encode(dict(revision=revision, steps=steps))
    if len(payload) > _MAX_WORKER_BYTES:
        raise io.TaskError("sequence_input_limit", "The workflow sequence exceeds the worker input limit")
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(manifest)]
    try:
        proc = subprocess.run(command, cwd=folder, env=_environment(folder), input=payload,
                              capture_output=True, timeout=_STEP_TIMEOUT * len(steps),
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if len(proc.stdout) > _MAX_WORKER_BYTES:
            raise ValueError("Oversized sequence result")
        result = io.strict_json(proc.stdout)
        if not isinstance(result, dict):
            raise ValueError("Expected a sequence result object")
    except subprocess.TimeoutExpired:
        raise io.TaskError("sequence_step_timeout", "The offline sequence worker timed out") from None
    except (OSError, ValueError, RecursionError):
        raise io.TaskError("sequence_step_failed", "The offline sequence worker did not produce a valid result") from None
    if proc.returncode or result.get("success") is not True:
        raise _worker_error(result, step_ids, step_ids[0]) from None
    if not _digest(result.get("revision")) or [row["id"] for row in result["summaries"]] != step_ids:
        raise io.TaskError("sequence_step_failed", "The offline sequence worker returned inconsistent results")
    return result


def _require_result(result, step_id, phase, states):
    if result.get("success") is not True or result.get("state") not in states:
        raise _worker_error(dict(result, stepId=step_id, phase=phase), (step_id,), step_id)
    template = result.get("templateRound")
    if template and (template.get("allRequestedResolved") is not True or template.get("pending")):
        raise io.TaskError("sequence_partial_template", "All requested template instances must pass",
                           stepId=step_id, phase="plan")
    if (result.get("luaSyntax", {}).get("unavailable")
            or template and any(row.get("luaSyntax") == "unavailable" for row in template["instances"])):
        raise io.TaskError("lua_host_missing", "Changed Lua requires a packaged syntax check",
                           stepId=step_id, phase="plan")


def _guard_copies(snapshot, operations):
    copies = [operation for operation in operations if operation.get("op") == "copyWidgets"]
    if not copies:
        return
    catalog = Catalog(snapshot)
    for operation in copies:
        for source in operation["sources"]:
            row = catalog.resolve(source["target"])
            widget = workflow_checks._lookup(snapshot.documents[snapshot.root / row["path"]], row["base"])
            if (widget.get("props", {}).get("interactions") or {}).get("events"):
                raise io.TaskError("sequence_nondeterministic_copy",
                                   "Copied interaction event IDs are regenerated by each workflow run")


def _steps_checks(snapshot, tasks):
    """Pin stable identities of objects selected through a generated JSON array index."""
    pins = {}
    for task in tasks:
        for index, check in enumerate(task["checks"]):
            if check["kind"] != "json":
                continue
            document = snapshot.documents[snapshot.root / check["path"]]
            previous = ""
            components = check["pathComponents"]
            for depth, part in enumerate(components):
                if type(part) is int:
                    row = document[part]
                    field = _ROW_IDS.get(previous)
                    if not field or not isinstance(row, dict) or not row.get(field):
                        raise io.TaskError("sequence_unstable_acceptance", "A JSON acceptance row needs a stable ID")
                    pins.setdefault((task["id"], index), {})[depth] = (field, row[field])
                document = document[part]
                previous = part
    return pins


def _rebase_checks(snapshot, tasks, pins, bindings):
    adjusted = []
    for task in tasks:
        checks = []
        for index, check in enumerate(task["checks"]):
            selectors = pins.get((task["id"], index), {})
            if selectors:
                document = snapshot.documents[snapshot.root / check["path"]]
                path = []
                for depth, part in enumerate(check["pathComponents"]):
                    if depth in selectors:
                        field, identity = selectors[depth]
                        matches = [i for i, row in enumerate(document) if isinstance(row, dict)
                                   and type(row.get(field)) is type(identity) and row[field] == identity]
                        part, = matches
                    path.append(part)
                    document = document[part]
                check = dict(check, pathComponents=path)
            if check["kind"] == "widget" and isinstance(check.get("equals"), dict) and not check.get("pathComponents"):
                identity = (check["pageId"].casefold(), check["widgetId"].casefold())
                if identity in bindings:
                    widget = check["equals"]
                    # A verified bindRead step may change the properties it checks.
                    check = dict(check, equals=dict(widget, props={**widget["props"], **bindings[identity]}))
            checks.append(check)
        adjusted.append(dict(id=task["id"], checks=checks))
    return adjusted


def _template_sources(snapshot, plan):
    if "templateRound" not in plan:
        return {}
    expected = {}
    for row in plan["templateRound"]["instances"]:
        metadata = snapshot.root / ".tn-ai/templates" / (row["pageId"].casefold() + ".json")
        saved = snapshot.documents[metadata]["snapshot"]
        page = snapshot.inventory[2].joinpath(*workflow_checks._path_parts(saved["pagePath"]))
        if page.suffix.lower() != ".tui" or page not in snapshot.hashes:
            raise io.TaskError("sequence_template_source", "The template receipt must identify a captured instance page")
        expected[page] = saved["pageSha256"]
        expected[page.with_suffix(".lua")] = saved["luaSha256"]
    return expected


def _bind_acceptance(operations, tasks, bindings):
    ids = {operation["id"] for operation in operations if operation.get("op") == "bindRead"}
    for task in tasks:
        if task["id"] not in ids:
            continue
        for check in task["checks"]:
            if check["kind"] == "widget":
                identity = (check["pageId"].casefold(), check["widgetId"].casefold())
                bindings.setdefault(identity, {})[check["pathComponents"][1]] = check["equals"]


def _verify_checks(snapshot, obligations, bindings, current):
    for step, tasks, pins, files in obligations:
        try:
            checks = workflow_checks.evaluate(snapshot, _rebase_checks(snapshot, tasks, pins, bindings))
            if checks and all(row["passed"] for row in checks) and all(
                    snapshot.hashes.get(path) == digest for path, digest in files.items()):
                continue
        except (ValueError, KeyError, TypeError, IndexError):
            pass
        raise io.TaskError("sequence_acceptance_conflict", "A workflow step's acceptance did not survive readback",
                           stepId=step, conflictingStepId=current) from None


def _summary(step, operations, prepared, applied):
    impact = applied["changeImpact"]
    writes = impact["writeImpact"]
    result = dict(id=step, files=applied["files"], checks=applied["checks"],
                  changeImpact=impact["fingerprint"], writeImpact={key: writes[key] for key in ("added", "removed")})
    tasks = prepared["tasks"]
    if any("writeReferenceCount" in task for task in tasks):
        result["writeReferenceCount"] = sum(task.get("writeReferenceCount", 0) for task in tasks)
        result["writeAddressChanged"] = any(task.get("writeAddressChanged", False) for task in tasks)
    count = sum(task.get("captionReview", {}).get("count", 0) for task in tasks)
    if count:
        targets = [dict(kind="widget", pageId=row["pageId"], id=row["id"])
                   for task in tasks for row in task.get("captionReview", {}).get("targets", ())
                   if _REPORT_ID.fullmatch(row["pageId"]) and _REPORT_ID.fullmatch(row["id"])][:8]
        result["captionReview"] = dict(code="possible_old_address", count=count, targets=targets,
                                       omitted=count - len(targets))
    pages = {operation["id"]: operation["target"]["id"] for operation in operations
             if operation.get("op") in ("addWidget", "copyWidgets", "createPage")}
    generated = []
    total_refs = 0
    for task in tasks:
        mapping = task.get("tempRefMap", {})
        if not mapping:
            continue
        total_refs += len(mapping)
        page_id, = {pages[task_id] for task_id in task["operationIds"] if task_id in pages}
        if _REPORT_ID.fullmatch(page_id):
            generated.extend(dict(pageId=page_id, tempRef=name, id=cid) for name, cid in sorted(mapping.items())
                             if _REPORT_ID.fullmatch(name) and _REPORT_ID.fullmatch(cid))
    if total_refs:
        result["tempRefCount"] = total_refs
        result["tempRefOmitted"] = total_refs - min(16, len(generated))
    if generated:
        result["tempRefMap"] = generated[:16]
    return result


def _step_readback(snapshot, current, applied, receipt):
    if current is None or current.manifest != snapshot.manifest:
        raise io.TaskError("sequence_step_changed", "The workflow did not verify saved sources")
    # Check the published sources again before using the transaction's parsed data.
    try:
        current.verify(current.hashes)
    except ValueError:
        raise io.TaskError("sequence_step_changed", "The saved workflow sources changed after readback") from None
    if snapshot.hashes.keys() - current.hashes.keys():
        raise io.TaskError("sequence_source_changed", "Workflow readback requires complete source files without deletion")
    if len(current.hashes) > workflow_checks.MAX_FILES:
        raise io.TaskError("sequence_source_limit", "The sequence has too many source files")
    remaining = workflow_checks.MAX_GRAPH_BYTES
    for path in current.hashes:
        remaining -= _source_size(path, min(io.MAX_BYTES, remaining))
    changes = {path.relative_to(snapshot.root).as_posix(): (snapshot.hashes.get(path), digest)
               for path, digest in current.hashes.items() if snapshot.hashes.get(path) != digest}
    if applied["state"] == "unchanged":
        if (changes or applied["files"] != 0 or "templateRound" not in applied
                or io.regular(receipt, exists=False).exists()):
            raise io.TaskError("sequence_step_changed", "The unchanged workflow has inconsistent readback")
        return current

    saved = io.read_json(receipt)
    rows = saved["files"]
    evidence = {row["path"]: (row["before"], row["after"]) for row in rows}
    if (saved.get("success") is not True or saved.get("kind") != "hmi-file-apply"
            or saved.get("project") != snapshot.entry["projectKey"]
            or saved.get("planHash") != applied["planHash"]
            or saved.get("changeImpact") != applied["changeImpact"]
            or saved.get("integrity") != applied["integrity"]
            or saved["integrity"]["beforeRevision"] != snapshot.revision
            or saved["integrity"]["afterRevision"] != current.revision
            or not rows or len(rows) != applied["files"] or len(rows) != len(evidence)
            or evidence != changes):
        raise io.TaskError("sequence_step_changed", "The saved workflow receipt does not match readback")
    return current


def _stage_step(snapshot, operations, step, folder):
    from project_workflow import _StepSnapshots, run

    _guard_copies(snapshot, operations)
    folder.mkdir()
    work = folder / "work"
    work.mkdir()
    spec = folder / "operations.json"
    raw = _encode(dict(revision=snapshot.revision, operations=operations))
    if len(raw) > io.MAX_BYTES:
        raise io.TaskError("sequence_input_limit", "The workflow step exceeds the operations file size limit")
    io.write_new(spec, raw)
    snapshots = _StepSnapshots(snapshot)
    args = SimpleNamespace(command="workflow", action="prepare", project=snapshot.manifest, work_dir=work,
                           operations_file=spec, request=None, requests_file=None, plan_hash=None, designer=None,
                           _step_snapshots=snapshots)
    prepared = run(args)
    _require_result(prepared, step, "prepare", ("prepared",))
    if (prepared.get("revision") != snapshot.revision or prepared.get("written") is not False
            or not _digest(prepared.get("workHash")) or not prepared["tasks"]
            or any(task["status"] != "matched" or not task["generated"] for task in prepared["tasks"])):
        raise io.TaskError("sequence_step_unaccepted", "All operations must produce matched workflow tasks",
                           phase="prepare")
    # The native apply path compiles and pins its plan, checks the proposed
    # changes and verifies persisted sources inside its guarded transaction.
    args.action, args.operations_file, args.pinned_work = "apply", None, prepared["workHash"]
    applied = run(args)
    _require_result(applied, step, "plan", ("applied", "unchanged"))
    unchanged = applied["state"] == "unchanged"
    digest = applied.get("planHash")
    if (not _digest(digest) or applied.get("revision") != snapshot.revision or applied.get("readback") is not True
            or applied.get("written") is not (not unchanged) or applied.get("checks", 0) <= 0
            or pending_file_edit(args)):
        raise io.TaskError("sequence_step_changed", "The offline step has inconsistent plan or readback evidence")
    plan_raw = io._json_bytes(work / (digest + ".plan.json"))
    if (io.sha(plan_raw) != digest or io._json_bytes(spec) != raw
            or io.sha(io._json_bytes(work / "workflow.json")) != prepared["workHash"]):
        raise io.TaskError("sequence_step_changed", "The checked plan changed after readback")
    plan = io.strict_json(plan_raw)
    if (plan["revision"] != snapshot.revision or plan["projectKey"] != snapshot.entry["projectKey"]
            or plan.get("templateRound") != applied.get("templateRound")):
        raise io.TaskError("sequence_step_changed", "The checked plan belongs to a different workflow")
    new = _step_readback(snapshot, snapshots.after, applied, work / "workflow.receipt.json")
    tasks = plan["workflow"]["tasks"]
    obligation = (step, tasks, _steps_checks(new, tasks), _template_sources(new, plan))
    return new, prepared, _summary(step, operations, prepared, applied), obligation


def _run_steps(manifest, folder, revision, steps):
    from sequence_cache import session
    from sequence_refs import resolve

    step_ids = [row["id"] for row in steps]
    step_id = step_ids[0]
    try:
        with session():
            current = Snapshot(manifest)
            if current.revision != revision:
                raise io.TaskError("sequence_copy_changed", "The isolated source differs from the pinned project")
            summaries, obligations, prior, bindings = [], [], {}, {}
            for index, step in enumerate(steps, 1):
                step_id = step["id"]
                operations = resolve(step["operations"], prior)
                current, prepared, summary, accepted = _stage_step(current, operations, step_id, folder / str(index))
                _bind_acceptance(operations, accepted[1], bindings)
                obligations.append(accepted)
                _verify_checks(current, obligations, bindings, step_id)
                summaries.append(summary)
                prior[step_id] = dict(prepared, operations=operations)
            return dict(success=True, revision=current.revision, summaries=summaries)
    except io.TaskError as error:
        raise _worker_error(dict(error.details, code=error.code), step_ids, step_id) from None
    except subprocess.TimeoutExpired:
        raise io.TaskError("sequence_step_timeout", "The offline workflow step timed out", stepId=step_id) from None
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        raise io.TaskError("sequence_step_failed", "The isolated workflow sequence could not be verified",
                           stepId=step_id) from None


def _worker_main():
    from sequence_plan import _MAX_STEPS
    from workflow_plan import _valid_id

    try:
        folder = io.regular(Path.cwd(), exists=False)
        manifest = io.regular(Path(sys.argv[1]))
        if (not sys.flags.isolated or len(sys.argv) != 2 or not folder.name.startswith(".sequence-")
                or manifest.parent != folder / "project" or manifest.suffix.lower() != ".tnp"):
            raise ValueError("Expected a private sequence workspace")
        raw = sys.stdin.buffer.read(_MAX_WORKER_BYTES + 1)
        if len(raw) > _MAX_WORKER_BYTES:
            raise ValueError("Oversized sequence request")
        request = io.strict_json(raw)
        steps = request["steps"]
        if (request.keys() != {"revision", "steps"} or not _digest(request["revision"])
                or not isinstance(steps, list) or not 1 <= len(steps) <= _MAX_STEPS
                or any(row.keys() != {"id", "operations"} or not _valid_id(row["id"]) for row in steps)):
            raise ValueError("Expected bounded sequence steps")
        # This process only stages a private clone. A crash discards the
        # whole preview; the coordinator always syncs the real project.
        token = io._sequence_scratch.set(folder)
        try:
            result = _run_steps(manifest, folder, request["revision"], steps)
        finally:
            io._sequence_scratch.reset(token)
    except io.TaskError as error:
        result = dict(success=False, code=error.code, **error.details)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        result = dict(success=False, code="sequence_step_failed")
    sys.stdout.buffer.write(_encode(result))
    return 0 if result["success"] else 1


def stage(snapshot, steps, work_dir):
    """Return the original absolute path to final bytes map and public step summaries."""
    step_id = steps[0]["id"]
    try:
        folder = io.regular(work_dir, exists=False)
        if not folder.is_dir() or folder.is_relative_to(snapshot.root) or folder.is_relative_to(io.SKILL):
            raise io.TaskError("sequence_work_dir", "Choose an existing work directory outside the source and skill")
        with TemporaryDirectory(prefix=".sequence-", dir=folder) as start:
            base = Path(start)
            clone = base / "project"
            for directory in snapshot.inventory[2:]:
                (clone / directory.relative_to(snapshot.root)).mkdir(parents=True, exist_ok=True)
            _original(snapshot, clone)
            manifest = clone / snapshot.manifest.name
            _original(snapshot)
            pinned = {path.relative_to(snapshot.root).as_posix(): digest for path, digest in snapshot.hashes.items()}
            result = _run_worker(manifest, base, _clone_revision(manifest, pinned), steps)
            _, _, pages, devices = snapshot.inventory
            inventory = (clone, {"path": manifest.name}, clone / pages.relative_to(snapshot.root),
                         clone / devices.relative_to(snapshot.root))
            step_id = steps[-1]["id"]
            staged, hashes = {}, {}
            for path, raw in _sources(_inventory(*inventory, check_files=False)):
                relative = path.relative_to(clone)
                target = io.regular(snapshot.root / relative, exists=False)
                digest = io.sha(raw)
                hashes[relative.as_posix()] = digest
                if target not in snapshot.hashes and target.exists():
                    raise io.TaskError("sequence_source_changed", "An original target changed")
                if digest != snapshot.hashes.get(target):
                    staged[target] = raw
            if pinned.keys() - hashes.keys() or result["revision"] != _clone_revision(manifest, hashes):
                raise io.TaskError("sequence_source_changed", "The isolated sources differ from the worker readback")
            _original(snapshot)
            return staged, result["summaries"]
    except io.TaskError as error:
        details = {key: error.details[key] for key in ("stepId", "phase", "operationIndex", "conflictingStepId")
                   if key in error.details}
        details.setdefault("stepId", step_id)
        raise io.TaskError(error.code, "The isolated workflow sequence was rejected", **details) from None
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        raise io.TaskError("sequence_step_failed", "The isolated workflow sequence could not be verified",
                           stepId=step_id) from None


if __name__ == "__main__":
    raise SystemExit(_worker_main())
