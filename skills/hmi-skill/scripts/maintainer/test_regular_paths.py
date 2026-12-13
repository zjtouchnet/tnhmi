"""Exercise task path validation with real files and filesystem links."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hmi_tasks import TaskError, regular


class RegularPathsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="hmi-regular-paths-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.pages = self.root / "Project Pages"
        self.pages.mkdir()
        self.page = self.pages / "Valve Overview.tui"
        self.page.touch()

    def assert_path_error(self, code, reported, path, *, exists=True):
        with self.assertRaises(TaskError) as ctx:
            regular(path, exists=exists)
        self.assertEqual((ctx.exception.code, str(ctx.exception)), (code, str(reported)))

    def test_files_and_optional_paths(self):
        path = self.pages / "unused" / ".." / self.page.name
        self.assertEqual(regular(path), self.page)
        for path in (self.pages, self.pages / "absent.tui", self.page / "not-a-directory.tui"):
            with self.subTest(path=path):
                self.assertEqual(regular(path, exists=False), path)
                self.assert_path_error("missing_file", path, path)

    def test_leaf_symlink_to_present_or_missing_target(self):
        link = self.pages / "link.tui"
        try:
            link.symlink_to(self.page)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows symlink creation requires privileges")
            raise
        self.addCleanup(link.unlink)
        self.assert_path_error("linked_path", link, link)
        self.page.unlink()
        self.assert_path_error("linked_path", link, link, exists=False)

    @unittest.skipUnless(os.name == "nt", "Windows junctions")
    def test_rechecks_an_ancestor_replaced_by_a_junction(self):
        import _winapi

        ancestor = self.root / "Output"
        ancestor.mkdir()
        missing = ancestor / "absent.tui"
        self.assertEqual(regular(missing, exists=False), missing)

        ancestor.rmdir()
        _winapi.CreateJunction(str(self.pages), str(ancestor))
        self.addCleanup(ancestor.rmdir)
        self.assert_path_error("linked_path", ancestor, ancestor / self.page.name)
        self.assert_path_error("linked_path", ancestor, missing, exists=False)

        self.pages.rename(self.root / "Renamed Pages")
        self.assert_path_error("linked_path", missing, missing, exists=False)

    @unittest.skipUnless(os.name == "nt", "Windows case-insensitive paths")
    def test_ordinary_case_variation_preserves_input_spelling(self):
        path = self.pages / self.page.name.swapcase()
        if not path.is_file():
            self.skipTest("The test directory is case-sensitive")
        self.assertEqual(str(regular(path)), str(path))

    @unittest.skipUnless(os.name == "nt", "Windows 8.3 aliases")
    def test_short_name_alias_requires_canonical_resolution(self):
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        buffer = ctypes.create_unicode_buffer(32768)
        if not kernel32.GetShortPathNameW(str(self.pages), buffer, len(buffer)):
            raise ctypes.WinError(ctypes.get_last_error())
        alias = self.root / Path(buffer.value).name
        if alias == self.pages:
            self.skipTest("8.3 alias generation is disabled on this volume")
        for path in (alias / self.page.name, alias / "absent.tui"):
            with self.subTest(path=path):
                self.assert_path_error("linked_path", path, path, exists=False)


if __name__ == "__main__":
    unittest.main()
