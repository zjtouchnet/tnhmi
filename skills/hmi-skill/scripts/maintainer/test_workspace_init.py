"""Safety and workflow regressions for existing AI workspaces; no TN/network."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

FILE = Path(__file__).resolve().parents[1] / 'hmi.py'
SPEC = importlib.util.spec_from_file_location('hmi_init_test', FILE)
HMI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HMI)


class WorkspaceInitTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.source = HMI.SKILL / 'assets/starter'

    def tearDown(self):
        self.temporary.cleanup()

    def test_default_still_rejects_existing_empty_directory(self):
        target = self.root / 'empty'
        target.mkdir()
        with self.assertRaises(ValueError):
            HMI.initialize_project(self.source, target)
        self.assertEqual(list(target.iterdir()), [])

    def test_new_target_unchanged(self):
        target = self.root / 'new'
        HMI.initialize_project(self.source, target)
        self.assertTrue(HMI.check(target / 'project.tnp')['success'])

    def test_explicit_empty_workspace_initializes(self):
        target = self.root / 'empty'
        target.mkdir()
        HMI.initialize_project(self.source, target, True)
        self.assertTrue(HMI.check(target / 'project.tnp')['success'])

    def test_ai_context_and_git_metadata_preserved(self):
        target = self.root / 'metadata'
        for directory in ('.tn-ai', '.git'):
            (target / directory).mkdir(parents=True, exist_ok=True)
            (target / directory / 'marker').write_bytes(b'original-data')
        HMI.initialize_project(self.source, target, True)
        for directory in ('.tn-ai', '.git'):
            self.assertEqual((target / directory / 'marker').read_bytes(), b'original-data')
        self.assertTrue(HMI.check(target / 'project.tnp')['success'])

    def test_user_files_refuse_without_any_write(self):
        for name in ('project.tnp', 'README.md', 'custom.json', 'pages'):
            with self.subTest(name=name):
                target = self.root / name.replace('.', '_')
                target.mkdir()
                (target / name).write_bytes(b'user-data')
                with self.assertRaises(ValueError):
                    HMI.initialize_project(self.source, target, True)
                self.assertEqual(list(target.iterdir()), [target / name])
                self.assertEqual((target / name).read_bytes(), b'user-data')

    def test_metadata_collision_is_rejected_before_copy(self):
        template = self.root / 'template'
        (template / '.tn-ai').mkdir(parents=True)
        (template / '.tn-ai/marker').write_bytes(b'template')
        (template / 'project.tnp').write_bytes(b'new')
        target = self.root / 'target'
        (target / '.tn-ai').mkdir(parents=True)
        (target / '.tn-ai/marker').write_bytes(b'original')
        with self.assertRaises(ValueError):
            HMI.initialize_project(template, target, True)
        self.assertFalse((target / 'project.tnp').exists())
        self.assertEqual((target / '.tn-ai/marker').read_bytes(), b'original')


if __name__ == '__main__':
    unittest.main()
