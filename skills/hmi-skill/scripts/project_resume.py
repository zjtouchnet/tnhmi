"""Read the current project and private checkpoint without replaying a save."""
import os
import re
from types import SimpleNamespace

import hmi_tasks as io
from hmi import pending_file_edit
from project_changes import Snapshot


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _report(state, next_action, **details):
    success = state in ("ready", "waiting", "applied", "undone")
    result = dict(success=success, state=state, written=False, automaticReplay=False,
                  saved=None, nextAction=next_action)
    result.update(details)
    return result, 0 if success else 3


def _blocked(code, **details):
    return _report("blocked", "inspect_checkpoint", code=code, **details)


def _busy(pending, **details):
    return _report("write_pending", "inspect_existing_writer", code=pending["code"],
                   writerState=pending["state"], **details)


def _checkpoint(folder):
    rounds = {}
    for kind in ("workflow", "sequence"):
        receipt = folder / (kind + ".receipt.json")
        undone = receipt.with_name(receipt.name + ".undone.json")
        journals = [p for p in (receipt, undone)
                    if os.path.lexists(p.with_name(p.name + ".recovery.json"))]
        if journals or any(os.path.lexists(p) for p in (receipt, undone)) or (
                kind == "workflow" and os.path.lexists(folder / "workflow.json")):
            rounds[kind] = receipt, undone, journals
    return rounds


def _saved(args, snap, kind, receipt, undone, steps_file, pin, details):
    restored = os.path.lexists(undone)
    raw = io._json_bytes(receipt)
    undo_raw = io._json_bytes(undone) if restored else None
    record = io.strict_json(raw)
    final = io.strict_json(undo_raw) if restored else record
    revision = final["integrity"]["afterRevision"]
    digest = record["planHash"]
    if not _hash(revision) or not _hash(digest):
        return _blocked("invalid_receipt", **details)
    details.update(checkpointRevision=revision, planHash=digest)
    if kind == "workflow":
        from project_workflow import Inputs, _digest, _existing, snap_from_plan
        details["workHash"] = _digest(receipt.parent / "workflow.json")
        try:
            status = _existing(args, snap, receipt)
        except io.TaskError as exc:
            if exc.code == "acceptance_failed" and revision != snap.revision:
                return _report("stale", "review_project_changes", code="project_changed", **details)
            raise
    else:
        from project_sequence import _saved as sequence_status
        status = sequence_status(args, snap, receipt, undone)
        details["workHash"] = record["workHash"]
    if not status["success"]:
        return _blocked(status["code"], **details)
    if status["projectChanged"] or revision != snap.revision:
        return _report("stale", "review_project_changes", code="project_changed", **details)

    changed = pin is not None and pin != details["workHash"]
    if kind == "workflow":
        plan_path = receipt.parent / (digest + ".plan.json")
        plan_raw = io._json_bytes(plan_path)
        if io.sha(plan_raw) != digest:
            return _blocked("plan_changed", **details)
        plan = io.strict_json(plan_raw)
        try:
            inputs = Inputs(receipt.parent, snap_from_plan(snap, plan))
            inputs.verify()
            changed = changed or inputs.stamp != plan["workflow"]["inputs"] or inputs.work_hash != details["workHash"]
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            changed = True
    elif steps_file is not None:
        changed = changed or io.sha(io._json_bytes(steps_file)) != details["workHash"]
    if io._json_bytes(receipt) != raw or (restored and io._json_bytes(undone) != undo_raw):
        return _blocked("checkpoint_changed_during_read", **details)
    details["saved"] = not restored
    if changed:
        return _report("stale", "review_changed_inputs", code="inputs_changed", **details)
    return _report(status["state"], "review_undo_result" if restored else "review_saved_result", **details)


