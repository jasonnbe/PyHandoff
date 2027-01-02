import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("app.py", "pass")

    def write(self, name, source):
        (self.root / name).write_text(source, encoding="utf-8")

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "pyhandoff", "check", str(self.root), *args],
            capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("DEBUG >>>", result.stdout)
        return result.stdout

    def report(self, **kwargs):
        return json.loads(self.cli("--json", **kwargs))

    def test_external(self):
        self.write("app.py", """
from subprocess import run as launch
import os
import shutil
tool = "ffmpeg"
launch([tool, "-i", "secret-argument"])
shutil.which("ffmpeg")
os.system('"C:/Program Files/tool.exe" --help')
os.system("cls")
launch(["python", "main.py"])
launch(dynamic)
""")
        report = self.report()
        self.assertNotIn("secret-argument", json.dumps(report))
        programs = [i for i in report["issues"] if i["rule"] == "PH501"]
        self.assertEqual([p["detail"] for p in programs], ["ffmpeg", "tool.exe"])
        self.assertEqual(len(programs[0]["references"]), 2)

    def test_dependencies(self):
        self.write("app.py", "import PIL, yaml, missing_pkg, tomllib, local")
        self.write("local.py", "pass")
        self.assertEqual(self.report()["counts"], {"PH103": 1})
        self.write("requirements.txt", "Pillow>=9  # image\nPyYAML\n")
        report = self.report()
        self.assertEqual(report["counts"], {"PH101": 1})
        self.assertEqual(report["issues"][0]["detail"], "missing_pkg")
        self.write("pyproject.toml", '[project]\ndependencies = ["missing-pkg"]')
        self.assertEqual(self.report()["counts"], {})
        self.write("pyproject.toml", "[broken")
        report = self.report()
        self.assertTrue(report["summary"]["incomplete"])
        self.assertNotIn("PH101", report["counts"])

    def test_environment(self):
        self.write("app.py", """
import os as system
from os import environ as env
env["TOKEN"]
system.getenv("TOKEN")
system.getenv("OPTIONAL", "fallback")
env.get("PATH")
env["OUTPUT"] = "value"
""")
        self.assertEqual(self.report()["counts"], {"PH202": 1})
        self.write(".env.example", "OTHER=private-value")
        report = self.report()
        self.assertEqual(report["counts"], {"PH201": 1})
        self.assertEqual(len(report["issues"][0]["references"]), 2)
        self.assertNotIn("private-value", json.dumps(report))
        self.write(".env.example", "export TOKEN=")
        self.assertEqual(self.report()["counts"], {})

    def test_languages_and_file(self):
        target = self.root / "report.json"
        self.assertIn("检查结果", self.cli("--lang", "zh", "-v", "--output", str(target)))
        data = target.read_bytes()
        self.assertEqual(json.loads(data)["schema_version"], 1)
        self.cli("--output", str(target), code=2)
        self.assertEqual(target.read_bytes(), data)
        self.assertIn("Inspection Results", self.cli("--lang", "en"))
        self.assertIn("条警告", self.cli("-q", "--lang", "zh"))
        self.assertEqual(json.loads(self.cli("--lang", "zh", "--json"))["files"], ["app.py"])

    def test_errors(self):
        self.write("app.py", "if :")
        self.assertEqual(self.report(code=2)["counts"], {"PARSE": 1})
        self.assertEqual(self.cli("-v", "--json", code=2), "")
        (self.root / "app.py").unlink()
        self.assertEqual(self.cli("--json", code=1), "")

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_git_resources(self):
        self.write(".gitignore", "ignored.dat\n")
        self.write("app.py", 'open("tracked.dat", "rb")\nopen("new.dat", "rb")\nopen("ignored.dat", "rb")')
        for name in ["tracked.dat", "new.dat", "ignored.dat"]:
            self.write(name, "")
        for command in [["init", "-q"], ["add", "tracked.dat"]]:
            subprocess.run(["git", *command], cwd=self.root, check=True)
        self.assertEqual(self.report()["counts"], {"PH301": 1, "PH302": 1, "PH311": 1})

    def test_pathtest_strict_and_grouping(self):
        self.write("app.py", """import os
os.chdir("D:/Projects")
open("config.json")
open("./data/test.json")
open("../config.json")
""")
        normal = self.cli()
        self.assertIn("working directory outside", normal)
        self.assertIn("L3, L4, L5", normal)
        self.assertIn('encoding="utf-8"', normal)
        report = json.loads(self.cli("--strict", "--json", code=1))
        self.assertEqual(report["counts"], {"PH001": 1, "PH404": 3})
        for item in report["resources"]:
            self.assertEqual(item["reason"], "EXTERNAL_CWD")
            self.assertEqual(item["chdir_line"], 2)
            self.assertEqual(item["status"], "UNVERIFIED")
        self.cli("--strict", "-q", code=1)
        self.assertEqual(self.cli("-v", "--strict", code=1).count("open() has no explicit"), 3)
        self.write("app.py", "pass")
        self.cli("--strict", "--json")
        self.write("broken.py", "if :")
        self.write("app.py", 'open("config.json")')
        self.cli("--strict", "--json", code=2)
