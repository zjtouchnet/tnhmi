"""Commit and undo the final source bytes of one reviewed workflow sequence."""

import base64
import json
import os
from pathlib import Path
import re

import hmi_tasks as io
from file_round import _check_handlers, _check_lua
from workflow_merge import _path


MAX_FILES = 256
MAX_SOURCE_BYTES = 2 * io.MAX_BYTES
MAX_UNDO_BYTES = 4 * io.MAX_BYTES
COMMIT_KIND = "hmi-sequence-commit"
UNDO_KIND = "hmi-sequence-undo"


def _sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _encode(value, limit):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    if len(raw) > limit:
        raise io.TaskError("input_too_large", "Sequence record exceeds its size limit")
    return raw


def _read(path, limit):
    with io.regular(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise io.TaskError("input_too_large", "Sequence input exceeds its size limit")
    return raw


def _receipt(snapshot, path):
    path = io.regular(path, exists=False)
    if path.name != "sequence.receipt.json" or path.is_relative_to(snapshot.root) or path.is_relative_to(io.SKILL):
        raise io.TaskError("invalid_output", "Use sequence.receipt.json in a private work directory outside the project and skill")
    return path


def _target(snapshot, name, spellings):
    _path(name, "sequence", spellings)
    root = snapshot.root
    path = io.regular(root / name, exists=False)
    page_root = snapshot.inventory[2]
    template_root = root / ".tn-ai/templates"
    suffix = path.suffix.lower()
    if not (path == snapshot.manifest or name == "simulation.json"
            or (path.is_relative_to(page_root) and suffix in (".tui", ".lua"))
            or (path.parent in (snapshot.devices, template_root) and suffix == ".json")):
        raise io.TaskError("invalid_target", "Unexpected sequence file: " + name)
    if not path.parent.is_dir() and path.parent != template_root:
        raise io.TaskError("invalid_target", "Use an existing native source directory: " + name)
    # Path equality can hide case aliases on Windows. Check every existing component.
    parent = root
    for part in path.relative_to(root).parts:
        if parent.is_dir():
            found = [p.name for p in parent.iterdir() if p.name.casefold() == part.casefold()]
            if found and found != [part]:
                raise io.TaskError("path_alias", "Source path spelling changed: " + name)
        parent /= part
    return path


def _record_file(name, before, after):
    return dict(path=name, before=io.sha(before) if before is not None else None,
                after=io.sha(after) if after is not None else None)


def _revision(snapshot, expected):
    if snapshot.revision != expected:
        raise io.TaskError("stale_project", "Project revision changed. Refresh the project before continuing")
    snapshot.verify(snapshot.hashes)


def _call(callback):
    if callback is not None and callback() is False:
        raise io.TaskError("verification_failed", "Sequence verification failed")


def _remove_empty_folders(created):
    for path, info in reversed(created):
        # Remove only our own empty folder from an unsuccessful commit.
        try:
            if io.regular(path, exists=False).is_dir() and os.path.samestat(path.stat(), info):
                path.rmdir()
        except (io.TaskError, OSError):
            pass


def commit(snapshot, staged, receipt, result, verify_inputs, verify_saved):
    """Validate the final source overlay and publish one guarded receipt."""
    from hmi import check

    receipt = io.output_path(_receipt(snapshot, receipt), snapshot.root)
    if not isinstance(result, dict) or not all(_sha256(result.get(key)) for key in ("planHash", "workHash")):
        raise io.TaskError("invalid_receipt", "Sequence result requires planHash and workHash")
    if not 1 <= len(staged) <= MAX_FILES:
        raise io.TaskError("invalid_target", "Use 1..256 sequence files")
    total = 0
    targets, originals, files, spellings, changes = [], [], [], {}, {}
    manifest = snapshot.documents[snapshot.manifest]
    template_root = snapshot.root / ".tn-ai/templates"
    for staged_path, raw in sorted(staged.items(), key=lambda item: str(item[0])):
        if not isinstance(staged_path, Path) or not staged_path.is_absolute() or not staged_path.is_relative_to(snapshot.root):
            raise io.TaskError("invalid_target", "Sequence outputs must be absolute native source paths")
        name = staged_path.relative_to(snapshot.root).as_posix()
        path = _target(snapshot, name, spellings)
        if not isinstance(raw, bytes):
            raise io.TaskError("invalid_target", "Sequence writes require source bytes: " + name)
        total += len(raw)
        if total > MAX_SOURCE_BYTES:
            raise io.TaskError("input_too_large", "Sequence writes and originals exceed 16 MiB")
        if (path in snapshot.hashes) != path.is_file():
            raise io.TaskError("stale_source", "Sequence target membership changed: " + name)
        old = _read(path, MAX_SOURCE_BYTES - total) if path in snapshot.hashes else None
        if old is not None:
            total += len(old)
            if io.sha(old) != snapshot.hashes[path]:
                raise io.TaskError("stale_source", "Sequence target changed: " + name)
        if raw == old:
            continue
        if path == snapshot.manifest:
            updated = io.strict_json(raw)
            if (not isinstance(updated, dict) or updated.get("projectId") != manifest["projectId"]
                    or not isinstance(updated.get("paths"), dict)
                    or any(updated["paths"].get(key) != manifest["paths"][key] for key in ("pages", "devices"))):
                raise io.TaskError("invalid_target", "A sequence cannot change project identity or native source directories")
        if path.suffix.lower() == ".lua":
            _check_handlers(old or b"", raw)
            _check_lua(name, raw)
        file = _record_file(name, old, raw)
        files.append(file)
        originals.append(dict(file, original=base64.b64encode(old).decode("ascii") if old is not None else None))
        targets.append((path, old, raw, dict(path=name, expectedSha256=file["before"])))
        changes[path] = raw
    if not changes:
        raise io.TaskError("unchanged", "The sequence has no changed source bytes")

    integrity = snapshot.compare(changes)
    applied = dict(result, kind=COMMIT_KIND, success=True, state="applied", written=True, readback=True,
                   automaticReplay=False, project=snapshot.entry["projectKey"], files=files, integrity=integrity)
    applied.pop("undoSha256", None)
    inverse = _encode(dict(receiptSha256=io.sha(_encode(applied, io.MAX_BYTES)), files=originals), MAX_UNDO_BYTES)
    applied["undoSha256"] = io.sha(inverse)
    if len(json.dumps(applied, ensure_ascii=False, indent=2).encode("utf-8")) >= io.MAX_BYTES:
        raise io.TaskError("input_too_large", "Sequence receipt exceeds 8 MiB")

    created = []

    def preflight():
        snapshot.verify(snapshot.hashes)
        checked = check(snapshot.manifest, staged=changes)
        if not checked["success"]:
            raise io.TaskError("invalid_project", "The final sequence does not pass offline project validation")
        if any(path.parent == template_root for path in changes):
            # The shared writer stages beside each target and requires these directories.
            for folder in (template_root.parent, template_root):
                io.regular(folder, exists=False)
                if not folder.exists():
                    folder.mkdir()
                    created.append((folder, folder.stat()))

    def verify():
        # commit_files rechecks the pinned inventory and all source bytes
        # immediately after this callback, before publishing any change.
        _call(verify_inputs)

    try:
        return io.commit_files(snapshot.root, targets, receipt, round_result=applied, preflight=preflight,
                               undo_data=inverse, manifest_path=snapshot.manifest,
                               expected_revision=snapshot.revision, verify_inputs=verify,
                               verify_saved=lambda: _call(verify_saved))
    except Exception:
        _remove_empty_folders(created)
        raise


def read_bound(snapshot, receipt):
    """Read only evidence that is still paired with the original private undo data."""
    receipt = _receipt(snapshot, receipt)
    private = receipt.with_name(receipt.name + ".undo.json")
    receipt_raw = _read(receipt, io.MAX_BYTES)
    record = io.strict_json(receipt_raw)
    if (not isinstance(record, dict) or record.get("kind") != COMMIT_KIND or record.get("success") is not True
            or record.get("state") != "applied" or record.get("project") != snapshot.entry["projectKey"]
            or not all(_sha256(record.get(key)) for key in ("planHash", "workHash", "undoSha256"))):
        raise io.TaskError("invalid_receipt", "Expected this project's saved sequence receipt")
    integrity = record.get("integrity")
    if not isinstance(integrity, dict) or not all(_sha256(integrity.get(key)) for key in ("beforeRevision", "afterRevision")):
        raise io.TaskError("invalid_receipt", "Missing sequence revision evidence")
    inverse_raw = _read(private, MAX_UNDO_BYTES)
    if io.sha(inverse_raw) != record["undoSha256"]:
        raise io.TaskError("undo_changed", "Private undo data changed")
    inverse = io.strict_json(inverse_raw)
    unsigned = dict(record)
    del unsigned["undoSha256"]
    if not isinstance(inverse, dict) or inverse.get("receiptSha256") != io.sha(_encode(unsigned, io.MAX_BYTES)):
        raise io.TaskError("receipt_changed", "The sequence receipt differs from the committed result")
    return record, inverse, receipt_raw, inverse_raw


def undo(snapshot, receipt, verify_inputs):
    """Restore every original source byte only at the exact committed revision."""
    receipt = _receipt(snapshot, receipt)
    output = io.output_path(receipt.with_name(receipt.name + ".undone.json"), snapshot.root)
    private = receipt.with_name(receipt.name + ".undo.json")
    record, inverse, receipt_raw, inverse_raw = read_bound(snapshot, receipt)
    integrity = record["integrity"]
    _revision(snapshot, integrity["afterRevision"])
    files, originals = record.get("files"), inverse.get("files")
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES or not isinstance(originals, list) or len(files) != len(originals):
        raise io.TaskError("invalid_receipt", "Sequence receipt and undo file lists differ")

    targets, restored, spellings, seen = [], [], {}, set()
    expected = snapshot.hashes.copy()
    total = 0
    for file, original in zip(files, originals):
        if (not isinstance(file, dict) or set(file) != {"path", "before", "after"}
                or not isinstance(original, dict) or set(original) != {*file, "original"}
                or any(original[key] != value for key, value in file.items())
                or not _sha256(file["after"]) or (file["before"] is not None and not _sha256(file["before"]))):
            raise io.TaskError("invalid_receipt", "Invalid sequence undo target")
        path = _target(snapshot, file["path"], spellings)
        if path in seen or snapshot.hashes.get(path) != file["after"]:
            raise io.TaskError("stale_source", "Cannot match sequence undo target: " + file["path"])
        seen.add(path)
        encoded = original["original"]
        if encoded is not None and not isinstance(encoded, str):
            raise io.TaskError("undo_changed", "Invalid original bytes in sequence undo data")
        old = base64.b64decode(encoded, validate=True) if encoded is not None else None
        if old is not None:
            total += len(old)
        if total > MAX_SOURCE_BYTES:
            raise io.TaskError("input_too_large", "Sequence writes and originals exceed 16 MiB")
        current = _read(path, MAX_SOURCE_BYTES - total)
        total += len(current)
        reversed_file = _record_file(file["path"], current, old)
        if reversed_file["before"] != file["after"] or reversed_file["after"] != file["before"]:
            raise io.TaskError("undo_changed", "Undo bytes do not reproduce the recorded revision")
        if old is None:
            del expected[path]
        else:
            expected[path] = file["before"]
        restored.append(reversed_file)
        targets.append((path, current, old, dict(path=file["path"], expectedSha256=file["after"])))
    if snapshot.manifest not in expected or snapshot.digest(expected) != integrity["beforeRevision"]:
        raise io.TaskError("undo_changed", "Undo data does not reconstruct the original project revision")

    def verify():
        _call(verify_inputs)
        if _read(receipt, io.MAX_BYTES) != receipt_raw or _read(private, MAX_UNDO_BYTES) != inverse_raw:
            raise io.TaskError("undo_changed", "Receipt or private undo data changed before saving")
        snapshot.verify(snapshot.hashes)

    def verify_restored():
        # The reverse map was checked against beforeRevision above.
        snapshot.verify(expected)

    result = dict(kind=UNDO_KIND, success=True, state="undone", written=True, readback=True, automaticReplay=False,
                  project=record["project"], planHash=record["planHash"], workHash=record["workHash"], files=restored,
                  integrity=dict(beforeRevision=integrity["afterRevision"], afterRevision=integrity["beforeRevision"],
                                 before=integrity["after"], after=integrity["before"]))
    # Exact restoration can restore existing baseline issues. Verify both full
    # revisions here while using the shared writer for byte checks and rollback.
    return io.commit_files(snapshot.root, list(reversed(targets)), output, round_result=result,
                           verify_inputs=verify, verify_saved=verify_restored)
