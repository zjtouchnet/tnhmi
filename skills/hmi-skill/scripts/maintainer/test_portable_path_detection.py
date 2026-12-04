"""Reject real local dependencies, not HTTP configuration URLs."""
import contextlib
import io
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("verify_package", Path(__file__).with_name("verify_package.py"))
MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MODULE)


class PortablePathTest(unittest.TestCase):
    def test_network_url_is_not_a_windows_drive(self):
        for value in ('{"baseUrl":"http://192.0.2.10"}', 'https://example.invalid/home/demo', 'wss://example.invalid/Users/demo'):
            self.assertFalse(MODULE.has_fixed_machine_path(value))

    def test_actual_local_dependencies_still_fail(self):
        for value in ('C:/machine/private.png', 'D:\\project\\home.tui', '/home/tn/project', '/mnt/hgfs/source', '\\\\server\\share\\image.png'):
            self.assertTrue(MODULE.has_fixed_machine_path(value))

    def test_relative_project_paths_remain_portable(self):
        for value in ('pages/home.tui', 'device/local_hmi.json', 'assets/picture-previews/sheets/pump.png'):
            self.assertFalse(MODULE.has_fixed_machine_path(value))


class VerifyWorkspaceLifecycleTest(unittest.TestCase):
    def run_verification(self, extra_args=(), fail=False, fail_copy=False, fail_cleanup=False):
        with tempfile.TemporaryDirectory(prefix="hmi-verify-workspace-test-") as temporary:
            root = Path(temporary)
            skill = root / "skill"
            skill.mkdir()
            (skill / "SKILL.md").write_text("stub skill\n", encoding="utf-8")
            temporary_root = root / "isolated"
            temporary_root.mkdir()
            output = root / "report-output"
            arguments = ["verify_package.py", "--output", str(output), "--skip-hashes", *extra_args]

            def package_checks(copied_skill, _skip_hashes):
                if fail:
                    raise RuntimeError("injected verification failure")
                self.assertTrue((copied_skill / "SKILL.md").is_file())
                return [{"name": "stub package check", "success": True}]

            def exercise(copied_skill, workspace):
                self.assertEqual(copied_skill, workspace / "hmi-skill")
                self.assertTrue(copied_skill.is_dir())
                return [{"name": "stub consumer exercise", "success": True}]

            with patch.object(MODULE, "SKILL", skill), \
                    patch.object(MODULE.tempfile, "tempdir", str(temporary_root)), \
                    patch.object(MODULE, "package_checks", side_effect=package_checks), \
                    patch.object(MODULE, "exercise", side_effect=exercise), \
                    patch.object(MODULE.sys, "argv", arguments), \
                    contextlib.redirect_stdout(io.StringIO()):
                if fail_copy:
                    with patch.object(MODULE.shutil, "copytree",
                                      side_effect=OSError("injected copy failure")):
                        exit_code = MODULE.main()
                elif fail_cleanup:
                    with patch.object(MODULE.shutil, "rmtree",
                                      side_effect=OSError("injected cleanup failure")):
                        exit_code = MODULE.main()
                else:
                    exit_code = MODULE.main()

            report_file = output / "report.json"
            self.assertTrue(report_file.is_file())
            report = json.loads(report_file.read_text(encoding="utf-8"))
            workspace = Path(report["workspace"])
            return exit_code, report, workspace.exists(), report_file.exists()

    def test_workspace_removed_after_success_and_report_kept(self):
        exit_code, report, workspace_exists, report_exists = self.run_verification()
        self.assertEqual(exit_code, 0)
        self.assertFalse(workspace_exists)
        self.assertTrue(report_exists)
        self.assertFalse(report["workspaceRetained"])
        self.assertFalse(report["workspaceKeepRequested"])
        self.assertEqual(report["workspaceCleanupStatus"], "removed")

    def test_workspace_removed_after_verification_exception_and_report_kept(self):
        exit_code, report, workspace_exists, report_exists = self.run_verification(fail=True)
        self.assertEqual(exit_code, 1)
        self.assertFalse(workspace_exists)
        self.assertTrue(report_exists)
        self.assertFalse(report["workspaceRetained"])
        self.assertEqual(report["workspaceCleanupStatus"], "removed")
        self.assertIn("injected verification failure",
                      next(check["error"] for check in report["checks"]
                           if check["name"] == "verification execution"))

    def test_workspace_removed_when_skill_copy_fails_and_report_kept(self):
        exit_code, report, workspace_exists, report_exists = self.run_verification(fail_copy=True)
        self.assertEqual(exit_code, 1)
        self.assertFalse(workspace_exists)
        self.assertTrue(report_exists)
        self.assertFalse(report["workspaceRetained"])
        self.assertEqual(report["workspaceCleanupStatus"], "removed")
        self.assertIn("injected copy failure",
                      next(check["error"] for check in report["checks"]
                           if check["name"] == "verification execution"))

    def test_explicit_keep_workspace_retains_only_new_workspace(self):
        exit_code, report, workspace_exists, report_exists = self.run_verification(
            extra_args=("--keep-workspace",))
        self.assertEqual(exit_code, 0)
        self.assertTrue(workspace_exists)
        self.assertTrue(report_exists)
        self.assertTrue(report["workspaceRetained"])
        self.assertTrue(report["workspaceKeepRequested"])
        self.assertEqual(report["workspaceCleanupStatus"], "retained_by_request")

    def test_cleanup_failure_is_reported_without_claiming_removal(self):
        exit_code, report, workspace_exists, report_exists = self.run_verification(fail_cleanup=True)
        self.assertEqual(exit_code, 1)
        self.assertTrue(workspace_exists)
        self.assertTrue(report_exists)
        self.assertTrue(report["workspaceRetained"])
        self.assertEqual(report["workspaceCleanupStatus"], "failed")
        self.assertIn("injected cleanup failure", report["workspaceCleanupError"])


if __name__ == "__main__":
    unittest.main()
