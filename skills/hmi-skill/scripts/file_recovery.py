"""Private rollback journal for the portable file writer. No automatic replay."""
import base64
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid


def _journal_chunks(journal, io, digest):
    # Same v1 byte stream. Do not materialize a second copy of the full journal.
    encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))
    size = 0
    parts = encoder.iterencode(journal) if len(journal["files"]) > 32 else (encoder.encode(journal),)
    for part in parts:
        chunk = part.encode("utf-8")
        size += len(chunk)
        if size > 4 * io.MAX_BYTES:
            raise io.TaskError("input_too_large", "Recovery journal exceeds 32 MiB")
        digest.update(chunk)
        yield chunk


@lru_cache(maxsize=1)
def _windows_profile():
    # QDir::homePath() may still use the OS profile after a tool redirects
    # USERPROFILE. Ask for FOLDERID_Profile without creating any directories.
    import ctypes
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("5e6c858f-0e22-4760-9afe-ea3317b67173").bytes_le)
    value = ctypes.c_wchar_p()
    try:
        ctypes.OleDLL("shell32").SHGetKnownFolderPath(ctypes.byref(guid), 0x4000, None, ctypes.byref(value))
        if not value.value:
            raise OSError("Cannot locate the Windows user profile for designer lock checks")
        return Path(value.value)
    finally:
        if value:
            ctypes.windll.ole32.CoTaskMemFree(value)


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or (
        os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _slot_busy(home, key):
    transactions = home / ".touchnet" / "transactions"
    slot = transactions / key
    for directory in (home, transactions.parent, transactions, slot):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            return False
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            return True
    # QLockFile can be released while the native rollback journal still exists.
    # Only inspect direct transaction journals, never the files they describe.
    with os.scandir(slot) as children:
        for child in children:
            if os.path.normcase(child.name) == "project.lock":
                return True
            info = child.stat(follow_symlinks=False)
            if _linked(info):
                return True
            if not stat.S_ISDIR(info.st_mode):
                continue
            path = Path(child.path) / "journal.json"
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if _linked(info) or not stat.S_ISREG(info.st_mode):
                return True
            from hmi_tasks import MAX_BYTES, strict_json
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return True
            journal = strict_json(raw)
            if not isinstance(journal, dict) or journal.get("state") not in ("committed", "rolled-back", "aborted-conflict"):
                return True
            schema = journal.get("schemaVersion")
            if type(schema) is not int or schema not in (1, 2, 3):
                return True
            if schema < 3 and any(isinstance(op, dict) and "packed" in op for op in journal.get("operations", [])):
                return True
    return False


def native_busy(root):
    """Check only the transaction slot of this project in both possible profiles."""
    try:
        homes = {Path.home()}
        if os.name == "nt":
            homes.add(_windows_profile())
        key = hashlib.sha256(Path(root).absolute().as_posix().casefold().encode("utf-8")).hexdigest()
        return any(_slot_busy(home, key) for home in homes)
    except (OSError, ValueError, TypeError, RecursionError):
        return True


def _exclusive(stream):
    # The marker must remain readable on Windows. Lock one byte past its end.
    if os.name == "nt":
        import msvcrt
        stream.seek(512)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        stream.seek(0)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _digest(io, path):
    if not io.regular(path, exists=False).exists():
        return None
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
        return digest.hexdigest()


def _native(io, source, name):
    root, manifest, pages, devices = source
    path = root / name
    if (not name or "\\" in name or ":" in name or ".." in Path(name).parts
            or path.relative_to(root).as_posix() != name):
        raise ValueError("Invalid recovery path")
    if path == root/".tn-ai"/"source-handoff.json" or (
            path.parent == root/".tn-ai"/"templates" and path.suffix.lower() == ".json"):
        return io.regular(path, exists=False)
    return io.target_path(root, manifest, pages, devices, name, exists=False)


class Guard:
    """Hold the same OS lock throughout writing or inspecting one transaction."""
    def __init__(self, io, root, receipt, *, writer):
        self.io = io
        self.root = root
        self.receipt = io.regular(receipt, exists=False)
        if self.receipt.is_relative_to(root) or self.receipt.is_relative_to(io.SKILL):
            raise io.TaskError("invalid_output", "Keep the receipt and recovery data outside the project and skill")
        self.record = self.receipt.with_name(self.receipt.name + ".recovery.json")
        self.inverse = self.receipt.with_name(self.receipt.name + ".undo.json")
        self.lock = root / ".hmi-task.lock"
        self.marker = b""
        self.checksum = None
        if writer:
            io.output_path(self.record, root)
        else:
            io.regular(self.lock)
        try:
            self.stream = self.lock.open("x+b" if writer else "rb", buffering=0)
        except FileExistsError:
            raise io.TaskError("project_busy", "Existing task lock retained; inspect its owner")
        try:
            _exclusive(self.stream)
        except OSError as error:
            self.stream.close()
            raise io.TaskError("project_busy", "A writer or recovery operation is active") from error

    def verify(self):
        io = self.io
        self.stream.seek(0)
        if (not os.path.samestat(os.fstat(self.stream.fileno()), io.regular(self.lock).stat())
                or self.stream.read(128) != self.marker):
            raise io.TaskError("lock_changed", "Project lock changed; preserve the recovery data")
        if native_busy(self.root):
            raise io.TaskError("project_busy", "Designer is saving this project. Re-read after the save.")

    def seal(self, targets, stages, receipt_data, undo_data, project_key):
        io = self.io
        candidates = [path for path, *_ in targets if path.suffix.lower() == ".tnp"]
        if not candidates and project_key:
            candidates = [path for path in io.manifest_candidates(self.root) if io.project_key(path) == project_key]
        source = io.source_root(candidates[0] if candidates else self.root)
        manifest = source[1]
        if source[0] != self.root or (project_key and project_key != io.project_key(manifest)):
            raise io.TaskError("wrong_project", "Unexpected source manifest")
        rows = []
        originals = {}
        for (path, old, new, entry), stage in zip(targets, stages):
            if _native(io, source, entry["path"]) != path:
                raise ValueError("Unexpected recovery target")
            if old is not None and old not in originals:
                originals[old] = base64.b64encode(old).decode("ascii")
            rows.append(dict(path=entry["path"], stage=stage.name,
                             mode=stat.S_IMODE(stage.stat().st_mode) & 0o777,
                             original=originals.get(old),
                             before=io.sha(old) if old is not None else None,
                             after=io.sha(new) if new is not None else None))
        journal = dict(kind="hmi-file-journal-v1", nonce=uuid.uuid4().hex, project=io.project_key(manifest),
                       manifestSha256=_digest(io, manifest), receipt=str(self.receipt),
                       receiptSha256=io.sha(receipt_data), undoSha256=io.sha(undo_data) if undo_data is not None else None,
                       files=rows)
        digest = hashlib.sha256()
        self.verify()
        io._publish_chunks(io.output_path(self.record, self.root), _journal_chunks(journal, io, digest))
        self.checksum = digest.hexdigest()
        self.marker = ("hmi-file-v1 " + self.checksum).encode("ascii")
        self.stream.write(self.marker)
        io._sync_record(self.stream, self.lock)
        self.verify()

    def load(self, manifest):
        io = self.io
        self.marker = self.stream.read(128)
        if not re.fullmatch(rb"hmi-file-v1 [0-9a-f]{64}", self.marker):
            raise io.TaskError("unknown_lock", "No recognized portable journal marker; preserve the lock")
        self.verify()
        with io.regular(self.record).open("rb") as stream:
            raw = stream.read(4 * io.MAX_BYTES + 1)
        self.checksum = io.sha(raw)
        if len(raw) > 4 * io.MAX_BYTES or self.marker != ("hmi-file-v1 " + self.checksum).encode("ascii"):
            raise io.TaskError("journal_changed", "The recovery record does not match the project lock")
        journal = io.strict_json(raw)
        if (journal["kind"] != "hmi-file-journal-v1" or journal["project"] != io.project_key(manifest)
                or Path(journal["receipt"]) != self.receipt or not journal["files"]):
            raise io.TaskError("wrong_project", "Wrong project or receipt for this journal")
        return journal

    def close(self, cleanup):
        # Windows does not permit unlinking the marker while its handle is open.
        try:
            owned = cleanup and os.path.samestat(os.fstat(self.stream.fileno()), self.lock.stat())
        finally:
            self.stream.close()
        if cleanup:
            if not owned or self.io.regular(self.lock).read_bytes() != self.marker:
                raise self.io.TaskError("lock_changed", "Project lock changed; preserve the recovery data")
            if self.checksum and _digest(self.io, self.record) != self.checksum:
                raise self.io.TaskError("journal_changed", "Recovery data changed; preserve the project lock")
            self.lock.unlink()
            if self.checksum:
                self.record.unlink()


def _restore(io, path, row):
    """Undo only an exact post-image. An interrupted restore can be run again."""
    current = path.read_bytes() if io.regular(path, exists=False).exists() else None
    if (io.sha(current) if current is not None else None) != row["after"]:
        raise io.TaskError("recovery_conflict", "Source changed during repair")
    if row["original"] is None:
        path.unlink()
        return
    stage = path.with_name(row["stage"])
    if current is None and _digest(io, stage) == row["before"]:
        # A deleted source remains at its recorded stage until final cleanup.
        os.link(stage, path)
        return
    original = base64.b64decode(row["original"], validate=True)
    fd, name = tempfile.mkstemp(prefix=".hmi-restore-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            if stream.write(original) != len(original):
                raise OSError("Short write restoring original")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, row["mode"])
        if current is None:
            os.link(name, path)  # Do not overwrite a concurrent re-creation.
        else:
            io._replace_checked(Path(name), path, path, current, original)
    finally:
        Path(name).unlink(missing_ok=True)


def recover(io, project, receipt_path, repair):
    result = dict(kind="hmi-file-recovery", files=[], automaticReplay=False, repairable=False)
    guard = None
    try:
        source = io.source_root(project)
        root, manifest = source[:2]
        guard = Guard(io, root, receipt_path, writer=False)
        journal = guard.load(manifest)
        receipt = _digest(io, guard.receipt)
        committed = receipt is not None
        if committed and receipt != journal["receiptSha256"]:
            raise io.TaskError("receipt_changed", "Unexpected receipt; preserve the recovery data")
        inverse = journal["undoSha256"]
        if inverse is not None:
            actual = _digest(io, guard.inverse)
            if actual != inverse and (committed or actual is not None):
                raise io.TaskError("undo_changed", "Unexpected or missing private undo data")
        paths = {}
        stages = {}
        for row in journal["files"]:
            path = _native(io, source, row["path"])
            if (path in paths or not re.fullmatch(r"\.hmi-stage-[\w-]+", row["stage"])
                    or path.with_name(row["stage"]) in stages
                    or (row["after"] is not None and not re.fullmatch(r"[0-9a-f]{64}", row["after"]))
                    or (row["after"] is None and row["before"] is None)
                    or type(row["mode"]) is not int or not 0 <= row["mode"] <= 0o777):
                raise ValueError("Invalid recovery target or stage")
            original = base64.b64decode(row["original"], validate=True) if row["original"] is not None else None
            if (io.sha(original) if original is not None else None) != row["before"]:
                raise ValueError("Invalid inverse data")
            paths[path] = row
            stage = path.with_name(row["stage"])
            staged = _digest(io, stage)
            expected = {row["after"]} if row["after"] is not None else {row["before"], io.sha(b"")}
            if staged is not None and staged not in expected:
                raise io.TaskError("stage_changed", "Unexpected staging file; preserve the recovery data")
            stages[stage] = staged
            current = _digest(io, path)
            state = "after" if current == row["after"] else "before" if current == row["before"] else "conflict"
            result["files"].append(dict(path=row["path"], state=state))
        if manifest not in paths and _digest(io, manifest) != journal["manifestSha256"]:
            raise io.TaskError("manifest_changed", "Project manifest changed outside this transaction")
        if any(f["state"] == "conflict" or (committed and f["state"] != "after") for f in result["files"]):
            raise io.TaskError("recovery_conflict", "File revisions conflict; preserve all files and review manually")
        if not repair:
            return dict(result, success=True, state="committed" if committed else "pendingRollback", repairable=True)

        def verify():
            guard.verify()
            if _digest(io, guard.record) != guard.checksum or _digest(io, guard.receipt) != receipt:
                raise io.TaskError("journal_changed", "Receipt or recovery data changed during repair")

        verify()
        if not committed:
            for path, row in reversed(paths.items()):
                if _digest(io, path) == row["before"]:
                    continue
                guard.verify()
                _restore(io, path, row)
        verify()
        for path, row in paths.items():
            if _digest(io, path) != row["after" if committed else "before"]:
                raise io.TaskError("recovery_conflict", "File changed during repair")
        if manifest not in paths and _digest(io, manifest) != journal["manifestSha256"]:
            raise io.TaskError("manifest_changed", "Project manifest changed during repair")
        if inverse is not None and not committed and guard.inverse.exists():
            if _digest(io, guard.inverse) != inverse:
                raise io.TaskError("undo_changed", "Private undo data changed")
            guard.inverse.unlink()
        for stage, digest in stages.items():
            if digest is not None:
                if _digest(io, stage) != digest:
                    raise io.TaskError("stage_changed", "Staging file changed during repair")
                stage.unlink()
        guard.close(True)
        guard = None
        return dict(result, success=True, state="finalized" if committed else "rolledBack")
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        return dict(result, success=False, state="blocked", code=getattr(error, "code", "invalid_recovery"), error=str(error))
    finally:
        if guard is not None:
            guard.close(False)
