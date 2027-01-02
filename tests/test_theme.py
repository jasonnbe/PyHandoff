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
    def test_pycharm_line_browser(self):
        env = dict(os.environ, PYCHARM_HOSTED="1", PYHANDOFF_FORCE_COLOR="0", NO_COLOR="1")
        with TemporaryDirectory() as folder:
            package = Path(folder, "nested")
            package.mkdir()
            (package / "demo.py").write_text("import winreg", encoding="utf8")
            command = [sys.executable, "-X", "utf8", "-m", "pyhandoff", "--lang", "zh"]
            result = subprocess.check_output(
                command, input=f"{folder}\n1\n..\ndemo.py\n1\nPH401\nchecks\nissues\ndata\nnotes\nq\n",
                encoding="utf8", env=env, timeout=30,
            )
            browser = result.split("PyCharm 运行窗口 ·")[-1]
            self.assertIn("输入序号打开", browser)
            self.assertIn("nested/demo.py", browser)
            self.assertIn("PH401  L1", browser)
            self.assertIn("依赖详情", browser)
            self.assertEqual(browser.count("PyHandoff >"), 10)
            check = command + ["check", folder]
            self.assertNotIn(b"PyHandoff >", subprocess.check_output(check, input=b"", env=env, timeout=30))
            self.assertIn(b"PyHandoff >", subprocess.check_output(check + ["--browse"], input=b"", env=env, timeout=30))

    def test_force_truecolor(self):
        with patch("os.environ", {**os.environ, "PYHANDOFF_FORCE_COLOR": "1", "NO_COLOR": "1"}):
            console = create_console()
            self.assertTrue(console.is_terminal)
            self.assertEqual(console.color_system, "truecolor")
            self.assertFalse(console.no_color)
            with console.capture() as captured:
                console.print("warning", style="warning")
            self.assertIn("38;2;255;159;67", captured.get())

    def test_auto_respects_no_color(self):
        with patch("os.environ", {**os.environ, "PYHANDOFF_FORCE_COLOR": "0", "NO_COLOR": "1"}):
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
