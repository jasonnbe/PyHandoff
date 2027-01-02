import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pyhandoff import cli
from pyhandoff.rules.platform import inspect_platform


SAMPLE = """import os
import winreg
import fcntl
os.system("cls")
program = "program.exe"
os.startfile(program)
"""


class PlatformTests(TestCase):
    def rules(self, source, local=()):
        issues = inspect_platform(ast.parse(source), Path("app.py"), local)
        return [(item["rule"], item["line"]) for item in issues]

    def test_examples(self):
        self.assertEqual(self.rules(SAMPLE), [
            ("PH401", 2), ("PH402", 3), ("PH403", 4),
            ("PH405", 5), ("PH407", 6),
        ])

    def test_imports(self):
        self.assertEqual(self.rules(
            "import win32com.client as client, pwd\n"
            "from winreg import OpenKey, CloseKey\n"
            "from termios import tcgetattr as get\n"
            "from .fcntl import local\n"
            "import resource\n", {"resource"}
        ), [("PH401", 1), ("PH402", 1), ("PH401", 2), ("PH402", 3)])

    def test_calls(self):
        self.assertEqual(self.rules(
            "import os as system\n"
            "from os import fork as spawn\n"
            "from subprocess import run as execute\n"
            "system.system(' CLS && echo ok')\n"
            "spawn()\n"
            "execute(args=['/bin/ls', '-l'])\n"
            "execute(('My Program.EXE', 'cls'))\n"
            "system.popen('\"C:/Program Files/tool.bat\" foo')\n"
            "execute(['python'], executable='tool.cmd')\n"
        ), [("PH403", 4), ("PH407", 5), ("PH403", 6),
            ("PH405", 7), ("PH405", 8), ("PH405", 9)])

    def test_non_commands(self):
        self.assertEqual(self.rules(
            "import os, subprocess\n"
            "print('cls', 'see program.exe')\n"
            "os.system('echo cls')\n"
            "subprocess.run(['python', 'app.exe'])\n"
            "subprocess.run([])\n"
            "subprocess.run(dynamic)\n"
            "other.startfile('file')\n"
            "value = 'program.exe.txt'\n"
            "message = 'please run program.exe'\n"
            "url = 'https://example.org/app.exe'\n"
        ), [])

    def test_alias_scope(self):
        self.assertEqual(self.rules(
            "import os\n"
            "def f(os): os.startfile('item')\n"
            "def g():\n"
            "    import os as o\n"
            "    o.startfile('item')\n"
            "o.startfile('item')\n"
            "os = client\n"
            "os.startfile('item')\n"
        ), [("PH407", 5)])

    def test_cli_report(self):
        with TemporaryDirectory() as folder, patch.object(cli, "render_report") as render:
            root = Path(folder)
            (root / "app.py").write_text(SAMPLE, encoding="utf-8")
            with patch("sys.argv", ["pyhandoff", "check", folder, "-q"]):
                self.assertEqual(cli.main(), 0)
                report = render.call_args.args[0]
                checks = {c["rule"]: c for c in report["checks"]}
                for rule in ("PH401", "PH402", "PH403", "PH405", "PH407"):
                    self.assertEqual(checks[rule]["status"], "WARN")
                    self.assertEqual(checks[rule]["count"], 1)
                self.assertEqual(report["summary"]["warnings"], 5)

                (root / "broken.py").write_text("if :", encoding="utf-8")
                (root / "fcntl.py").touch()
                self.assertEqual(cli.main(), 2)
                report = render.call_args.args[0]
                checks = {c["rule"]: c for c in report["checks"]}
                self.assertEqual(checks["PH402"]["status"], "PARTIAL")
                self.assertEqual(checks["PARSE"]["status"], "ERROR")
                self.assertTrue(checks["PH401"]["incomplete"])
                self.assertEqual(checks["PH401"]["status"], "WARN")
