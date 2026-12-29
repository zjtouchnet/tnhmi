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


class VerificationSummaryTest(unittest.TestCase):
    def receipt(self, build=True):
        def gate(required=True, **data):
            return dict(required=required, passed=True, satisfied=True, evidence=data)

        return dict(success=True, report="report.json", pipeGeometry=dict(passed=True),
                    details=dict(details=dict(checks=dict(
                        sourceValidation=gate(pageCount=6, diagnostics=[]),
                        releaseBuild=gate(build, artifactPath="test.xdp"),
                        headlessRuntime=gate(False),
                        renderAllPages=gate(pages=[dict(passed=True, error="", imagePath=f"{i}.png")
                                                   for i in range(6)]),
                        layoutBounds=gate(pages=[dict(invalidWidgets=[], preservedSourceClippedHitAreas=[])
                                                 for _ in range(6)]),
                        pipeConnectionGeometry=gate(False, pages=[dict(analysis=dict(
                            diagnostics=[], warningCount=0, blockingCount=0)) for _ in range(6)])))))

    def test_limits_image_paths_and_preserves_original(self):
        result = self.receipt()
        brief = hmi.brief_verification(result)
        self.assertEqual(brief["images"], ["0.png", "1.png", "2.png"])
        self.assertEqual(brief["imagesOmitted"], 3)
        self.assertEqual(brief["build"]["artifactPath"], "test.xdp")
        self.assertNotIn("headlessRuntime", brief["requiredPassed"])
        self.assertNotIn("build", hmi.brief_verification(self.receipt(False)))
        self.assertEqual(result, self.receipt())

    def test_diagnostics_and_incomplete_reports_never_summarized(self):
        for change in (
            lambda r: r.update(success=False),
            lambda r: r["pipeGeometry"].update(passed=None),
            lambda r: r["details"]["details"]["checks"].pop("renderAllPages"),
            lambda r: r["details"]["details"]["checks"]["sourceValidation"]["evidence"].update(diagnostics=["warn"]),
            lambda r: r["details"]["details"]["checks"]["layoutBounds"]["evidence"]["pages"].pop(),
            lambda r: r["details"]["details"]["checks"]["pipeConnectionGeometry"]["evidence"]["pages"][-1]["analysis"].update(warningCount=1),
        ):
            result = self.receipt()
            change(result)
            self.assertIs(hmi.brief_verification(result), result)

    def test_stream_digest(self):
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "binary"
            for data in (b"", bytes(range(256)) * 2050):
                source.write_bytes(data)
                self.assertEqual(hmi.file_sha256(source), hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    unittest.main()
