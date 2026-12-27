"""Portable acceptance tests with no model, daemon, downloads or private data."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import jazn_installer as app


class InstallerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "run.py").touch()
        self.release(self.root, "1.2.3")

    @staticmethod
    def release(root, version):
        (root / app.MANIFEST).write_text(json.dumps({"runtime_version": version, "files": []}))

    def test_direct_entry_from_unrelated_directory(self):
        result = subprocess.run([sys.executable, "-I", "-S", str(app.setup.ROOT / "tools/jazn_setup.py"),
                                 "doctor", "--json"], cwd=self.root, capture_output=True, check=True)
        self.assertTrue(json.loads(result.stdout)["ok"])

    @unittest.skipIf(os.name == "nt", "POSIX")
    def test_shell_entry_without_pythonpath(self):
        env = dict(os.environ, PYTHON=sys.executable)
        env.pop("PYTHONPATH", None)
        result = subprocess.run(["sh", str(app.setup.ROOT / "setup.sh"), "doctor", "--json"],
                                cwd=self.root, env=env, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["mode"], "doctor")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_windows_launcher(self):
        result = subprocess.run(["powershell.exe", "-NoProfile", "-File", str(app.setup.ROOT / "setup.ps1"),
                                 "doctor", "-Json"], cwd=self.root, capture_output=True,
                                env=dict(os.environ, PYTHON=sys.executable), check=True)
        self.assertEqual(json.loads(result.stdout)["mode"], "doctor")

    def test_version_gate(self):
        other = self.root / "source"
        other.mkdir()
        update = app.Plan("Aktualizacja", str(self.root))
        repair = app.Plan("Naprawa", str(self.root))
        for number in ("1.2.2", "1.2.3"):
            self.release(other, number)
            with self.assertRaises(app.Error):
                update.validate(other)
        repair.validate(other)
        self.release(other, "1.2.10")
        update.validate(other)
        with self.assertRaises(app.Error):
            repair.validate(other)

    def test_mode_guards(self):
        for plan in (app.Plan(online=True, bundle=str(self.root)), app.Plan("Test", online=True),
                     app.Plan("Test", memory=str(self.root)), app.Plan("Naprawa"),
                     app.Plan(model="--help"), app.Plan(model="gemma:cloud"), app.Plan(model="a; echo")):
            with self.subTest(plan=plan), self.assertRaises(app.Error):
                plan.validate(self.root)
        app.Plan(model="qwen3:4b").validate(self.root)

    def test_unconfirmed_process_results(self):
        for body in ("{}", "invalid", '{"ok":true,"pending":true}', '{"ok":false}'):
            with self.subTest(body=body), self.assertRaises(app.Error):
                app.invoke(self.root, [sys.executable, "-c", f"print({body!r})"], expect_json=True)

    def test_no_online_or_memory_by_default(self):
        with patch.object(app, "integrity"), patch.object(app.setup, "_probe_venv", return_value={"ready": True}), \
                patch.object(app, "invoke", return_value={"bootstrap_allowed": True, "installation_ok": True,
                             "activation_prerequisites_ready": True}) as calls:
            app.verify_or_install(app.setup.ROOT, app.Plan(), lambda line: None)
        commands = [c.args[1] for c in calls.call_args_list]
        self.assertIn("install", commands[0])
        self.assertIn("verify", commands[1])
        self.assertIn("doctor", commands[-1])
        for command in commands:
            self.assertFalse({"--online", "memory-attach", "start", "stop", "serve"}.intersection(command))

    def test_offline_missing_ollama_does_not_install(self):
        with patch.object(app.shutil, "which", return_value=None), patch.dict(os.environ, {"LOCALAPPDATA": str(self.root)}), \
                patch.object(app, "invoke") as invoke, self.assertRaises(app.Error):
            app.configure_model(app.setup.ROOT, "qwen3:4b", False)
        invoke.assert_not_called()

    def test_failed_generation_never_saves_settings(self):
        with patch.object(app.shutil, "which", return_value="ollama"), \
                patch("tools.jazn_run_studio.probes.ollama", return_value={"selected_model_present": True}), \
                patch("tools.jazn_run_studio.probes.ollama_generation", return_value={"generation_verified": False}), \
                patch("tools.jazn_run_studio.core.save_settings") as save, self.assertRaises(app.Error):
            app.configure_model(app.setup.ROOT, "qwen3:4b", False)
        save.assert_not_called()

    def test_test_mode_never_installs(self):
        with patch.object(app, "integrity"), patch.object(app.setup, "_probe_venv", return_value={"ready": True}), \
                patch.object(app, "invoke", return_value={"bootstrap_allowed": True, "installation_ok": False}) as calls, \
                self.assertRaises(app.Error):
            app.perform(app.Plan("Test"), lambda line: None)
        self.assertTrue(all("install" not in c.args[1] and "extend" not in c.args[1] for c in calls.call_args_list))

    def test_manifest_copy_rejects_bad_hash(self):
        source = self.root / "source"
        source.mkdir()
        (source / "run.py").write_text("modified")
        (source / app.MANIFEST).write_text(json.dumps({"runtime_version": "1.2.3",
            "files": [{"path": "run.py", "sha256": "0"*64}]}))
        old = self.root / "existing"
        old.mkdir()
        (old / "keep").touch()
        with self.assertRaises(app.Error):
            app.deploy(source, old)
        self.assertTrue((old / "keep").exists())
