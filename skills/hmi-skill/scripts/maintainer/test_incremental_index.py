"""Regression checks for the private focus index I/O path."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_project_changes import build
import project_index


class IncrementalIndexTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.folder = Path(owner.name).resolve()
        self.project = self.folder / "project"
        self.manifest = build(self.project, 3)
        self.args = SimpleNamespace(project=self.manifest, cache_dir=self.folder,
                                    revision=None, command="focus")

    def test_warm_reads_preserve_files_and_skip_encoding_their_facts(self):
        cold_revision, cold_files, cold_stats = project_index.read(self.args)
        index, = self.folder.glob("hmi-focus-*.json")
        original = index.read_bytes()
        original_mtime = index.stat().st_mtime_ns
        original_read = Path.read_bytes
        reads = []

        def read(path):
            if path.is_relative_to(self.project):
                reads.append(path)
            return original_read(path)

        with (patch.object(Path, "read_bytes", read),
              patch.object(project_index, "_bytes", wraps=project_index._bytes) as encode,
              patch.object(project_index, "_save", wraps=project_index._save) as save):
            revision, files, stats = project_index.read(self.args)
        self.assertEqual((revision, files), (cold_revision, cold_files))
        self.assertEqual(stats["reused"], cold_stats["files"])
        self.assertEqual(len(reads), 2 * cold_stats["files"])
        self.assertEqual(reads.count(self.manifest), 2)
        self.assertFalse(any(isinstance(call.args[0], dict) and call.args[0].keys() == files.keys()
                             for call in encode.call_args_list))
        save.assert_not_called()
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), (original, original_mtime))

    def test_reformatted_index_and_single_source_edit(self):
        revision, files, _ = project_index.read(self.args)
        index, = self.folder.glob("hmi-focus-*.json")
        original = index.read_bytes()
        index.write_text(json.dumps(json.loads(original), ensure_ascii=False, indent=2), encoding="utf8")
        warm_revision, warm_files, warm = project_index.read(self.args)
        self.assertEqual((warm_revision, warm_files, warm["reused"]), (revision, files, len(files)))
        page = self.project / "pages/home.tui"
        page.write_bytes(page.read_bytes() + b" ")
        index.write_bytes(original)
        with patch.object(project_index, "_bytes", wraps=project_index._bytes) as encode:
            refreshed_revision, refreshed, stats = project_index.read(self.args)
        self.assertNotEqual(refreshed_revision, revision)
        self.assertEqual((stats["extracted"], stats["reused"]), (1, len(files)-1))
        self.assertEqual(sum(call.args[0] is refreshed for call in encode.call_args_list), 1)
        self.assertEqual(project_index.read(self.args)[1], refreshed)

    def test_changed_payload_with_old_checksum_is_rejected(self):
        project_index.read(self.args)
        index, = self.folder.glob("hmi-focus-*.json")
        original = index.read_bytes()
        modified = original.replace(b'"kind":"manifest"', b'"kind":"modified"', 1)
        self.assertNotEqual(original, modified)
        index.write_bytes(modified)
        with self.assertRaisesRegex(ValueError, "Invalid private index"):
            project_index.read(self.args)
        self.assertEqual(index.read_bytes(), modified)


if __name__ == "__main__":
    unittest.main()