def _workflow(snap, folder, pin, details):
    from project_workflow import Inputs
    from workflow_cycle import _attempts
    work = folder / "workflow.json"
    raw = io._json_bytes(work)
    details["workHash"] = io.sha(raw)
    if pin is not None and details["workHash"] != pin:
        return _report("stale", "review_changed_inputs", code="inputs_changed", **details)
    header = io.strict_json(raw)
    revision = header["revision"]
    if not _hash(revision):
        return _blocked("invalid_workflow_revision", **details)
    details["checkpointRevision"] = revision
    if (header["projectKey"] != snap.entry["projectKey"]
            or header["projectId"] != snap.documents[snap.manifest]["projectId"]):
        return _blocked("checkpoint_project_mismatch", **details)
    inputs = Inputs(folder, snap)
    if inputs.work_hash != details["workHash"]:
        return _report("stale", "review_changed_inputs", code="inputs_changed", **details)
    inputs.verify()
    details["saved"] = False
    if inputs.pending:
        details["pending"] = dict(total=len(inputs.pending), ready=inputs.ready[:8],
                                  unresolved=inputs.unresolved[:8])
        return _report("waiting", "review_pending_tasks", **details)
    for index, attempt in enumerate(_attempts(folder, inputs.work_hash), 1):
        if attempt["inputs"] == inputs.stamp:
            return _report("blocked", "revise_failed_inputs", code="same_failed_input",
                           correction=f"correction-{index}.json", **details)
    return _report("ready", "review_workflow_plan", **details)


def _sequence(snap, steps_file, pin, details):
    from sequence_plan import parse
    if steps_file is None:
        return _report("blocked", "locate_original_checkpoint", code="checkpoint_missing", **details)
    raw = io._json_bytes(steps_file)
    details["workHash"] = io.sha(raw)
    if pin is not None and details["workHash"] != pin:
        return _report("stale", "review_changed_inputs", code="inputs_changed", **details)
    request = io.strict_json(raw)
    steps = parse(request)
    if not _hash(request["revision"]):
        return _blocked("invalid_sequence_revision", **details)
    details["checkpointRevision"] = request["revision"]
    if request["revision"] != snap.revision:
        return _report("stale", "review_project_changes", code="project_changed", **details)
    if io._json_bytes(steps_file) != raw:
        return _report("stale", "review_changed_inputs", code="inputs_changed", **details)
    return _report("ready", "review_sequence_plan", saved=False, steps=len(steps), **details)


def run(project, work_dir, *, steps_file=None, work_hash=None):
    """Read-only resume summary. A status result never authorizes the next write."""
    details = {}
    try:
        if work_hash is not None and not _hash(work_hash):
            return _blocked("invalid_work_hash")
        root, manifest, _, _ = io.source_root(project)
        folder = io.regular(work_dir, exists=False)
        if not folder.is_dir() or folder.is_relative_to(root) or folder.is_relative_to(io.SKILL):
            return _blocked("invalid_work_dir")
        rounds = _checkpoint(folder)
        if len(rounds) > 1 or ("workflow" in rounds and steps_file is not None):
            return _blocked("ambiguous_checkpoint")
        args = SimpleNamespace(command="resume", action="status", project=project, plan_hash=None)
        pending = pending_file_edit(args)
        if rounds:
            kind, (receipt, undone, journals) = next(iter(rounds.items()))
            details["kind"] = kind
            if journals:
                if len(journals) != 1:
                    return _blocked("ambiguous_journal", **details)
                inspected = io.recover_files(manifest, journals[0])
                if not inspected["success"]:
                    return _report("write_pending", "inspect_existing_writer_or_journal",
                                   code=inspected["code"], **details)
                return _report("write_pending", "review_recovery", journalState=inspected["state"],
                               journalAction="undo" if journals[0] == undone else "save", **details)
        if pending:
            return _busy(pending, **details)
        if not rounds and steps_file is None:
            return _report("blocked", "locate_original_checkpoint", code="checkpoint_missing")
        kind = details.setdefault("kind", "sequence")
        receipt = folder / (kind + ".receipt.json")
        undone = receipt.with_name(receipt.name + ".undone.json")
        has_receipt, has_undo = map(os.path.lexists, (receipt, undone))
        snap = Snapshot(manifest)
        details["revision"] = snap.revision
        if has_receipt:
            result = _saved(args, snap, kind, receipt, undone, steps_file, work_hash, details)
        elif has_undo:
            result = _blocked("invalid_undo_receipt", **details)
        elif kind == "workflow":
            result = _workflow(snap, folder, work_hash, details)
        else:
            result = _sequence(snap, steps_file, work_hash, details)
        pending = pending_file_edit(args)
        if pending:
            return _busy(pending, kind=kind)
        snap.verify(snap.hashes)
        if ((has_receipt, has_undo) != tuple(map(os.path.lexists, (receipt, undone)))
                or rounds != _checkpoint(folder)):
            return _blocked("checkpoint_changed_during_read", kind=kind)
        return result
    except io.TaskError as exc:
        if exc.code == "stale_workspace":
            return _report("stale", "review_project_changes", code="project_changed", **details)
        return _blocked(exc.code, **details)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return _blocked("inspect_checkpoint_files", **details)
