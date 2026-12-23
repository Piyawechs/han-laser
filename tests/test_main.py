import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class EntryPointTests(unittest.TestCase):
    def test_source_dir(self):
        with patch.object(sys, "argv", ["elsewhere/launcher.pyw"]):
            self.assertEqual(main.app_dir(), Path(__file__).resolve().parents[1])

    def test_compiled_dir(self):
        with patch.object(main, "__compiled__", object(), create=True), \
                patch.object(sys, "argv", ["dist/HanLaser/HanLaser.exe"]):
            self.assertEqual(main.app_dir(), Path("dist/HanLaser").absolute())

    def test_diag_offscreen(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, str(main.app_dir() / "main.py"), "--diag"],
                cwd=folder, env=dict(os.environ, QT_QPA_PLATFORM="invalid"),
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("diag ok", result.stdout.splitlines())
            self.assertEqual(list(Path(folder).iterdir()), [])
