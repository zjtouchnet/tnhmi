"""Advance one pinned objective until it needs a worker, clarification or sign-off."""
import subprocess
from pathlib import Path
from types import SimpleNamespace

import hmi_tasks as io
import project_workflow as flow
from hmi import file_sha256, pending_file_edit, verify_project
from project_changes import Snapshot
from workflow_dispatch import batches, repair_tasks


def _attempts(folder, work_hash):
    # Immutable entries allow interruption and re-entry without resetting the budget.
    attempts = []
    for index in range(1, 4):
        path = folder / f"correction-{index}.json"
        if not io.regular(path, exists=False).exists():
            break
        entry = io.read_json(path)
        if entry["workHash"] != work_hash:
            raise io.TaskError("work_changed", "Use the original task list")
        attempts.append(entry)
    return attempts


def _feedback(folder, inputs, failure, attempts):
    affected = repair_tasks(inputs.tasks, failure)
    if not affected:
        return failure
    if inputs.object_operations:
        # Object edits are generated inline. Workers cannot override them with sidecars.
        return flow._problem("revise_operations", failure=failure, affected=affected)
    inputs.verify()
    if len(attempts) >= 3:
        return flow._problem("correction_limit", failure=failure, affected=affected)
    attempt = len(attempts) + 1
    entry = dict(workHash=inputs.work_hash, inputs=inputs.stamp, failure=failure,
                 affected=affected, attempt=attempt)
    io.write_new(folder / f"correction-{attempt}.json", flow._encode(entry))
    return dict(success=False, state="needs_correction", written=False, automaticReplay=False,
                attempt=attempt, failure=failure, affected=affected,
                **batches(inputs.tasks, affected, []))


def _artifacts(native, report, folder):
    """Accept only fresh renders and a build bound to this native report."""
    checks = native["details"]["details"]["checks"]
    render = checks["renderAllPages"]
    release = checks["releaseBuild"]
    if render["passed"] is not True or release["passed"] is not True:
        raise ValueError("Incomplete native verification")

    def artifact(path, parent):
        file = io.regular(Path(path))
        if not file.is_relative_to(parent) or not file.stat().st_size:
            raise ValueError("Native artifact does not match the report")
        return file.relative_to(folder).as_posix(), file.read_bytes()

    build = report.parent / "project.xdp"
    package, data = artifact(build, report.parent)
    if io.sha(data) != release["evidence"]["artifactSha256"]:
        raise ValueError("Build hash mismatch")
    pages = []
    for row in render["evidence"]["pages"]:
        if row["passed"] is not True:
            raise ValueError("Page did not render")
        image, data = artifact(row["imagePath"], report.parent / "pages")
        # Qt hashes QImage pixels, not the compressed PNG. Keep the two digests distinct.
        if (data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR"
                or int.from_bytes(data[16:20], "big") != row["width"]
                or int.from_bytes(data[20:24], "big") != row["height"]
                or data[-8:] != b"IEND\xaeB\x60\x82"):
            raise ValueError("Render does not match the reported image size")
        if len(pages) < 8:
            pages.append(dict(pageId=row["pageId"], imagePath=image, pngSha256=io.sha(data),
                              pixelSha256=row["sha256"]))
    if not pages:
        raise ValueError("Missing rendered pages")
    return package, dict(status="ready", total=len(render["evidence"]["pages"]), pages=pages)


def verify_saved(args, snap, result, receipt, receipt_hash, undo_hash, pinned):
    """Check existing evidence before and after native QA. Never stage or commit."""
    if args.designer is None:
        return flow._problem("designer_required")
    undone = receipt.with_name(receipt.name + ".undone.json")
    evidence = dict(pinned)
    evidence[receipt] = receipt_hash
    if undo_hash is not None:
        evidence[receipt.with_name(receipt.name + ".undo.json")] = undo_hash
    evidence[undone] = None
    for path in (receipt, undone):
        evidence[path.with_name(path.name + ".recovery.json")] = None

    def checkpoint():
        for path, expected in evidence.items():
            file = io.regular(path, exists=False)
            if (file_sha256(io.regular(file)) if file.exists() else None) != expected:
                raise io.TaskError("checkpoint_changed", "Review the saved workflow before verification")

    checkpoint()
    return _finish(args, receipt.parent, snap.manifest, result, snapshot=snap, checkpoint=checkpoint)


