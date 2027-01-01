import ast
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from unittest import TestCase
from unittest.mock import patch

from pyhandoff import cli
from pyhandoff.core.resolver import Resolver
from pyhandoff.rules.external import inspect_external
from pyhandoff.rules.platform import inspect_platform


class TargetTests(TestCase):
    def inspect(self, code, target="all"):
        tree = ast.parse(dedent(code))
        return inspect_platform(tree, Path("app.py"), target=target)

    def test_native_targets(self):
        code = """
            import winreg, fcntl, os
            os.system("cls")
            os.startfile("doc")
            os.fork()
        """
        for target, rules in [
            ("windows", ["PH402", "PH407"]),
            ("linux", ["PH401", "PH403", "PH407"]),
            ("macos", ["PH401", "PH403", "PH407"]),
            ("all", ["PH401", "PH402", "PH403", "PH407", "PH407"]),
        ]:
            with self.subTest(target=target):
                self.assertEqual([i["rule"] for i in self.inspect(code, target)], rules)

    def test_guards(self):
        self.assertEqual(self.inspect("""
            import sys as s, os as system
            from platform import system as platform_name
            if s.platform.startswith("win"):
                import winreg
                system.startfile("x")
            elif platform_name() == "Darwin":
                system.system("open .")
            else:
                system.system("xdg-open .")
            if "nt" != system.name:
                import fcntl
            else:
                system.system("pause")
            if not s.platform in ("darwin", "linux"):
                import winsound
        """), [])

    def test_partial_guard_and_unknown(self):
        wrong, uncertain = self.inspect("""
            import os
            if os.name == "posix":
                os.system("open .")
            if is_windows():
                import winreg
        """)
        self.assertEqual(wrong["platforms"], ["linux"])
        self.assertEqual(uncertain["confidence"], "low")
        self.assertEqual(uncertain["platforms"], ["linux", "macos"])

    def test_optional_import(self):
        self.assertEqual(self.inspect("""
            try:
                import winreg
            except (ImportError, ModuleNotFoundError):
                import fcntl
            try:
                from msvcrt import getch
            except ImportError:
                pass
        """), [])
        findings = self.inspect("""
            try:
                import winreg
            except ValueError:
                pass
            try:
                import fcntl
            except ImportError:
                raise
        """)
        self.assertEqual([i["rule"] for i in findings], ["PH401", "PH402"])

    def test_text_encoding(self):
        issues = self.inspect("""
            from pathlib import Path as P
            import io as stream
            p = P("notes.txt")
            p.read_text()
            p.write_text("x", encoding=None)
            stream.open("file.txt", "w")
            open("x", "rb")
            p.open("wb")
            p.open("r", -1, "utf8")
            open("a", "r", -1, "utf8")
            p.read_text(encoding="utf8")
            open("b", mode=mode)
            open("c", **kwargs)
        """)
        self.assertEqual([(i["rule"], i["line"]) for i in issues],
                         [("PH404", 5), ("PH404", 6), ("PH404", 7)])

    def test_reserved_names(self):
        code = r"""
            open("assets/CON.txt", "rb")
            open("a/b?.png", "rb")
            open("log. ", "rb")
            open("C:/ok/compare.txt", "rb")
            open("../com10.log", "rb")
        """
        self.assertEqual([i["rule"] for i in self.inspect(code)], ["PH406"] * 3)
        self.assertFalse(self.inspect(code, "linux"))

    def test_command_aliases(self):
        tree = ast.parse(dedent(r"""
            import subprocess as sp
            from os import system as execute, popen
            from subprocess import check_output as capture
            TOOL = "ffmpeg"
            command = (TOOL, "private")
            sp.run(command)
            sp.Popen(args=["git", "status"])
            sp.call("convert input.png")
            sp.check_call(["node"])
            capture(["dot"])
            execute('"C:/Program Files/app.exe" --token xyz')
            popen("/usr/bin/zip -v")
            sp.run([unknown])
            sp.run(["python3.14"])
            execute("echo hello")
        """))
        issues = inspect_external(tree, "app.py", Resolver(tree, "app.py"))
        self.assertEqual([i["detail"] for i in issues if i["rule"] == "PH501"],
                         ["ffmpeg", "git", "convert", "node", "dot", "app.exe", "zip"])
        self.assertEqual([i["detail"] for i in issues if i["rule"] == "PH507"],
                         ["C:/Program Files/app.exe", "/usr/bin/zip"])

    def test_argv_reassignment_and_mutation(self):
        tree = ast.parse(dedent("""
            import subprocess as sp
            command = ["ffmpeg", input_file]
            sp.run(command)
            command[0] = dynamic
            sp.run(command)
            command = ["git"]
            command.clear()
            sp.run(command)
        """))
        findings = inspect_external(tree, "demo.py", Resolver(tree, "demo.py"))
        self.assertEqual([i["detail"] for i in findings], ["ffmpeg"])

    def test_target_propagation(self):
        with TemporaryDirectory() as folder:
            Path(folder, "app.py").write_text(dedent("""
                import sys, os, subprocess
                if sys.platform == "win32":
                    import windows_package
                    os.environ["WIN_TOKEN"]
                    open("windows.txt")
                    cmd = "win.exe"
                else:
                    cmd = "unix-tool"
                subprocess.run([cmd])
            """), encoding="utf8")
            command = ["pyhandoff", "check", folder, "--target", "linux", "--json"]
            with patch("sys.argv", command), redirect_stdout(StringIO()) as out:
                self.assertEqual(cli.main(), 0)
                report = json.loads(out.getvalue())
            self.assertEqual(report["counts"], {"PH501": 1})
            self.assertEqual(report["issues"][0]["detail"], "unix-tool")
            self.assertEqual(report["dependencies"]["third_party"], [])
            self.assertEqual(report["resources"], [])

    def test_cli_target_json(self):
        with TemporaryDirectory() as folder:
            Path(folder, "demo.py").write_text(dedent("""
                import os, subprocess
                if os.name == "nt":
                    subprocess.run(["tool.exe"])
                else:
                    subprocess.run(["tool"])
                subprocess.run(["tool"])
            """), encoding="utf8")

            def scan(*args):
                command = ["pyhandoff", "check", folder, "--json", *args]
                with patch("sys.argv", command), redirect_stdout(StringIO()) as out:
                    self.assertEqual(cli.main(), 0)
                    return json.loads(out.getvalue())

            report = scan("--target", "linux")
            self.assertEqual(report["target"], "linux")
            self.assertEqual(report["counts"], {"PH501": 1})
            self.assertEqual(len(report["issues"][0]["references"]), 2)
            self.assertEqual(scan()["issues"], scan("--target", "all")["issues"])
            self.assertEqual(scan("--target", "windows")["counts"], {"PH501": 2})
