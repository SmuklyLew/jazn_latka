"""Installer file ownership and operator choices, no real user data."""
import json
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import jazn_installation as layout, jazn_installer as app


class DesktopTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.source = base / "Source"
        self.target = base / "Nowa Jaźń"
        self.source.mkdir()
        (self.source / "run.py").write_bytes(b"fixture")
        (self.source / app.MANIFEST).write_text(json.dumps({
            "runtime_version": "1.0", "files": [{"path": "run.py", "size_bytes": 7,
            "sha256": sha256(b"fixture").hexdigest()}]}))

    def copy(self):
        with patch.object(app, "integrity"):
            app.deploy(self.source, None, self.target)

    def test_denies_unsafe_destinations(self):
        for folder in (self.source, self.source / "nested", Path("relative"),
                       self.target.parent, self.target / ".." / "other"):
            with self.subTest(path=folder), self.assertRaises(app.Error):
                layout.target_check(self.source, folder)

    def test_source_data_never_copied(self):
        (self.source / "private.txt").touch()
        self.copy()
        self.assertFalse((self.target / "private.txt").exists())
        self.assertEqual((self.target / "run.py").read_bytes(), b"fixture")
        layout.check_owned(self.source, self.target)
        with self.assertRaises(app.Error):
            self.copy()

    def test_refuse_unowned_folder(self):
        self.target.mkdir()
        with self.assertRaises(app.Error):
            app.Plan("Odinstaluj", destination=str(self.target)).validate(self.source)

    def test_modified_files_stop_removal(self):
        self.copy()
        (self.target / "run.py").write_bytes(b"user change")
        with self.assertRaises(app.Error):
            layout.remove_program(self.source, self.target, lambda _: None)
        self.assertEqual((self.target / "run.py").read_bytes(), b"user change")

    def test_uninstall_preserves_user_files(self):
        self.copy()
        for name in ("notes.txt", "memory/test.txt", ".venv/custom.txt", "local_resources/settings.json"):
            file = self.target / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"keep")
        layout.remove_program(self.source, self.target, lambda _: None)
        self.assertFalse((self.target / "run.py").exists())
        self.assertEqual(len([p for p in self.target.rglob("*") if p.is_file() and p.read_bytes() == b"keep"]), 4)
        self.assertTrue((self.source / "run.py").is_file())

    def test_block_active_installation(self):
        self.copy()
        marker = self.target / "workspace_runtime/JAZN_ACTIVE_RUNTIME.json"
        marker.parent.mkdir()
        marker.touch()
        with patch.object(app.setup, "ROOT", self.source), patch.object(app, "integrity"), \
                self.assertRaisesRegex(app.Error, "runtime"):
            app.perform(app.Plan("Odinstaluj", destination=str(self.target)), lambda _: None)
        self.assertTrue((self.target / "run.py").exists())

    def test_resume_rejects_replaced_receipt(self):
        self.copy()
        (self.target / layout.RECEIPT).write_text("{}")
        with self.assertRaises(app.Error):
            app.Plan("Wznów", destination=str(self.target)).validate(self.source)

    def test_maintenance_modes_do_not_download(self):
        for mode in ("Test", "Odinstaluj"):
            with self.assertRaises(app.Error):
                app.Plan(mode, destination=str(self.target), online=True).validate(self.source)

    def test_computer(self):
        self.assertIn("Python", dict(layout.computer()))
