import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pyhandoff.theme import create_console


class ConsoleTests(TestCase):
    def test_force_truecolor(self):
        with patch.dict(os.environ, {"PYHANDOFF_FORCE_COLOR": "1", "NO_COLOR": "1"}):
            console = create_console()
            self.assertTrue(console.is_terminal)
            self.assertEqual(console.color_system, "truecolor")
            self.assertFalse(console.no_color)
            with console.capture() as captured:
                console.print("warning", style="warning")
            self.assertIn("38;2;255;159;67", captured.get())

    def test_auto_respects_no_color(self):
        with patch.dict(os.environ, {"PYHANDOFF_FORCE_COLOR": "0", "NO_COLOR": "1"}):
            self.assertTrue(create_console().no_color)

    def test_pycharm_captured_output(self):
        env = dict(os.environ, PYCHARM_HOSTED="1", PYTHONUNBUFFERED="1", PYHANDOFF_FORCE_COLOR="1")
        with TemporaryDirectory() as folder:
            Path(folder, "demo.py").write_text("pass", encoding="utf8")
            command = [sys.executable, "-X", "utf8", "-m", "pyhandoff", "check", folder]
            normal = subprocess.check_output(command, env=env, timeout=30)
            self.assertIn(b"\x1b[", normal)
            self.assertIn(b"100%", normal)
            self.assertIn(b"1/1", normal)
            self.assertNotIn(b"100%", subprocess.check_output(command + ["-q"], env=env, timeout=30))
            report = subprocess.check_output(command + ["--json"], env=env, timeout=30)
            self.assertNotIn(b"\x1b", report)
            self.assertEqual(json.loads(report)["files"], ["demo.py"])