def _finish(args, folder, manifest, result, *, snapshot=None, checkpoint=None):
    outcome = _verify_result(args, folder, manifest, result, snapshot, checkpoint)
    if outcome.get("state") == "verification_failed" and outcome.get("saved"):
        if getattr(args, "work_hash", None):
            outcome["workHash"] = args.work_hash
        outcome.update(nextAction="review_then_verify_saved", automaticReplay=False)
    if outcome.get("success") and outcome.get("templateRound", {}).get("pending"):
        outcome.update(state="partial", allRequestedResolved=False)
    return outcome


def _verify_result(args, folder, manifest, result, snapshot=None, checkpoint=None):
    if not result.get("success") or result.get("state") != "applied":
        return result
    # The project is already saved. Never retry the write because a renderer failed.
    result.update(saved=True, verification="offline", automaticReplay=False)
    if args.designer is None:
        return result
    result.update(success=False, state="verification_failed", verification="designer",
                  preview=dict(status="incomplete"))
    try:
        revision = result["integrity"]["afterRevision"] if result["written"] else result["revision"]
        snap = snapshot if snapshot is not None else Snapshot(manifest)
        if snap.revision != revision or pending_file_edit(args):
            return dict(result, code="project_changed_after_save")
        native = verify_project(SimpleNamespace(project=manifest, designer=args.designer, output=folder,
                                                build=True, timeout=180, require_pipe_joins=False))
        report = io.regular(native["report"])
        result["report"] = report.relative_to(folder).as_posix()
        if not native["success"]:
            # Keep the stable outer error. Don't relay native paths, free-form diagnostics
            # or infer a lock owner from a combined create/lock/copy error.
            code = native.get("details", {}).get("errorCode")
            if code in ("agent_quality_source_busy", "agent_quality_clean_room_failed",
                        "agent_quality_source_invalid", "agent_quality_workspace_failed"):
                result["nativeCode"] = code
            return dict(result, code="designer_rejected")
        build, preview = _artifacts(native, report, folder)
        snap.verify(snap.hashes)
        if checkpoint is not None:
            checkpoint()
        if pending_file_edit(args):
            return dict(result, code="project_busy")
        return dict(result, state="verified", success=True, build=build, preview=preview,
                    designerSha256=native["designerSha256"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return dict(result, code="verify_saved_project")


def advance(args, folder, manifest):
    """Use the same preflight and commit path as a reviewed manual plan."""
    if not args.work_hash or args.plan_hash is not None:
        return flow._problem("require_work_hash")
    try:
        if flow._digest(folder / "workflow.json") != args.work_hash:
            return flow._problem("work_changed")
        options = dict(vars(args), work_hash=None, pinned_work=args.work_hash, designer=None)
        apply = SimpleNamespace(**dict(options, action="apply"))
        if io.regular(folder / "workflow.receipt.json", exists=False).exists():
            return _finish(args, folder, manifest, flow.run(apply))
        snap = Snapshot(manifest)
        inputs = flow.Inputs(folder, snap)
        if inputs.work_hash != args.work_hash:
            return flow._problem("work_changed")
        if inputs.pending:
            batch = batches(inputs.tasks, inputs.pending, inputs.unresolved)
            inputs.verify()
            snap.verify(snap.hashes)
            return dict(success=True, state="dispatch" if batch["dispatch"] else "clarify",
                        revision=snap.revision, written=False, **batch)
        attempts = _attempts(folder, args.work_hash)
        for attempt in attempts:
            if attempt["inputs"] == inputs.stamp:
                return flow._problem("same_failed_input", affected=attempt["affected"],
                                     attempt=attempt["attempt"], failure=attempt["failure"])
        plan = flow.run(SimpleNamespace(**dict(options, action="plan", pinned_inputs=inputs.stamp)))
        if not plan["success"]:
            return _feedback(folder, inputs, plan, attempts)
        apply.plan_hash = plan["planHash"]
        apply.expected_impact = plan["changeImpact"]["fingerprint"]
        result = flow.run(apply)
        return _finish(args, folder, manifest, result)
    except io.TaskError as exc:
        return flow._problem(exc.code, **{k:v for k,v in exc.details.items() if k=="taskId"})
    except (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError):
        return flow._problem("inspect_workflow_inputs")
