"""Desktop entrypoint tests without a display or downloads."""
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

import install


class Entry(unittest.TestCase):
    def test_operator_python_is_binding(self):
        with patch.dict(os.environ, {"PYTHON": "relative/python.exe"}):
            self.assertEqual(list(install.candidates()), [Path("relative/python.exe")])
            self.assertIsNone(install.select(True, {})[0])

    def test_jss_uses_selected_base_and_clean_environment(self):
        exe = Path(sys.executable)
        with patch.object(sys, "argv", ["install.py", "--from-jss"]), \
                patch.dict(os.environ, {"PYTHONPATH": "foo", "VIRTUAL_ENV": "bar"}), \
                patch.object(install, "select", return_value=(exe, "3.12")), \
                patch.object(install.subprocess, "call", return_value=7) as launch:
            self.assertEqual(install.main(), 7)
        command = launch.call_args.args[0]
        self.assertEqual(command[0], str(exe))
        self.assertEqual(command[-1], "--from-jss")
        self.assertIn("-I", command)
        self.assertEqual(launch.call_args.kwargs["cwd"], install.ROOT)
        for key in ("PYTHONPATH", "VIRTUAL_ENV"):
            self.assertNotIn(key, launch.call_args.kwargs["env"])

    def test_check_does_not_start_interactive_setup(self):
        with patch.object(sys, "argv", ["install.py", "--check"]), \
                patch.object(install, "select", return_value=(Path(sys.executable), "3.12")), \
                patch("builtins.print"), patch.object(install.subprocess, "call") as launch:
            self.assertEqual(install.main(), 0)
            launch.assert_not_called()
