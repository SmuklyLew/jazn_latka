"""Portable installer regressions, no network, installation or live runtime."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import jazn_setup as setup
from latka_jazn.dependencies.common import ENVIRONMENT_MARKER_NAME, environment_marker_path


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "local_resources").mkdir()
        self.exe = setup._venv_python(self.root)
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        (self.root / ".venv/pyvenv.cfg").touch()

    def test_partial_never_executed(self):
        with patch.object(setup, "_run", side_effect=AssertionError("unexpected execution")):
            self.assertEqual(setup._probe_venv(self.root)["state"], "unverified_environment")

    def test_conflicting_markers(self):
        remote = environment_marker_path(self.root)
        remote.parent.mkdir(parents=True, exist_ok=True)
        remote.write_text('{"ready":true}')
        (self.root / ".venv" / ENVIRONMENT_MARKER_NAME).write_text('{"ready":false}')
        with patch.object(setup, "_run", side_effect=AssertionError("unexpected execution")):
            self.assertFalse(setup._probe_venv(self.root)["ready"])

    def test_profile_required_after_install(self):
        state = {"ready": True, "resolved_profiles": ["core"], "python_executable": str(self.exe),
                 "environment_root": str(self.root / ".venv")}
        args = setup.build_parser().parse_args(["extend", "--bundle", str(self.root), "--yes"])
        with patch.object(setup, "ROOT", self.root), patch.object(setup, "_root_check"), \
                patch.object(setup, "_requested_profiles", return_value=["core", "run-studio"]), \
                patch.object(setup, "_managed_status", return_value=state), \
                patch.object(setup, "_probe_venv", return_value={"ready": True}), \
                patch.object(setup, "_dependency_studio", return_value={"ok": True,
                             "python_executable": str(self.exe)}), \
                self.assertRaisesRegex(setup.SetupError, "Post-install"):
            setup.execute(args)

    def test_mixed_errors_never_retry_on_security_failure(self):
        for error in ("hash mismatch", "WinError 5", "permission denied", "CRC failed", "WinError 225"):
            with self.subTest(error=error):
                reason = setup.dependency_reason("connection broken " + error)
                self.assertNotIn("[transport]", reason)

    def test_missing_pip(self):
        self.assertIn("pip", setup.dependency_reason("No module named pip"))

    def test_invalid_studio_payload(self):
        with patch.object(setup, "_run", return_value=subprocess.CompletedProcess([], 0, "[]", "")), \
                self.assertRaises(setup.SetupError):
            setup._dependency_studio(self.root, "download")

    def test_offline_preflight_has_no_side_effects(self):
        result = subprocess.run([sys.executable, "-I", "-S", str(setup.ROOT / "tools/jazn_setup.py"),
                                 "preflight", "--json"], cwd=self.root, capture_output=True, check=True)
        data = json.loads(result.stdout)
        self.assertTrue(data["ok"])
        self.assertIn("pip_available", data["target"])
        self.assertNotIn("live_runtime_ready", data)

    def test_deadline_is_not_an_http_retry(self):
        from latka_jazn.dependencies.wheelhouse import _download_once, DependencyStudioError
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(["secret"], 30)) as run:
            with self.assertRaises(DependencyStudioError) as error:
                _download_once(["pip"], self.root, 30)
        run.assert_called_once()
        message = setup.dependency_reason(str(error.exception))
        self.assertIn("limit", message)
        self.assertNotIn("[transport]", message)
        self.assertNotIn("secret", str(error.exception))

    def test_incomplete_download(self):
        self.assertIn("[transport]", setup.dependency_reason("error: incomplete-download"))

    def test_doctor_checks_requested_profiles(self):
        status = {"ready": True, "resolved_profiles": ["core"], "python_executable": str(self.exe)}
        with patch.object(setup, "_managed_status", return_value=status), \
                patch.object(setup, "_probe_venv", return_value={"ready": True}):
            args = setup.build_parser().parse_args(["doctor", "--profile", "run-studio"])
            self.assertFalse(setup.execute(args)["environment_ready"])
