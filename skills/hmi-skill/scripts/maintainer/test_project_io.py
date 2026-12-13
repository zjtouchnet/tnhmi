"""Large reads preserve source ordering, failures and strict validation."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_project_changes import build
import project_changes
from project_io import ordered_map


class ProjectIOTests(unittest.TestCase):
    def test_large_reads_overlap_but_never_queue_all_paths(self):
        first = threading.Event()
        lock = threading.Lock()
        started = []

        def read(index):
            with lock:
                started.append(index)
            if index == 0:
                self.assertTrue(first.wait(5))
            elif index == 1:
                first.set()
            return index

        results = ordered_map(read, range(1000))
        self.assertEqual(next(results), 0)
        self.assertLessEqual(len(started), 4)
        self.assertEqual(list(results), list(range(1, 1000)))
        self.assertEqual(sorted(started), list(range(1000)))

    def test_errors_reported_in_order_and_workers_joined(self):
        def read(index):
            if index in (1, 3):
                raise ValueError(str(index))
            return index

        results = ordered_map(read, range(64))
        self.assertEqual(next(results), 0)
        with self.assertRaisesRegex(ValueError, "^1$"):
            next(results)
        self.assertFalse(any(t.name.startswith("hmi-read") for t in threading.enumerate()))
        self.assertEqual(list(ordered_map(lambda _: threading.get_ident(), range(3))),
                         [threading.get_ident()] * 3)

    def test_large_snapshot_matches_serial_and_notices_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            entry = build(Path(folder).resolve() / "site", pages=70)
            with patch.object(project_changes, "ordered_map", map):
                old = project_changes.Snapshot(entry)
            snap = project_changes.Snapshot(entry)
            self.assertEqual(list(old.documents.items()), list(snap.documents.items()))
            self.assertEqual(old.revision, snap.revision)
            snap.verify(old.hashes)
            page = entry.parent / "pages/area/unit_68.tui"
            original = page.read_bytes()
            stamp = page.stat()
            page.write_bytes(original.replace(b"unit_68", b"unit_X8"))
            os.utime(page, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with self.assertRaisesRegex(ValueError, "Source changed"):
                snap.verify(old.hashes)
            page.write_bytes(b'{"dup":1,"dup":2}')
            with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
                project_changes.Snapshot(entry)
            page.unlink()
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                snap.verify(old.hashes)
