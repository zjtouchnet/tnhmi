"""Optional native geometry evidence must never silently pass an old designer."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'hmi.py'
spec = importlib.util.spec_from_file_location('hmi_pipe_join_evidence', path)
hmi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hmi)


class NativePipeJoinEvidenceTest(unittest.TestCase):
    def report(self, passed=True, complete=True):
        return {'details': {'checks': {'pipeConnectionGeometry': {
            'required': False, 'passed': passed, 'evidence': {'complete': complete, 'pages': []}}}}}

    def test_old_designer_optional(self):
        result = hmi.native_pipe_join_check({})
        self.assertFalse(result['available'])
        self.assertIsNone(result['passed'])
        self.assertNotIn('error', result)

    def test_old_designer_required_rejects(self):
        self.assertIn('error', hmi.native_pipe_join_check({}, True))

    def test_resolved_pass(self):
        self.assertTrue(hmi.native_pipe_join_check(self.report(), True)['passed'])

    def test_geometry_failure(self):
        result = hmi.native_pipe_join_check(self.report(passed=False), True)
        self.assertFalse(result['passed'])
        self.assertIn('error', result)

    def test_incomplete_or_wrong_typed_evidence(self):
        for complete in (False, 'true', 1, None):
            with self.subTest(complete=complete):
                self.assertNotEqual(hmi.native_pipe_join_check(self.report(complete=complete), True)['passed'], True)


if __name__ == '__main__':
    unittest.main()
