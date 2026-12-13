"""Exercise task record publication and rollback on a real temporary filesystem."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hmi_tasks as tasks


def interrupted(root, receipt, phase):
    """A dedicated child dies without Python exception handling or finally blocks."""
    if (root.parent.parent != Path(tempfile.gettempdir()).resolve() or not root.parent.name.startswith("tmp")
            or root.name != "project" or receipt != root.parent/"request"/"0001.receipt.json"):
        raise ValueError("Expected an isolated test directory")
    if phase == "repair":
        replace = tasks._replace_checked
        def exit_after_restoring(*args):
            replace(*args)
            os._exit(73)
        tasks._replace_checked = exit_after_restoring
        tasks.recover_files(root, receipt, repair=True)
        return
    changes = [("pages/home.tui", b"edited"), ("pages/new.lua", b"created"),
               ("pages/home.lua", None), ("pages/other.tui", b"modified")]
    targets = []
    for name, new in changes:
        path = root / name
        old = path.read_bytes() if path.exists() else None
        targets.append((path, old, new, dict(path=name, expectedSha256=tasks.sha(old) if old is not None else None)))
    publish = tasks.write_new
    def fail_at_receipt(path, data):
        if path == receipt:
            if phase == "published":
                publish(path, data)
            os._exit(73)
        publish(path, data)
    tasks.write_new = fail_at_receipt
    tasks.commit_files(root, targets, receipt, round_result=dict(success=True), undo_data=b"private")


class RecordTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        folder = Path(directory.name).resolve()
        self.root = folder / "project"
        shutil.copytree(tasks.SKILL / "assets/starter", self.root)
        self.receipt = folder / "request" / "0001.receipt.json"
        self.receipt.parent.mkdir()
        self.page = self.root / "pages/home.tui"
        self.page.write_bytes(b"original")
        self.page.with_name("other.tui").write_bytes(b"\xef\xbb\xbforiginal\r\n")
        self.page.with_suffix(".lua").write_bytes(b"deleted")
        self.lock = self.root / ".hmi-task.lock"
        self.journal = self.receipt.with_name(self.receipt.name + ".recovery.json")

    def commit(self):
        entry = dict(path="pages/home.tui", expectedSha256=tasks.sha(b"original"),
                     newSha256=tasks.sha(b"edited"))
        targets = [(self.page, b"original", b"edited", entry)]
        return tasks.commit_files(self.root, targets, self.receipt,
                                  round_result=dict(success=True), undo_data=b'{"private":true}')

    def test_full_disk_before_publication_preserves_retry(self):
        # Journal, lock fingerprint, private undo snapshot and finally the receipt.
        for failure in (1, 2, 3, 4):
            with self.subTest(failure=failure):
                seen = []
                def fail(fd):
                    seen.append(self.page.read_bytes())
                    self.assertFalse(self.receipt.exists())
                    if len(seen) == failure:
                        raise OSError("injected flush failure")

                with patch.object(tasks.os, "fsync", side_effect=fail):
                    with self.assertRaises((OSError, tasks.TaskError)):
                        self.commit()
                self.assertEqual(seen, ([b"original"] * 3 + [b"edited"])[:failure])
                self.assertEqual(self.page.read_bytes(), b"original")
                self.assertEqual(list(self.receipt.parent.iterdir()), [])
                self.assertFalse((self.root / ".hmi-task.lock").exists())
        self.assertTrue(self.commit()["success"])
        self.assertEqual(self.page.read_bytes(), b"edited")
        self.assertTrue(tasks.read_json(self.receipt)["success"])
        inverse = self.receipt.with_name(self.receipt.name + ".undo.json")
        self.assertEqual(tasks.read_json(inverse), {"private": True})
        if os.name == "posix":
            self.assertEqual(inverse.stat().st_mode & 0o077, 0)

    def test_short_write_cannot_leave_a_partial_history_file(self):
        fdopen = os.fdopen
        def short_write(fd, mode):
            stream = fdopen(fd, mode)
            write = stream.write
            stream.write = lambda data: write(data[:8])
            return stream
        with patch.object(tasks.os, "fdopen", side_effect=short_write):
            with self.assertRaisesRegex(OSError, "Short write"):
                tasks.write_new(self.receipt, b'{"success":true}')
        self.assertEqual(list(self.receipt.parent.iterdir()), [])
        tasks.write_new(self.receipt, b'{"success":true}')
        self.assertTrue(tasks.read_json(self.receipt)["success"])

    def test_concurrent_record_is_preserved(self):
        def concurrent_writer(fd):
            self.assertFalse(self.receipt.exists())
            self.receipt.write_bytes(b"other writer")
        with patch.object(tasks.os, "fsync", side_effect=concurrent_writer):
            with self.assertRaises(FileExistsError):
                tasks.write_new(self.receipt, b"mine")
        self.assertEqual(list(self.receipt.parent.iterdir()), [self.receipt])
        self.assertEqual(self.receipt.read_bytes(), b"other writer")

    def crash(self, phase="unpublished"):
        child = subprocess.run([sys.executable, "-B", "-I", str(Path(__file__).resolve()),
                                "--interrupt", str(self.root), str(self.receipt), phase],
                               capture_output=True, timeout=20)
        self.assertEqual(child.returncode, 73, child.stderr)

    def snapshot(self):
        return {p:p.read_bytes() for p in self.root.parent.rglob("*") if p.is_file()}

    def test_real_crash_and_interrupted_rollback_preserve_original_bytes(self):
        before = self.snapshot()
        self.crash()
        after = self.snapshot()
        self.assertEqual(self.page.read_bytes(), b"edited")
        self.assertFalse(self.page.with_suffix(".lua").exists())
        self.assertTrue(self.page.with_name("new.lua").exists())
        report = tasks.recover_files(self.root, self.receipt)
        self.assertEqual(report.get("state"), "pendingRollback", report)
        self.assertEqual(self.snapshot(), after)
        self.crash("repair")
        self.assertTrue(self.lock.is_file() and self.journal.is_file())
        self.assertEqual({r["state"] for r in tasks.recover_files(self.root, self.receipt)["files"]}, {"before", "after"})
        self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["state"], "rolledBack")
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.commit()["success"])

    def test_published_receipt_prevents_rollback(self):
        self.crash("published")
        receipt = self.receipt.read_bytes()
        self.assertEqual(tasks.recover_files(self.root, self.receipt)["state"], "committed")
        self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["state"], "finalized")
        self.assertEqual(self.receipt.read_bytes(), receipt)
        self.assertEqual(self.receipt.with_name(self.receipt.name+".undo.json").read_bytes(), b"private")
        self.assertEqual(self.page.read_bytes(), b"edited")
        self.assertFalse(self.page.with_suffix(".lua").exists())
        self.assertTrue(self.page.with_name("new.lua").exists())
        self.assertFalse(self.lock.exists() or self.journal.exists() or list(self.root.rglob(".hmi-stage-*")))

    def test_third_party_edits_block_all_repairs(self):
        self.crash()
        for file in (self.page, self.page.with_suffix(".lua"), self.page.with_name("new.lua"),
                     self.root / "project.tnp", self.receipt, self.lock, self.journal,
                     self.receipt.with_name(self.receipt.name+".undo.json")):
            with self.subTest(name=file.name):
                old = file.read_bytes() if file.exists() else None
                file.write_bytes(old + b" " if file.suffix == ".tnp" else b"other")
                state = self.snapshot()
                report = tasks.recover_files(self.root, self.receipt, repair=True)
                self.assertFalse(report["success"], report)
                self.assertEqual(self.snapshot(), state)
                if old is not None:
                    file.write_bytes(old)
                else:
                    file.unlink()

    def test_preserve_wrong_receipt_and_reject_non_project_rollback_paths(self):
        self.crash()
        other = self.receipt.with_name("other.json")
        shutil.copyfile(self.journal, other.with_name(other.name+".recovery.json"))
        before = self.snapshot()
        self.assertEqual(tasks.recover_files(self.root, other, repair=True)["code"], "wrong_project")
        self.assertEqual(self.snapshot(), before)
        # Even a matching fingerprint must not allow traversal or unrelated targets.
        data = tasks.read_json(self.journal)
        for name in ("../request/other.json", ".tn-ai/settings.json", "pages/../home.tui", "pages/file.tmp"):
            with self.subTest(name=name):
                data["files"][0]["path"] = name
                self.journal.write_bytes(json.dumps(data).encode())
                self.lock.write_text("hmi-file-v1 " + tasks.sha(self.journal.read_bytes()), encoding="ascii")
                before = self.snapshot()
                self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["state"], "blocked")
                self.assertEqual(self.snapshot(), before)

    def test_active_writer_and_legacy_lock_are_never_broken(self):
        self.lock.write_text("a"*32, encoding="ascii")
        self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["code"], "unknown_lock")
        self.assertEqual(self.lock.read_text(), "a"*32)
        self.lock.unlink()
        replace = tasks._replace_checked
        def during_commit(*args):
            result = tasks.recover_files(self.root, self.receipt, repair=True)
            self.assertEqual(result.get("code"), "project_busy", result)
            self.assertTrue(self.lock.exists())
            replace(*args)
        with patch.object(tasks, "_replace_checked", during_commit):
            self.assertTrue(self.commit()["success"])

    def test_native_journals_without_lock_require_a_known_terminal_state(self):
        import file_recovery
        home = self.root.parent / "native"
        key = tasks.sha(self.root.as_posix().casefold().encode("utf-8"))
        directory = home / ".touchnet" / "transactions" / key / "transaction"
        journal = directory / "journal.json"
        with patch.object(Path, "home", return_value=home):
            self.assertFalse(file_recovery.native_busy(self.root))
            (directory/"backup").mkdir(parents=True)
            (directory/"backup"/"journal.json").write_bytes(b"not a transaction")
            self.assertFalse(file_recovery.native_busy(self.root))
            for state in ("prepared", "applying", "rolling-back", "unknown", "committed", "rolled-back", "aborted-conflict"):
                data = dict(schemaVersion=3, state=state, operations=[{"packed": True}])
                journal.write_text(json.dumps(data), encoding="utf-8")
                with self.subTest(state=state):
                    expected = state not in ("committed", "rolled-back", "aborted-conflict")
                    self.assertEqual(file_recovery.native_busy(self.root), expected)
            with patch.object(Path, "open", side_effect=PermissionError("denied")):
                self.assertTrue(file_recovery.native_busy(self.root))
            for raw in (b"{", b"{}", b'{"state":"committed","schemaVersion":99}',
                        b'{"state":"committed","schemaVersion":2,"operations":[{"packed":true}]}'):
                journal.write_bytes(raw)
                self.assertTrue(file_recovery.native_busy(self.root))
            journal.write_bytes(b'{"schemaVersion":3,"state":"applying","operations":[]}')
            before = self.snapshot()
            with self.assertRaisesRegex(tasks.TaskError, "Designer is saving"):
                self.commit()
            self.assertEqual(self.snapshot(), before)
            self.crash()
            before = self.snapshot()
            self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["code"], "project_busy")
            self.assertEqual(self.snapshot(), before)
            journal.write_bytes(b'{"schemaVersion":3,"state":"rolled-back","operations":[]}')
            self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["state"], "rolledBack")

    def test_native_transaction_directory_link_is_never_followed(self):
        import file_recovery
        home = self.root.parent / "native"
        key = tasks.sha(self.root.as_posix().casefold().encode("utf-8"))
        slot = home / ".touchnet" / "transactions" / key
        slot.mkdir(parents=True)
        destination = self.root.parent / "outside"
        destination.mkdir()
        (destination/"journal.json").write_bytes(b'{"schemaVersion":3,"state":"committed"}')
        try:
            (slot/"link").symlink_to(destination, target_is_directory=True)
        except OSError:
            self.skipTest("Directory symlinks unavailable")
        with patch.object(Path, "home", return_value=home), patch.object(Path, "open", side_effect=AssertionError):
            self.assertTrue(file_recovery.native_busy(self.root))

    @unittest.skipUnless(os.name == "nt", "Windows profile lookup")
    def test_redirected_profile_still_honors_the_native_project_lock(self):
        import file_recovery
        home = self.root.parent / "redirected"
        known = self.root.parent / "native"
        key = tasks.sha(self.root.as_posix().casefold().encode("utf-8"))
        lock = known / ".touchnet" / "transactions" / key / "project.lock"
        lock.parent.mkdir(parents=True)
        lock.write_bytes(b"native")
        with patch.dict(os.environ, USERPROFILE=str(home)):
            self.assertNotEqual(file_recovery._windows_profile(), Path.home())
            with patch.object(file_recovery, "_windows_profile", return_value=known):
                with self.assertRaisesRegex(tasks.TaskError, "Designer is saving"):
                    self.commit()
                self.crash()
                self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["code"], "project_busy")
            self.assertEqual(lock.read_bytes(), b"native")
            self.assertEqual(tasks.recover_files(self.root, self.receipt, repair=True)["state"], "rolledBack")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--interrupt"]:
        interrupted(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        unittest.main()
