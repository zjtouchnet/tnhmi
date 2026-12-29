"""Prepare an ordinary reversible HMI file round for a generated Lua prefix or one named function.

The original spec names the participating pages. Never discover targets by
similarity, replace a page, run project code, apply the plan or replay a save.
"""
import argparse
import json
import os
from types import SimpleNamespace
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import hmi_tasks as io
from file_round import _lua_patch
from project_builder import check_actions, cycle_device, expand_cycle_inputs, identifier, require
from project_changes import Snapshot
from hmi import pending_file_edit


def shared_source(path):
    require(path.suffix.lower() == ".lua", "Use a shared .lua source")
    text = io._json_bytes(path).decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    require(text.strip() and "{{cid:" not in text, "Expected nonempty resolved Lua source")
    return text.strip("\n") + "\n"


def _status_project(project, plan, receipt):
    """Only a read-only check may start at the private round directory."""
    root = Path(os.path.abspath(project))
    if root != plan.parent or root != receipt.parent:
        return project
    # A generated child must match the plan's absolute project key. Do not
    # follow links, descend recursively or read any other project's data.
    import stat
    key = io.read_json(plan)["projectKey"]
    match = None
    with os.scandir(root) as entries:
        for i, item in enumerate(entries):
            require(i < 256, "Large workspace. Specify the original project directory directly.")
            require(not item.name.lower().endswith(".tnp"),
                    "Keep the plan and receipt outside the project")
            if not item.is_dir(follow_symlinks=False):
                continue
            if os.name == "nt" and (item.stat(follow_symlinks=False).st_file_attributes
                                    & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            candidate = Path(item.path)/"project.tnp"
            if not os.path.lexists(candidate):
                continue
            manifest = io.regular(candidate)
            if io.project_key(manifest) == key:
                require(match is None, "Ambiguous project key")
                match = manifest.parent
    require(match is not None, "No matching generated child. Specify the original project directory.")
    return match


def _checkpoint(project, plan, receipt):
    """Read a private plan and its optional receipts, without repairing or writing."""
    pending = pending_file_edit(SimpleNamespace(project=project, command="resume"))
    require(not pending, "Project write pending. Inspect the existing writer before resuming.")
    undo = receipt.with_name(receipt.name+".undone.json")
    for path in (receipt, undo):
        require(not os.path.lexists(path.with_name(path.name+".recovery.json")),
                "Pending journal. Inspect hmi.py recover with the corresponding receipt.")
    return (io._json_bytes(plan), *(io._json_bytes(p) if os.path.lexists(p) else None
                                    for p in (receipt, undo)))


class RevisionMismatch(ValueError):
    """The shared scripts alone cannot establish that the project still matches."""


def _inspect(snap, checkpoint, edit, pending, unchanged, function=None):
    """Prove both revisions from actual files, including locally retained suffixes."""
    raw, saved, undone = checkpoint
    plan = io.strict_json(raw)
    require(undone is None or saved is not None, "Missing save receipt")
    applied = saved is not None and undone is None
    require(isinstance(plan, dict) and plan.get("projectKey") == snap.entry["projectKey"]
            and plan.get("projectId") == snap.documents[snap.manifest]["projectId"],
            "Plan belongs to another project")
    files = plan["files"]
    require(isinstance(files, list) and 1 <= len(files) <= 256, "Invalid shared plan size")
    shared = bool(function) or len(files) > 32
    keys = {"projectKey","projectId","revision","files"}
    if function:
        keys.add("sharedLuaFunction")
        require(plan.get("sharedLuaFunction") == dict(name=function, change=edit), "Shared function changed")
    elif shared:
        keys.add("sharedLuaPrefix")
        require(plan.get("sharedLuaPrefix") == edit, "Shared sources changed")
    require(set(plan) == keys, "Expected a standalone shared Lua plan")
    before, after = snap.hashes.copy(), snap.hashes.copy()
    inverse = dict(edit, oldText=edit["newText"], newText=edit["oldText"])
    paths = {f["path"] for f in pending}
    targets = {}
    available = {"pages/"+code+".lua" for code in unchanged} if applied else paths
    file_keys = {"path","expectedSha256"} if shared else {"path","expectedSha256","changes"}
    size = 0
    for item in files:
        require(set(item) == file_keys, "Invalid shared Lua file entry")
        key = item["path"]
        require(key in available and key not in targets and
                (shared or item.get("changes") == [edit]), "Check planned scripts and original sources")
        path = snap.root/key
        updated, _ = _lua_patch(snap.documents[path], [inverse if applied else edit], False, None)
        size += len(snap.documents[path]) + len(updated)
        require(size <= io.MAX_BYTES * 2, "Selected sources exceed the batch size limit")
        (before if applied else after)[path] = io.sha(updated)
        require(before[path] == item["expectedSha256"], "Shared script changed: "+key)
        targets[key] = (before[path], after[path])
    require(not paths if applied else paths == targets.keys(), "Unexpected partial save")
    initial, final = snap.digest(before), snap.digest(after)
    if plan["revision"] != initial:
        raise RevisionMismatch(
            "Project changed since planning. Script hashes match but the project revision differs. "
            "A new plan cannot verify this save. Review intervening edits.")
    digest = io.sha(raw)
    for data, kind, start, end in ((saved,"apply",initial,final), (undone,"undo",final,initial)):
        if data is None:
            continue
        record = io.strict_json(data)
        require(isinstance(record, dict) and record.get("success") is True
                and record["kind"] == "hmi-file-"+kind
                and record["project"] == plan["projectKey"] and record["planHash"] == digest
                and record["integrity"]["beforeRevision"] == start
                and record["integrity"]["afterRevision"] == end, "Receipt does not match this round")
        rows = record["files"]
        values = {row["path"]:(row["before"],row["after"]) for row in rows}
        require(len(rows) == len(targets) and values == targets, "Mismatched file evidence")
        if undone is not None and kind == "apply":
            targets = {k:(b,a) for k,(a,b) in targets.items()}
    state = "applied" if applied else "undone" if undone is not None else "planned"
    return dict(success=True, state=state, saved=applied, planHash=digest, files=len(files))


def prepare(project, spec_path, before, after, output, *, check_local=False, status_receipt=None,
            function=None):
    spec = io.read_json(spec_path)
    if check_local is None:  # The read-only resume shortcut infers the named cycle contract.
        check_local = isinstance(spec.get("cycle"), dict) and "localPoints" in spec["cycle"]
    old, new = shared_source(before), shared_source(after)
    require(old != new, "Identical shared Lua inputs")
    if "sharedLua" in spec:
        require(spec["sharedLua"].replace("\r\n", "\n").replace("\r", "\n").strip("\n")+"\n" == old,
                "Original spec does not match --before")
    if status_receipt is not None:
        status_receipt = io.regular(status_receipt, exists=False)
        output = io.regular(output)
        require(status_receipt != output, "Use a separate receipt path")
        project = _status_project(project, output, status_receipt)
        checkpoint = _checkpoint(project, output, status_receipt)
        saved_scope = io.strict_json(checkpoint[0]).get("sharedLuaFunction")
        if function is None and isinstance(saved_scope, dict):
            function = saved_scope["name"]
    if function is not None:
        from lua_function import locate, validate
        original, _ = locate(old, function)
        replacement = new.rstrip("\n")
        validate(function, original, replacement)
        require(old.count(original) == 1, "Ambiguous function in original source")
        new = old.replace(original, replacement)
    snap = Snapshot(project)
    root = snap.root
    manifest = snap.documents[snap.manifest]
    project_id = "project." + identifier(spec["name"])
    require(manifest.get("projectId") == project_id and manifest["paths"]["pages"] == "pages"
            and manifest["paths"]["devices"] == "device", "Wrong generated project or paths")
    spec = expand_cycle_inputs(spec, check_local=check_local)
    spec, device, _ = cycle_device(spec)
    require(snap.documents.get(root/"device/local_hmi.json") == device,
            "Local point definitions changed. Review Lua addresses before replanning.")
    cycle = None
    if "cycle" in spec:
        from local_cycle import compile_cycle
        cycle = compile_cycle(dict(spec, sharedLua=new), device, check_local=check_local).rstrip("\n")+"\n"
    require(not io.regular(output, exists=False).is_relative_to(root), "Keep the plan outside the project")
    pages = spec["pages"]
    require(isinstance(pages, list) and 1 <= len(pages) <= 256, "Use one round of 1..256 generated pages")
    seen, files, unchanged, conflicts = set(), [], [], []
    if function:
        old, new = original, replacement
    edit = dict(op="replaceText", oldText=old, newText=new)
    total = 0
    for item in pages:
        code = identifier(item["page"]["ui_code"])
        require(code.casefold() not in seen, "Duplicate page " + code)
        seen.add(code.casefold())
        path = root/"pages"/(code+".lua")
        raw = snap.documents.get(path)
        ui = snap.documents.get(path.with_suffix(".tui"))
        if not isinstance(raw, bytes) or not ui or ui.get("ui_code") != code:
            conflicts.append(code)
            continue
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        # Never guess the boundary between a shared prefix and a local override.
        if function:
            try:
                current, _ = locate(text, function)
            except ValueError:
                conflicts.append(code)
                continue
            if current not in (old, new) or (cycle and
                    (text.count(cycle) != 1 or text.index(cycle) < text.index(current)+len(current))):
                conflicts.append(code)
                continue
        elif text in (old, new):
            current = text
        elif text.startswith(old) != text.startswith(new):
            current = old if text.startswith(old) else new
        else:
            conflicts.append(code)
            continue
        if cycle and not function and not text[len(current):].lstrip("\n").startswith(cycle):
            conflicts.append(code)
            continue
        if current == new:
            unchanged.append(code)
            continue
        updated, _ = _lua_patch(raw, [edit], False, None)
        total += len(raw) + len(updated)
        require(total <= io.MAX_BYTES * 2, "Selected sources exceed the batch size limit")
        design = item.get("design", {})
        if design.get("actions"):
            check_actions(design, updated.decode("utf-8-sig"), {key for key, _ in design["actions"]})
        files.append(dict(path=path.relative_to(root).as_posix(), expectedSha256=snap.hashes[path]))
    if status_receipt is not None:
        require(not conflicts, "Review changed pages: " + ", ".join(conflicts[:8]))
        require(not io.regular(status_receipt, exists=False).is_relative_to(root),
                "Keep the receipt outside the project")
        result = _inspect(snap, checkpoint, edit, files, unchanged, function)
        snap.verify(snap.hashes)
        require(checkpoint == _checkpoint(project, output, status_receipt),
                "Checkpoint changed during verification")
        return dict(result, revision=snap.revision, projectWritten=False, automaticReplay=False,
                    planWritten=False, checkpointVerified=True, businessVerified=False)
    snap.verify(snap.hashes)
    summary = dict(revision=snap.revision, projectWritten=False, automaticReplay=False,
                   alreadyCurrent=unchanged, businessVerified=False)
    if conflicts:
        return dict(summary, success=False, state="review", conflicts=conflicts)
    if not files:
        return dict(summary, success=True, state="already_current", planWritten=False,
                    checkpointVerified=False,
                    detail="Scripts already match. No plan created. This does not verify a save. "
                           "Use the original plan with --status-receipt once. Respect any review result.")
    plan = dict(projectKey=snap.entry["projectKey"], projectId=project_id, revision=snap.revision, files=files)
    if function:
        plan["sharedLuaFunction"] = dict(name=function, change=edit)
    elif len(files) > 32:
        plan["sharedLuaPrefix"] = edit
    else:
        for entry in files:
            entry["changes"] = [edit]
    data = json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    require(len(data) <= io.MAX_BYTES, "Plan exceeds the file-round limit")
    io.write_new(output, data)
    return dict(summary, success=True, state="prepared", planWritten=True, planHash=io.sha(data),
                targets=[f["path"] for f in files])


def _acceptance_scope(state):
    """What a static checkpoint can and cannot establish. No project code runs."""
    if state == "applied":
        return dict(verified=["plan and receipt", "project revision", "target script hashes and replacements"],
                    remaining=["business rules and boundary cases", "designer open and runtime actions",
                               "cross-page feedback, displays and restart behavior"])
    verified, next_check = {
        "planned": (["plan and pre-save revision"], "review proposed changes and authorization"),
        "undone": (["plan, save and undo receipts", "restored revision"], "confirm intended rollback"),
        "review": ([], "resolve the checkpoint discrepancy before any further save"),
    }[state]
    return dict(verified=verified, remaining=[next_check, "business behavior and native runtime"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    for key in ("spec", "before", "after", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--function", help="Match exactly one top-level function. --before is the full "
                                             "source and --after contains just its replacement.")
    parser.add_argument("--check-local", action="store_true",
                        help="Check literal state fields in updated named local cycles.")
    parser.add_argument("--status-receipt", type=Path,
                        help="Only inspect the existing --output plan and the specified receipt (may be absent)")
    args = parser.parse_args()
    try:
        result = prepare(args.project, args.spec, args.before, args.after, args.output,
                         check_local=args.check_local, status_receipt=args.status_receipt, function=args.function)
    except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError) as error:
        result = dict(success=False, projectWritten=False, automaticReplay=False, error=str(error)[:400])
        if args.status_receipt is not None:
            result.update(state="review", saved=None, checkpointVerified=False,
                          businessVerified=False, planWritten=False, retryable=False,
                          nextAction="Stop and report unverified save. Preserve manual edits and "
                                     "original evidence. Do not replan or replay this round.")
    if args.status_receipt is not None:
        result["acceptance"] = _acceptance_scope(result["state"])
        result["runtimeVerified"] = False
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
