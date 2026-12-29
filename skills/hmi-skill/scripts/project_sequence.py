"""Run a revision-pinned sequence of object workflows as one project edit."""
from copy import copy

import hmi_tasks as io
from hmi import pending_file_edit
from project_changes import Snapshot
from project_workflow import _encode, _problem
import sequence_plan
import sequence_transaction
import workflow_delta
from workflow_sequence import stage


def _receipt(path, snap, kind):
    row = io.read_json(path)
    if (not isinstance(row, dict) or row.get("success") is not True or row.get("kind") != kind
            or row.get("project") != snap.entry["projectKey"]):
        raise io.TaskError("invalid_sequence_receipt", "Check the project and private work directory")
    return row


def _summary(row):
    return dict(planHash=row["planHash"], workHash=row["workHash"], files=len(row["files"]),
                integrity=row["integrity"], steps=row["steps"], changeImpact=row["changeImpact"])


def _saved(args, snap, receipt, undone):
    row, _, receipt_raw, _ = sequence_transaction.read_bound(snap, receipt)
    if args.plan_hash is not None and args.plan_hash != row["planHash"]:
        return _problem("plan_changed")
    if undone.exists():
        restored = _receipt(undone, snap, "hmi-sequence-undo")
        if (restored["planHash"] != row["planHash"] or restored["workHash"] != row["workHash"]
                or restored["integrity"]["afterRevision"] != row["integrity"]["beforeRevision"]):
            return _problem("invalid_undo_receipt")
        return dict(success=args.action in ("undo", "status"), state="undone", written=False,
                    automaticReplay=False, projectChanged=snap.revision != restored["integrity"]["afterRevision"])
    if args.action == "undo":
        digest = io.sha(receipt_raw)

        def verify():
            if io.sha(io._json_bytes(receipt)) != digest:
                raise io.TaskError("inputs_changed", "Receipt changed during undo")

        saved = sequence_transaction.undo(snap, receipt, verify)
        return dict(success=True, state="undone", written=True, automaticReplay=False,
                    planHash=row["planHash"], integrity=saved["integrity"], files=len(saved["files"]))
    changed = snap.revision != row["integrity"]["afterRevision"]
    if args.action != "status":
        if args.action not in ("advance", "verify-saved"):
            return _problem("sequence_already_saved")
        if changed:
            return _problem("already_saved_project_changed")
        if io.sha(io._json_bytes(args.steps_file)) != row["workHash"]:
            return _problem("already_saved_inputs_changed")
    snap.verify(snap.hashes)
    result = dict(_summary(row), success=True, state="applied", written=False, revision=snap.revision,
                  automaticReplay=False, projectChanged=changed, readback=not changed)
    if args.action == "verify-saved":
        from workflow_cycle import verify_saved
        return verify_saved(args, snap, result, receipt, io.sha(receipt_raw), row["undoSha256"],
                            {args.steps_file: row["workHash"]})
    return result


def _execute(args, snap, folder, receipt):
    raw = io._json_bytes(args.steps_file)
    request = io.strict_json(raw)
    steps = sequence_plan.parse(request)
    if request["revision"] != snap.revision:
        return _problem("stale_workspace")
    staged, summaries = stage(snap, steps, folder)
    proposed = copy(snap)
    proposed.documents = snap.overlay(staged)
    integrity = snap.compare(staged)
    impact = workflow_delta.compare(snap, proposed)
    # Bind the exact request, all project bytes and semantic changes. Never
    # commit an editable cached patch or a temporary project's filesystem paths.
    work_hash = io.sha(raw)
    plan_hash = io.sha(_encode(dict(work=work_hash, before=snap.revision,
                                     after=integrity["afterRevision"], impact=impact["fingerprint"])))
    if args.plan_hash is not None and args.plan_hash != plan_hash:
        return _problem("plan_changed")

    def verify_inputs():
        if io._json_bytes(args.steps_file) != raw:
            raise io.TaskError("inputs_changed", "Sequence input changed")

    def readback():
        current = Snapshot(snap.manifest)
        if (current.revision != integrity["afterRevision"]
                or workflow_delta.compare(snap, current) != impact):
            raise io.TaskError("sequence_readback_changed", "Saved project differs from staged sequence")
        # The shared writer revalidates all bytes after this callback.
        verify_inputs()

    verify_inputs()
    if pending_file_edit(args):
        return _problem("project_busy")
    details = dict(planHash=plan_hash, workHash=work_hash, changeImpact=impact, steps=summaries)
    if args.action == "plan" or not staged:
        snap.verify(snap.hashes)
        return dict(details, success=True, state="planned" if staged else "unchanged",
                    written=False, files=len(staged), integrity=integrity, revision=snap.revision)
    saved = sequence_transaction.commit(snap, staged, receipt, details, verify_inputs, readback)
    return dict(_summary(saved), success=True, state="applied", written=True,
                readback=True, revision=integrity["afterRevision"], automaticReplay=False)


def run(args):
    from sequence_cache import session
    with session():
        return _run(args)


def _run(args):
    try:
        root, manifest, _, _ = io.source_root(args.project)
        folder = io.regular(args.work_dir, exists=False)
        if (not folder.is_dir() or folder.is_relative_to(root) or folder.is_relative_to(io.SKILL)):
            return _problem("invalid_work_dir")
        if args.action == "verify-saved" and not args.plan_hash:
            return _problem("pin_saved_plan")
        if (args.action in ("plan", "advance", "verify-saved")) != (args.steps_file is not None):
            return _problem("invalid_sequence_input")
        if args.repair and args.action != "recover":
            return _problem("invalid_repair")
        receipt = io.regular(folder / "sequence.receipt.json", exists=False)
        undone = io.regular(folder / "sequence.receipt.json.undone.json", exists=False)
        if args.action == "recover":
            choices = [p for p in (receipt, undone)
                       if io.regular(p.with_name(p.name + ".recovery.json"), exists=False).exists()]
            if len(choices) != 1:
                return _problem("missing_or_ambiguous_journal")
            return io.recover_files(manifest, choices[0], repair=args.repair)
        snap = Snapshot(manifest)
        if receipt.exists():
            result = _saved(args, snap, receipt, undone)
        elif undone.exists():
            return _problem("invalid_undo_receipt")
        elif args.action in ("status", "undo", "verify-saved"):
            return _problem("not_saved")
        else:
            result = _execute(args, snap, folder, receipt)
        if args.action == "advance":
            from workflow_cycle import _finish
            return _finish(args, folder, manifest, result)
        return result
    except io.TaskError as exc:
        return _problem(exc.code, **{k:v for k,v in exc.details.items()
                                   if k in ("stepId","taskId","operationIndex","reasons","phase","conflictingStepId")})
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        return _problem("invalid_sequence_or_project")
