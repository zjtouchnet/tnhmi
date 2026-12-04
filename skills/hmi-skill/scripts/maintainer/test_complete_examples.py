"""Every bundled complete source example must validate after file-only copying."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('example_hmi_checker', SKILL / 'scripts/hmi.py')
HMI = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HMI)


class CompleteExampleTests(unittest.TestCase):
    def test_native_required_event_sections_are_not_optional(self):
        with tempfile.TemporaryDirectory(prefix='hmi-event-shape-') as directory:
            project = Path(directory) / 'project'
            shutil.copytree(SKILL / 'assets/starter', project)
            manifest = project / 'project.tnp'
            baseline = HMI.read_json(manifest)
            for key in ('customEventTypes', 'customSubEventTypes', 'settings'):
                with self.subTest(missing=key):
                    data = json.loads(json.dumps(baseline))
                    del data['events'][key]
                    manifest.write_text(json.dumps(data), encoding='utf-8')
                    before = manifest.read_bytes()
                    result = HMI.check(manifest)
                    self.assertFalse(result['success'])
                    self.assertTrue(any('customEventTypes/customSubEventTypes' in error
                                        for error in result['errors']))
                    self.assertEqual(manifest.read_bytes(), before)
            data = json.loads(json.dumps(baseline))
            data['events']['settings'] = []
            manifest.write_text(json.dumps(data), encoding='utf-8')
            self.assertFalse(HMI.check(manifest)['success'])
            data['events']['settings'] = {'futureSetting': {'keep': True}}
            manifest.write_text(json.dumps(data), encoding='utf-8')
            before = manifest.read_bytes()
            self.assertTrue(HMI.check(manifest)['success'])
            self.assertEqual(manifest.read_bytes(), before)

    def test_all_complete_examples_survive_file_only_package(self):
        manifests = sorted((SKILL / 'assets').rglob('*.tnp'))
        self.assertTrue(manifests, 'No complete source examples discovered')
        for manifest in manifests:
            with self.subTest(example=str(manifest.relative_to(SKILL))), tempfile.TemporaryDirectory() as directory:
                destination = Path(directory) / 'project'
                # Archive consumers do not retain empty directories. Copy files
                # only, reproducing that boundary rather than masking it.
                for source in manifest.parent.rglob('*'):
                    if source.is_file():
                        target = destination / source.relative_to(manifest.parent)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, target)
                result = HMI.check(destination / manifest.name)
                self.assertTrue(result['success'], result.get('errors'))


if __name__ == '__main__':
    unittest.main()
