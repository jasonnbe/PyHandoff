import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from unittest import TestCase

from pyhandoff.rules.resources import inspect_resources
from pyhandoff.rules.git import collect_git_resources


class WorkingDirectoryTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "data").mkdir()
        (self.root / "data" / "sample.txt").touch()
        (self.root / "root.txt").touch()

    def scan(self, source):
        return inspect_resources(ast.parse(dedent(source)), self.root, Path("main.py"))

    def test_project_subdirectory_and_git(self):
        found, missing, restored = self.scan("""
            from os import chdir as change
            folder = "data"
            change(folder)
            open("sample.txt")
            open("root.txt")
            change("..")
            open("root.txt")
        """)
        self.assertEqual(found["status"], "FOUND")
        self.assertEqual(list(collect_git_resources(self.root, [found])), ["data/sample.txt"])
        self.assertEqual(missing["rule"], "PH004")
        self.assertEqual(restored["status"], "FOUND")

    def test_unknown_and_file_anchor(self):
        unknown, anchored, restored = self.scan("""
            import os
            from pathlib import Path
            os.chdir(input())
            open("root.txt")
            (Path(__file__).parent / "root.txt").read_bytes()
            os.chdir(Path(__file__).parent)
            open("root.txt")
        """)
        self.assertEqual(unknown["reason"], "DYNAMIC_CWD")
        self.assertEqual([anchored["status"], restored["status"]], ["FOUND"] * 2)

    def test_branches_and_scope(self):
        inside, outside, uncertain = self.scan("""
            import os
            def helper():
                os.chdir("data")
                open("sample.txt")
            open("root.txt")
            if flag:
                os.chdir("data")
            open("sample.txt")
        """)
        self.assertEqual(inside["status"], "FOUND")
        self.assertEqual(outside["status"], "FOUND")
        self.assertEqual(uncertain["reason"], "CONDITIONAL_CWD")

    def test_reasons(self):
        out, mode, invalid = self.scan("""
            import os
            open("../outside")
            open("file", mode=dynamic)
            os.chdir("no-such-dir")
            open("file")
        """)
        self.assertEqual([i["reason"] for i in (out, mode, invalid)],
                         ["OUTSIDE_PROJECT", "UNKNOWN_MODE", "INVALID_CWD"])
