"""End-to-end DeepScan fixtures. No optional reader libraries are installed."""

import ast
import json
import os
import sys
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from unittest.mock import patch

from pyhandoff import cli
from pyhandoff.core.readers import READERS
from pyhandoff.rules.resources import inspect_resources
from pyhandoff.scanner import scan_python_files


class DeepScanTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, name, text=""):
        p = self.root / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(dedent(text).lstrip(), encoding="utf8")
        return p

    def scan(self, *flags, source=".", code=0):
        argv = ["pyhandoff", "check", str(self.root / source), "--json", *flags]
        with patch("sys.argv", argv), redirect_stdout(StringIO()) as out:
            self.assertEqual(cli.main(), code)
        return json.loads(out.getvalue())

    def test_delivery_manifest(self):
        self.write("pyproject.toml", """
            [project]
            requires-python = ">=3.9"
            dependencies = ["numpy>=2,<3"]
            [project.scripts]
            demo = "tools.start:main"
            [tool.pytest.ini_options]
            testpaths = ["qa"]
        """)
        self.write("tools/start.py", """
            import os, numpy
            val = os.environ["TOKEN"]
            path = os.getenv("CUSTOM")
            home = path if path else "default"
            if __name__ == "__main__":
                raise RuntimeError()
        """)
        self.write("qa/check.py", "import pytest\nmatch x:\n    case 1: pass")
        self.write(".env.example", "TOKEN=private-value")
        out = self.root / "handoff.json"
        result = self.scan("--manifest", str(out), "--incremental")
        project = json.loads(out.read_text(encoding="utf8"))["projects"][0]
        self.assertEqual(result["core_dependencies"], ["numpy"])
        self.assertEqual(project["entries"][0]["name"], "demo")
        self.assertEqual(project["environment"]["core"], {"CUSTOM": "OPTIONAL", "TOKEN": "REQUIRED"})
        self.assertNotIn("private-value", str(project))
        self.assertEqual(project["python"]["minimum"], "3.9")
        self.assertEqual(project["python"]["auxiliary_syntax"]["minimum"], "3.10")
        self.assertIn(">=2", project["packages"][0]["constraints"][0])
        self.assertEqual(self.scan("--incremental")["entry_points"], result["entry_points"])
        md = self.root / "交付.md"
        self.scan("--manifest", str(md), "--lang", "zh")
        text = md.read_text(encoding="utf8")
        self.assertIn("项目交付清单", text)
        self.assertNotIn("private-value", text)
        self.assertIn("demo", text)
        with patch("sys.argv", ["pyhandoff", "check", str(self.root), "--manifest", str(md), "--json"]), patch("sys.stderr", StringIO()):
            self.assertEqual(cli.main(), 2)
        self.assertEqual(md.read_text(encoding="utf8"), text)

    def test_relative_import_and_game_assets(self):
        self.write("sol/__init__.py", """
            from importlib import import_module as load
            def pick(name):
                target = '.model' if name == 'model' else '.runtime'
                return load(target, __name__)
        """)
        self.write("sol/model.py")
        self.write("sol/runtime.py")
        self.write("assets.py", 'FILES = {"a":"cat.png", "b":"dog.png"}')
        self.write("main.py", """
            from assets import FILES
            import pygame, os
            parts = ("images", "hero.bmp")
            pygame.image.load(os.path.join(*parts).replace(".bmp", ".png"))
            pygame.image.load(os.path.join("images", FILES[key]))
        """)
        r = self.scan()
        self.assertEqual(r["resources"][0]["resource"], "images/hero.png")
        self.assertEqual(r["counts"]["PH004"], 1)
        names = [c["module"] for d in r["dynamic"] for c in d["candidates"] if "module" in c]
        self.assertEqual(names, ["sol.model", "sol.runtime"])
        paths = [Path(c["resource"]).name for d in r["dynamic"] for c in d["candidates"] if "resource" in c]
        self.assertCountEqual(paths, ["cat.png", "dog.png"])

    def test_delivery_workspace_and_external(self):
        self.write("pyproject.toml", "[project]")
        self.write("main.py", "pass")
        self.write("benchmarks/pyproject.toml", "[project]")
        self.write("benchmarks/task.py")
        self.write("v1/sol/pyproject.toml", "[project]")
        self.write("v1/sol/sol/__init__.py")
        self.write("v1/sol/main.py", 'import sol; open("../data.bin", "rb")')
        self.write("v1/data.bin")
        out = self.root / "delivery.json"
        result = self.scan("--manifest", str(out), "--verify-external")
        self.assertEqual(len(result["projects"]), 2)
        project = json.loads(out.read_text(encoding="utf8"))["projects"][1]
        self.assertEqual(project["root"], "v1/sol")
        self.assertEqual(project["packages"], [])
        self.assertEqual(project["external_paths"], {"../data.bin": "FILE"})
        self.assertEqual(project["counts"]["PH008"], 1)

    def test_guard_scope_and_fallback(self):
        self.write("app.py", """
            from pathlib import Path
            import os
            p = Path("prefs")
            if p.is_file():
                p.read_bytes()
                open("unrelated", "rb")
                def later():
                    p.read_bytes()
            if not os.path.exists("maybe"):
                pass
            else:
                open("maybe", "rb")
            try:
                open("fallback", "rb")
            except FileNotFoundError:
                pass
            try:
                open("required", "rb")
            except FileNotFoundError:
                raise
            if p.is_dir():
                p.read_bytes()
            if p.exists():
                p.read_bytes()
            else:
                raise FileNotFoundError()
        """)
        rows = self.scan()["resources"]
        self.assertCountEqual([r["resource"] for r in rows if r["status"] == "OPTIONAL"],
                              ["prefs", "maybe", "fallback"])
        self.assertCountEqual([r["resource"] for r in rows if r["rule"] == "PH004"],
                              ["prefs", "prefs", "prefs", "unrelated", "required"])

    def test_generated_and_input_directories(self):
        self.write("assets/data.txt")
        self.write("app.py", """
            from pathlib import Path
            import os
            p = Path("scratch")
            p.write_bytes(b"data")
            p.read_bytes()
            os.makedirs("out")
            os.listdir("out")
            if flag:
                p.touch()
            p.read_bytes()
            Path("assets").iterdir()
            Path("absent").iterdir()
            os.scandir(path="missing")
            os.listdir()
        """)
        with patch("os.environ", dict(os.environ, LOCALAPPDATA=str(self.root / "cache"))):
            result = self.scan("--incremental")
            self.assertEqual(result["counts"], {"PH004": 1, "PH006": 2})
            self.assertEqual([r["status"] for r in result["resources"]],
                             ["GENERATED", "GENERATED", "MISSING", "DIRECTORY", "MISSING", "MISSING"])
            self.assertEqual(self.scan("--incremental")["resources"], result["resources"])

    def test_directory_is_not_a_git_file(self):
        from pyhandoff.rules.git import collect_git_resources
        self.write("sub/assets/data")
        self.write("sub/app.py", 'import os; os.listdir("assets")')
        result = self.scan("--strict", code=1)
        self.assertEqual(result["counts"], {"PH003": 1})
        self.assertEqual(collect_git_resources(self.root, result["resources"]), {})

    def test_more_readers_and_processes(self):
        self.write("app.py", """
            import gzip, bz2, os, pandas, pdfminer.high_level, tensorflow as tf
            gzip.open("text.gz", "rt")
            gzip.open("binary.gz", "rb")
            bz2.open("encoded.bz2", "rt", encoding="utf8")
            gzip.GzipFile("output.gz", "wb")
            pandas.read_parquet("data/*.parquet")
            pdfminer.high_level.extract_text(pdf_file="report.pdf")
            tf.saved_model.load(export_dir="model")
            os.execvp("ffmpeg", ["ffmpeg"])
            os.spawnv(os.P_WAIT, "convert", ["convert"])
        """)
        result = self.scan()
        for rule, count in (("PH404", 1), ("PH004", 4), ("PH006", 1), ("PH501", 2)):
            self.assertEqual(result["counts"].get(rule), count, result["counts"])
        self.assertNotIn("PH406", result["counts"])

    def test_external_root_does_not_hide_other_imports(self):
        self.write("app.py", """
            import sys
            sys.path.insert(0, sys.argv[1])
            try:
                from supplied.runtime import run
                import unrelated
            except ImportError:
                raise
        """)
        result = self.scan()
        self.assertEqual(result["core_dependencies"], ["unrelated"])
        self.assertEqual(result["auxiliary_dependencies"][0]["module"], "supplied")
        self.write("other.py", "import supplied")
        self.assertIn("supplied", self.scan()["core_dependencies"])

    def test_environment_scope_and_optional_values(self):
        self.write(".env.dist", "KNOWN=private-text")
        self.write("app.py", """
            import os
            if os.getenv("DEBUG_SWITCH"):
                pass
            value = os.getenv("COLOR") or "blue"
            nested = os.getenv("A", os.getenv("B", "default"))
            x = os.environ["KNOWN"]
            y = os.environ["REQUIRED"]
        """)
        self.write("test_tool.py", 'import os; x = os.environ["TEST_ONLY"]')
        result = self.scan()
        self.assertEqual([i["detail"] for i in result["issues"]], ["REQUIRED"])
        self.assertIn("TEST_ONLY", result["auxiliary_environment"])
        self.assertNotIn("private-text", str(result))
        self.assertEqual(self.scan(source="test_tool.py")["counts"], {"PH201": 1})

    def test_python_range_and_syntax_cache(self):
        self.write("pyproject.toml", '[project]\nrequires-python = ">=3.8,!=3.10.*,<3.13"')
        self.write("demo.py", "match value:\n    case 1: pass")
        with patch("os.environ", dict(os.environ, LOCALAPPDATA=str(self.root / "cache"))):
            first = self.scan("--incremental")["python_version"]
            self.assertEqual(first["minimum"], "3.11")
            self.assertEqual(first["upper_bound"], "<3.13")
            self.assertEqual(first["syntax_minimum"], "3.10")
            self.assertEqual(first["evidence"]["line"], 1)
            self.assertEqual(self.scan("--incremental")["python_version"], first)
            self.write("pyproject.toml", '[project]\nrequires-python = "<3.10"')
            self.assertTrue(self.scan("--incremental")["python_version"]["conflict"])

    def test_python_declaration_formats(self):
        self.write("main.py", "pass")
        self.assertIsNone(self.scan()["python_version"]["minimum"])
        self.write("setup.py", 'setup(python_requires="~=3.9.2")\nraise RuntimeError()')
        info = self.scan()["python_version"]
        self.assertEqual((info["minimum"], info["upper_bound"]), ("3.9.2", "<3.10"))
        self.write("setup.cfg", "[options]\npython_requires = ==3.11.*")
        self.assertEqual(self.scan()["python_version"]["upper_bound"], "<3.12")
        self.write("pyproject.toml", '[tool.poetry.dependencies]\npython = "^3.10"')
        self.write("Pipfile", '[requires]\npython_version = "3.12"')
        info = self.scan()["python_version"]
        self.assertEqual((info["minimum"], info["upper_bound"], info["target"]), ("3.10", "<4", "3.12"))
        self.write("pyproject.toml", '[project]\nrequires-python = "broken"')
        self.assertTrue(self.scan()["python_version"]["incomplete"])

    def test_python_local_metadata(self):
        from pyhandoff.output import version_fields
        self.write("app.py", "import numpy\nprint(f'{1}')")
        self.write("pyproject.toml", '[project]\nrequires-python = ">=3.8"')
        self.write(".venv/Lib/site-packages/numpy-2.6.dist-info/METADATA",
                   "Name: numpy\nVersion: 2.6\nRequires-Python: >=3.12,<3.15\n")
        self.write(".venv/Lib/site-packages/unused-1.dist-info/METADATA",
                   "Name: unused\nVersion: 1\nRequires-Python: <3.9\n")
        result = self.scan()
        info = result["python_version"]
        self.assertEqual(info["minimum"], "3.8")
        self.assertIsNone(info["upper_bound"])
        self.assertEqual(info["environment"]["minimum"], "3.12")
        self.assertEqual(info["environment"]["upper_bound"], "<3.15")
        self.assertEqual(dict(version_fields(result))["Python minimum (est.)"], "3.8")

    def test_delivery_resource_identity(self):
        self.write("Assets/Photo.PNG")
        self.write("json.py")
        self.write("src/email/__init__.py")
        self.write("pkg/random.py")
        self.write("main.py", """
            open("../shared.png", "rb")
            open("assets/photo.png", "rb")
            open("Assets/Photo.PNG", "rb")
            open(input(), "rb")
        """)
        result = self.scan("--impact", "Assets/Photo.PNG")
        self.assertEqual(result["counts"], {"PH008": 1, "PH009": 1, "PH109": 2})
        self.assertEqual([r["line"] for r in result["impact"]["references"]], [2, 3])
        self.assertEqual(result["resources"][1]["local_path"], "Assets/Photo.PNG")
        self.assertNotIn("PH109", self.scan("--ignore-rule", "ph109")["counts"])
        self.assertEqual(next(c["coverage_percent"] for c in result["checks"] if c["rule"] == "PH008"), 75)

    def test_scopes_aliases_and_mapping(self):
        self.write("settings.py", 'FILES = {"logo": "Hero"}')
        self.write("main.py", """
            import settings as cfg
            import os as system
            join = system.path.join
            reader = open
            name = cfg.FILES["logo"].lower()
            name += f"{7:03d}.png"
            reader(join("img", name), "rb")
            filename = "outer"
            class C:
                filename = "class"
                def method(self):
                    reader(filename, "rb")
            def f():
                reader(filename, "rb")
                filename = "local"
            open("/".join(["assets", "a.png"]), "rb")
        """)
        result = self.scan()
        self.assertEqual([r["resource"] for r in result["resources"]], ["img/hero007.png", "outer", "assets/a.png"])
        self.assertEqual([r["line"] for r in result["dynamic"]], [14])

    def test_incremental_reexports_keep_unrelated_cache(self):
        self.write("settings.py", 'LIB = "oldpkg"')
        self.write("bridge.py", "from settings import LIB")
        self.write("main.py", "from bridge import LIB; __import__(LIB)")
        self.write("unrelated.py", "import independent")
        with patch("os.environ", dict(os.environ, LOCALAPPDATA=str(self.root / "cache"))):
            self.assertIn("oldpkg", self.scan("--incremental")["core_dependencies"])
            self.assertEqual(self.scan("--incremental")["incremental"]["reused"], 4)
            self.write("settings.py", 'LIB = "newpkg"')
            result = self.scan("--incremental")
            self.assertGreaterEqual(result["incremental"]["reused"], 1)
            self.assertEqual(result["core_dependencies"], ["independent", "newpkg"])

    def test_incremental_edits_and_resources(self):
        self.write("main.py", "from settings import IMAGE\nopen(IMAGE, 'rb')")
        self.write("settings.py", "IMAGE = 'a.dat'")
        self.write("other.py", "import winreg")
        with patch("os.environ", dict(os.environ, LOCALAPPDATA=str(self.root / "cache"))):
            cold = self.scan("--incremental")
            self.assertEqual(cold["incremental"]["reused"], 0)
            self.write("a.dat")
            warm = self.scan("--incremental")
            self.assertEqual(warm["incremental"]["reused"], 2)
            self.assertNotIn("PH004", warm["counts"])
            self.write("other.py", "pass")
            self.assertNotIn("PH401", self.scan("--incremental")["counts"])
            self.write("settings.py", "IMAGE = 'b.dat'")
            result = self.scan("--incremental")
            self.assertEqual(result["resources"][0]["resource"], "b.dat")
            self.assertEqual(result["counts"], {"PH004": 1})
            self.assertEqual(self.scan("--incremental", "--target", "linux")["incremental"]["reused"], 0)

    def test_project_type_and_advice(self):
        from pyhandoff.explain import ADVICE
        self.assertEqual(ADVICE.keys(), cli.RULE_NAMES.keys())
        self.write("main.py", "import pygame")
        self.write("samples/demo.py", "import flask")
        self.write("notebooks/example.py")
        result = self.scan("--explain", "ph311", "--lang", "zh")
        self.assertIn("源码", result["advice"])
        result = self.scan()
        self.assertEqual(result["project_type"], "game")
        self.assertEqual(result["file_roles"]["notebooks/example.py"], "notebooks")
        self.assertEqual(result["core_dependencies"], ["pygame"])

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_local_commit_and_batch(self):
        from pyhandoff.rules import git
        def run(*args):
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=unused", *args],
                           cwd=self.root, check=True)
        run("init", "-q")
        self.write("sub/main.py", 'open("a b.dat", "rb")\nopen("hidden.dat", "rb")')
        self.write("sub/.env", "PASSWORD=never-print-this")
        self.write("sub/.env.example")
        self.write("sub/.gitignore", "hidden.dat\nignored.py\n")
        run("add", "-f", "sub")
        run("commit", "-qm", "fixture")
        self.write("sub/a b.dat")
        self.write("sub/hidden.dat")
        self.write("sub/new.py")
        self.write("sub/ignored.py")
        run("add", "sub/new.py", "sub/a b.dat")
        with patch.object(git, "run_git", wraps=git.run_git) as calls:
            current = self.scan(source="sub")
            self.assertEqual(sum(c.args[1][0] == "check-ignore" for c in calls.call_args_list), 1)
        self.assertEqual(current["counts"], {"PH205": 1, "PH311": 1, "PH302": 1})
        self.assertNotIn("never-print-this", str(current))
        result = self.scan("--virtual-clone", "HEAD", source="sub")
        self.assertEqual(result["counts"], {"PH205": 1, "PH311": 2, "PH312": 2})
        self.assertEqual(result["delivery"]["missing_resources"], ["a b.dat", "hidden.dat"])
        self.assertEqual(result["delivery"]["env_files"], [".env"])
        self.assertTrue(result["delivery"]["commit"])
        self.assertEqual(self.scan(source="sub")["counts"], current["counts"])
        self.write("sub/main.py", 'open("a b.dat", "rb")')
        output = self.root / "handoff.json"
        self.scan("--manifest", str(output), source="sub")
        snapshot = json.loads(output.read_text(encoding="utf8"))["projects"][0]["git"]
        self.assertEqual(snapshot["commit"], result["delivery"]["commit"])
        self.assertEqual(snapshot["staged"], ["a b.dat", "new.py"])
        self.assertEqual(snapshot["modified"], ["main.py"])
        self.assertIn("new.py", snapshot["missing"])

    def test_detect_versioned_project_root(self):
        self.write("1/sol/requirements.txt", "numpy\ntorch")
        self.write("1/sol/sol/__init__.py", "raise RuntimeError('never import me')")
        self.write("1/sol/sol/model.py", "import torch\nFILE = 'weights.bin'")
        self.write("1/sol/benchmark.py", "from sol.model import FILE\nimport numpy\nopen(FILE, 'rb')")
        self.write("1/sol/weights.bin")
        auto = self.scan("--strict")
        direct = self.scan(source="1/sol")
        self.assertEqual(auto["project_root"], "1/sol")
        self.assertEqual(auto["root_marker"], "requirements.txt")
        self.assertEqual(auto["dependencies"]["local"], ["sol"])
        self.assertEqual(auto["dependencies"]["third_party"], ["numpy", "torch"])
        self.assertEqual(auto["resources"][0]["status"], "FOUND")
        for key in ("files", "dependencies", "dependency_status", "checks", "resources", "issues"):
            self.assertEqual(auto[key], direct[key])
        pinned = self.scan("--no-auto-root")
        self.assertEqual(pinned["project_root"], ".")
        self.assertIn("PH103", pinned["counts"])

    def test_isolate_projects_and_preserve_outer_files(self):
        self.write("runner.py", "import sys")
        self.write("1/lib/requirements.txt", "numpy")
        self.write("1/lib/shared/__init__.py")
        self.write("1/lib/app.py", "import shared, numpy")
        self.write("2/lib/pyproject.toml", "[project]\ndependencies = []")
        self.write("2/lib/app.py", "import shared, numpy")
        report = self.scan("--strict", code=1)
        self.assertEqual(report["summary"]["files"], 4)
        projects = {p["project_root"]: p for p in report["projects"]}
        self.assertEqual(projects["."]["files"], ["runner.py"])
        self.assertEqual(projects["1/lib"]["dependencies"]["local"], ["shared"])
        self.assertEqual(projects["1/lib"]["counts"], {})
        self.assertEqual(projects["2/lib"]["counts"], {"PH101": 2})
        self.write("2/lib/broken.py", "if :")
        self.assertEqual(self.scan("--strict", code=2)["summary"]["errors"], 1)

    def test_nested_src_and_package_layouts_without_declarations(self):
        self.write("versions/a/src/kit/__init__.py")
        self.write("versions/a/app.py", "import kit, missing")
        self.write("versions/b/kit/__init__.py")
        self.write("versions/b/app.py", "import kit")
        first, second = self.scan()["projects"]
        self.assertEqual(first["project_root"], "versions/a")
        self.assertEqual(first["issues"][0]["detail"], "missing")
        self.assertEqual(second["project_root"], "versions/b")
        self.assertEqual(second["dependencies"]["local"], ["kit"])

    def test_nested_ignore_and_explicit_parent(self):
        self.write("v1/requirements/base.txt", "numpy")
        self.write("v1/app.py", "import numpy")
        self.write("v1/.pyhandoffignore", "generated/")
        self.write("v1/generated/broken.py", "if :")
        self.write("v1/extra/test.py", "if :")
        self.write("v1/.venv/ignored.py", "if :")
        self.write(".pyhandoffignore", "v1/outer.py")
        self.write("v1/outer.py", "if :")
        result = self.scan("--exclude", "extra/*")
        self.assertEqual(result["files"], ["app.py"])
        self.assertEqual(result["dependency_status"], {"numpy": "DECLARED"})
        self.write("pyproject.toml", "[project]\ndependencies = []")
        result = self.scan("--exclude", "generated", "--exclude", "extra")
        self.assertEqual(result["project_root"], ".")
        self.assertEqual(result["counts"], {"PH101": 1})

    def test_nested_helpers_and_package_exports(self):
        self.write("src/game/__init__.py", "from .paths import asset as image")
        self.write("src/game/paths.py", """
            from pathlib import Path
            ROOT = Path(__file__).parent
            def folder():
                return ROOT / "assets"
            def asset(name, *, ext=".png"):
                base = folder()
                return base / (name + ext)
            raise RuntimeError("never execute")
        """)
        self.write("app.py", """
            from game import image as load
            open(load("logo"), "rb")
            load("icon", ext=".jpg").read_bytes()
        """)
        self.write("src/game/assets/logo.png")
        report = self.scan()
        self.assertEqual([(r["resource"], r["status"]) for r in report["resources"]],
                         [("src/game/assets/logo.png", "FOUND"), ("src/game/assets/icon.jpg", "MISSING")])
        self.assertIn("paths.py:asset", str(report["resources"]))
        self.assertEqual(report["dynamic"], [])

    def test_package_data_cwd_icons_and_program_probe(self):
        self.write("src/pkg/__init__.py")
        self.write("src/pkg/data.gz")
        self.write("examples/data.zip")
        self.write("examples/a.png")
        self.write("examples/demo.py", """
            import subprocess, gzip, zipfile, os
            from pathlib import Path as P
            from importlib.resources import files
            from PIL import Image
            gzip.open(files("pkg") / "data.gz", "rb")
            zipfile.ZipFile(P.cwd() / "data.zip")
            icons = {"a": "a.png", "b": "b.png"}
            images = {k: Image.open(path) for k, path in icons.items()}
            subprocess.check_output("dot -V".split())
            cmd = "find . -name " + name + ".rst"
            os.popen(cmd)
        """)
        report = self.scan()
        self.assertEqual([r["status"] for r in report["resources"]], ["FOUND", "CWD_RISK"])
        loop, = report["dynamic"]
        self.assertEqual([c["status"] for c in loop["candidates"]], ["CWD_RISK", "MISSING"])
        self.assertEqual([i["detail"] for i in report["issues"] if i["rule"] == "PH501"], ["dot", "find"])

    def test_constant_wrapper_is_not_dynamic(self):
        self.write("app.py", """
            def load():
                return open("asset.dat", "rb")
            load()
        """)
        self.write("asset.dat")
        report = self.scan()
        self.assertEqual(report["dynamic"], [])
        self.assertEqual(len(report["resources"]), 1)

    def test_reader_wrapper(self):
        self.write("pkg/io_utils.py", """
            from pathlib import Path
            def load(name):
                p = Path(__file__).parent / (name + ".json")
                return p.read_text(encoding="utf8")
        """)
        self.write("app.py", """
            from pkg.io_utils import load
            load("settings")
            load("missing")
        """)
        self.write("pkg/settings.json")
        report = self.scan()
        items = [d for d in report["dynamic"] if d["reason"] == "CALL_ARGUMENT"]
        self.assertEqual([d["candidates"][0]["status"] for d in items], ["FOUND", "MISSING"])
        self.assertEqual(items[0]["definition"], "pkg/io_utils.py")
        self.assertEqual(items[0]["file"], "app.py")
        self.assertNotIn("PH004", report["counts"])

    def test_dynamic_resources(self):
        self.write("app.py", """
            import os
            from pathlib import Path
            for name in ["foo","bar"]:
                open(f"{name}.txt","rb")
            p = Path(os.getenv("ASSET_FILE", "default.txt"))
            p.read_bytes()
            open(input(), "rb")
            open(input(), "wb")
            [open("items/" + item, "rb") for item in ("a", "b")]
            path = Path(input())
            path.read_bytes()
            client.open(input())
        """)
        self.write("foo.txt")
        with patch("os.environ", dict(os.environ, ASSET_FILE="private-value")):
            report = self.scan()
        self.assertNotIn("private-value", str(report))
        self.assertEqual(report["resources"], [])
        self.assertNotIn("PH004", report["counts"])
        self.assertTrue(next(c["incomplete"] for c in report["checks"] if c["rule"] == "PH004"))
        items = report["dynamic"]
        self.assertEqual([d["reason"] for d in items],
                         ["LOOP", "ENV_DEFAULT", "DYNAMIC_PATH", "LOOP", "DYNAMIC_PATH"])
        self.assertEqual([(c["resource"], c["status"]) for c in items[0]["candidates"]],
                         [("foo.txt", "FOUND"), ("bar.txt", "MISSING")])
        self.assertEqual(items[1]["candidates"][0]["resource"], "default.txt")
        self.assertEqual(items[2]["line"], 7)

    def test_branch_target_and_selection(self):
        self.write("cfg.py", """
            import sys
            if sys.platform == "win32":
                NAME = "win"
            else:
                NAME = "unix"
        """)
        self.write("app.py", """
            from cfg import NAME
            open(NAME + ".txt", "rb")
            d = {"a":"first", "b":"second"}
            open(d.get("b"), "rb")
            open(d[input()], "rb")
            open("yes" if flag else "no", "rb")
        """)
        report = self.scan()
        self.assertEqual([d["reason"] for d in report["dynamic"]], ["BRANCH", "SELECTION", "BRANCH"])
        self.assertEqual([r["resource"] for r in self.scan("--target", "windows")["resources"]],
                         ["win.txt", "second"])

    def test_commands_imports_and_unknown_notebook(self):
        self.write("app.py", """
            import sys, os, subprocess as sp
            from importlib import import_module as load
            load(input())
            sp.run([input(), "private-argument"])
            sp.run([sys.executable, input()])
            os.system(f"ffmpeg -i {source}")
            os.system(f"convert{suffix} -h")
        """)
        self.write("x.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": "open(input(), 'rb')"}]}))
        report = self.scan()
        self.assertNotIn("private-argument", str(report))
        self.assertEqual([i["detail"] for i in report["issues"] if i["rule"] == "PH501"], ["ffmpeg"])
        self.assertEqual([d["reason"] for d in report["dynamic"]],
                         ["DYNAMIC_IMPORT", "DYNAMIC_COMMAND", "DYNAMIC_COMMAND", "DYNAMIC_PATH"])
        self.assertEqual(report["dynamic"][-1]["cell_line"], 1)
        self.assertTrue(all(c["incomplete"] for c in report["checks"]
                            if c["rule"] in {"PH103", "PH501", "PH403"}))

    def test_runtime_choices_and_opaque_code(self):
        self.write("app.py", """
            from importlib import import_module as load
            import os
            load('winreg')
            load('plugin_a' if flag else 'plugin_b')
            os.system("ffmpeg -v" if flag else "sox private-argument")
            exec("raise RuntimeError('private-code')")
        """)
        report = self.scan("--target", "linux")
        self.assertEqual(report["counts"], {"PH401": 1})
        modules, commands, code = report["dynamic"]
        self.assertEqual(modules["candidates"], [{"module": "plugin_a"}, {"module": "plugin_b"}])
        self.assertEqual(commands["candidates"], [{"program": "ffmpeg"}, {"program": "sox"}])
        self.assertEqual(code["reason"], "RUNTIME_CODE")
        self.assertNotIn("private-", str(report))
        checks = {c["rule"]: c for c in report["checks"]}
        self.assertEqual(checks["PH401"]["coverage"], "PARTIAL")
        self.assertEqual(checks["PH401"]["severity"], "WARN")
        self.assertEqual(checks["PH407"]["status"], "PASS")
        self.assertEqual(report["summary"]["runtime_calls"], 1)

    def test_opaque_code_does_not_skip_static_rules(self):
        self.write("core.py", "exec(dynamic)\neval(text)\npath = 'data.csv'")
        self.write("graph.py", "path = shortest_path(graph)")
        report = self.scan()
        checks = {c["rule"]: c for c in report["checks"]}
        self.assertEqual(checks["PH001"]["inspected"], 1)
        self.assertEqual(checks["PH001"]["status"], "PASS")
        self.assertEqual(checks["PH401"]["analyzed_files"], 2)
        self.assertEqual(checks["PH401"]["unresolved"], 0)
        self.assertEqual(checks["PH401"]["status"], "PASS")
        self.assertEqual(checks["PH501"]["status"], "N/A")
        self.assertEqual(report["summary"]["runtime_calls"], 2)
        self.assertTrue(report["summary"]["incomplete"])
        self.assertEqual(report["summary"]["skipped"], 0)
        self.assertEqual(report["summary"]["partial"], 0)

    def test_partial_coverage_is_independent_of_findings(self):
        self.write("core.py", """
            open("missing.dat", "rb")
            open(input(), "rb")
        """)
        report = self.scan()
        checks = {c["rule"]: c for c in report["checks"]}
        self.assertEqual(checks["PH004"]["status"], "WARN")
        self.assertEqual(checks["PH004"]["coverage"], "PARTIAL")
        self.assertEqual(checks["PH004"]["reasons"], {"DYNAMIC_PATH": 1})
        self.assertEqual(checks["PH004"]["inspected"], 2)
        self.assertEqual(checks["PH003"]["status"], "PARTIAL")
        self.assertEqual(checks["PH001"]["unresolved"], 1)
        self.assertEqual(checks["PH401"]["status"], "PASS")
        self.assertEqual(checks["PH301"]["status"], "SKIP")
        self.assertEqual(report["summary"]["skipped"], 2)

    def test_auxiliary_only_and_mixed_imports(self):
        self.write("examples/app.py", "import flask, shared")
        self.write("tools/team.py", "import requests")
        self.write("src/pkg/tests/check.py", "import pytest")
        self.write("docs/conf.py", "import sphinx")
        self.write("benchmarks/demo.py", "import perf")
        self.write("src/pkg/core.py", "import os")
        report = self.scan("--strict")
        self.assertEqual(report["counts"], {})
        self.assertEqual(len(report["auxiliary_dependencies"]), 6)
        self.assertEqual(report["core_dependencies"], [])
        self.write("src/pkg/tools/worker.py", "import shared")
        self.assertEqual(self.scan()["issues"][0]["detail"], "shared")
        self.write("requirements.txt", "pytest")
        report = self.scan("--strict", code=1)
        self.assertEqual(report["counts"], {"PH101": 1})
        self.assertEqual(report["issues"][0]["file"], "src/pkg/tools/worker.py")
        self.assertEqual(report["core_dependencies"], ["shared"])
        self.assertEqual([ref["scope"] for ref in report["dependency_usage"]["shared"]], ["core", "examples"])
        self.assertEqual({a["module"] for a in report["auxiliary_dependencies"]},
                         {"flask", "requests", "sphinx", "perf"})
        self.assertEqual(report["dependency_status"]["pytest"], "DECLARED")

    def test_dynamic_environment_is_local(self):
        self.write("app.py", "import os\nos.getenv(input())")
        checks = {c["rule"]: c for c in self.scan()["checks"]}
        self.assertEqual(checks["PH202"]["reasons"], {"UNKNOWN_KEY": 1})
        self.assertEqual(checks["PH202"]["status"], "PARTIAL")
        self.assertEqual(checks["PH401"]["status"], "PASS")

    def test_malformed_environment_template(self):
        self.write("app.py", "import os\nos.environ['CONFIG_KEY']")
        self.write(".env.example", "invalid line")
        report = self.scan()
        checks = {c["rule"]: c for c in report["checks"]}
        self.assertEqual(checks["PH201"]["reasons"], {"ENV_TEMPLATE": 1})
        self.assertEqual(checks["PH202"]["status"], "PASS")
        self.assertEqual(report["summary"]["partial"], 1)
        self.assertEqual(report["counts"], {})

    def test_expansion_limits(self):
        self.write("app.py", """
            def recurse(name):
                return recurse(name)
            open(recurse('x'), 'rb')
            for name in %r:
                open(name, 'rb')
        """ % [str(i) for i in range(17)])
        report = self.scan()
        self.assertEqual([d["candidates"] for d in report["dynamic"]], [[], []])
        self.assertEqual(report["counts"], {})

    def test_src_relative_import_chain(self):
        self.write("src/game/settings.py", """
            from pathlib import Path as P
            ROOT = P(__file__).resolve().parent / "assets"
            KEY = "GAME_" + "TOKEN"
        """)
        self.write("src/game/constants.py", "from .settings import ROOT\nIMAGE = ROOT / 'hero.png'")
        self.write("src/game/main.py", """
            from .constants import IMAGE as hero
            import game.settings as cfg
            from PIL import Image
            from os import environ as env
            Image.open(hero)
            open(cfg.ROOT / "other.dat", "rb")
            env[cfg.KEY]
        """)
        self.write("src/game/assets/hero.png")
        self.write(".env.example", "OTHER=secret")
        self.write("requirements.txt", "Pillow")
        report = self.scan()
        self.assertEqual([r["status"] for r in report["resources"]], ["FOUND", "MISSING"])
        self.assertIn("settings.py:ROOT", str(report["resources"][0]["origins"]))
        self.assertEqual(report["counts"], {"PH004": 1, "PH201": 1})
        self.assertIn("GAME_TOKEN", str(report["issues"]))
        self.assertNotIn("secret", str(report))

    def test_recursive_modules(self):
        self.write("a.py", "from b import B\nA = B")
        self.write("b.py", "from a import A\nB = A")
        self.write("app.py", "from a import A\nopen(A, 'rb')")
        self.assertEqual(self.scan()["resources"], [])

    def test_single_file_local_imports(self):
        self.write("main.py", "import helpers, app, srcpkg")
        self.write("helpers.py", "if :")
        self.write("app/__init__.py", "raise RuntimeError()")
        self.write("src/srcpkg/__init__.py", "if :")
        result = self.scan(source="main.py")
        self.assertEqual(result["dependencies"]["local"], ["app", "helpers", "srcpkg"])
        self.assertEqual(result["files"], ["main.py"])
        self.assertEqual(result["counts"], {})

    def test_types_includes_excludes(self):
        for name in ("main.pyw", "api.pyi", "dist/x.py", "work/pyvenv.cfg", "work/h.py",
                     "demo.ipynb", "docs/extra.py", "docs/nested/__init__.py", "ignored.py"):
            self.write(name)
        self.write(".pyhandoffignore", "# comment\nignored.py\ndocs/nested/")
        self.assertEqual(self.scan("--no-notebooks", "--exclude", "docs/*")["files"], ["main.pyw"])
        self.assertEqual(self.scan("--no-notebooks", "--stubs", "--exclude", "docs")["files"],
                         ["api.pyi", "main.pyw"])
        self.assertEqual(self.scan(source="api.pyi")["files"], ["api.pyi"])
        self.assertEqual(len(scan_python_files(self.root)), 3)

    def test_notebook_cells(self):
        cells = [
            {"cell_type": "markdown", "source": "import unused"},
            {"cell_type": "code", "source": ["%matplotlib inline\n", "DATA = 'data.csv'"]},
            {"cell_type": "code", "source": "%%bash\nexit 1"},
            {"cell_type": "code", "source": "import pandas as pd\npd.read_csv(DATA)",
             "outputs": [{"text": "sensitive-output"}]},
        ]
        self.write("demo.ipynb", json.dumps({"cells": cells}))
        report = self.scan()
        self.assertNotIn("sensitive-output", str(report))
        self.assertEqual(report["dependencies"]["third_party"], ["pandas"])
        item, = report["resources"]
        self.assertEqual((item["resource"], item["cell"], item["cell_line"]), ("data.csv", 4, 2))
        self.assertEqual(next(i["cell"] for i in report["issues"] if i["rule"] == "PH004"), 4)

    def test_notebook_parse_recovery(self):
        self.write("x.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": "bad("},
            {"cell_type": "code", "source": 'open("still.txt", "rb")'},
        ]}))
        report = self.scan(code=2)
        self.assertEqual(report["counts"], {"PARSE": 1, "PH004": 1})

    def test_runtime_imports(self):
        self.write("app.py", """
            from typing import TYPE_CHECKING as typing_only
            import importlib as il
            if typing_only:
                import fake_type
            try:
                import optional
            except ImportError:
                pass
            lib = 'yaml'
            il.import_module(lib)
            __import__('cv2.dnn')
            il.import_module(unknown)
        """)
        self.write("requirements.txt", "pyyaml\nopencv-python-headless")
        report = self.scan()
        self.assertEqual(report["dependencies"]["third_party"], ["cv2", "yaml"])
        self.assertEqual(report["counts"], {})

    def test_pip_recursion(self):
        self.write("requirements.txt", "-r deps/base.txt\n-r deps/base.txt\n--index-url https://example.org")
        self.write("deps/base.txt", "--requirement ../requirements.txt\nrequests>=2 # app")
        self.write("main.py", "import requests, absent")
        self.assertEqual(self.scan()["counts"], {"PH101": 1})
        self.write("requirements.txt", "-r ../external.txt")
        report = self.scan()
        self.assertTrue(report["summary"]["incomplete"])
        self.assertNotIn("PH101", report["counts"])

    def test_package_managers(self):
        self.write("main.py", "import yaml, cv2, requests, torch, skimage, docx, dotenv, psycopg2")
        self.write("pyproject.toml", """
            [project]
            dependencies = ["requests"]
            [project.optional-dependencies]
            image = ["scikit-image"]
            [tool.poetry.dependencies]
            python = "^3.10"
            opencv-contrib-python = "*"
            [tool.poetry.group.dev.dependencies]
            pyyaml = "*"
            [dependency-groups]
            db = ["psycopg2-binary"]
        """)
        self.write("setup.cfg", "[options]\ninstall_requires =\n    python-docx")
        self.write("Pipfile", '[packages]\ntorch = "*"')
        self.write("requirements/dev.txt", "python-dotenv")
        report = self.scan()
        self.assertEqual(report["counts"], {})
        self.assertEqual(len(report["dependency_status"]), 8)

    def test_setup_never_executes(self):
        marker = self.root / "marker"
        self.write("setup.py", f"""
            from setuptools import setup
            from pathlib import Path
            Path({str(marker)!r}).touch()
            setup(install_requires=["requests"], extras_require={{"dev": ["pytest"]}})
        """)
        self.write("app.py", "import requests, pytest")
        report = self.scan()
        self.assertFalse(marker.exists())
        self.assertEqual(report["counts"], {"PH001": 1})  # Absolute marker in the source.
        self.assertEqual(report["dependency_status"]["pytest"], "DECLARED")
        self.assertEqual(report["dependency_status"]["requests"], "DECLARED")

    def test_expression_forms(self):
        self.write("demo.py", """
            from pathlib import Path as P
            import os
            paths = {"table": "rows.csv"}
            files = ["a.jpg", "b.jpg"]
            open(paths["table"], "rb")
            open("folder/{name}".format(name=files[1]), "rb")
            open("folder/%s.%s" % ("hero", "png"), "rb")
            open(P(__file__).with_suffix(".json"), "rb")
            open(P(__file__).with_name("settings.toml"), "rb")
            open(os.path.basename("folder/data.npy"), "rb")
            open("{0.__class__}".format("unsafe"), "rb")
            open("{:1000000000}".format(2), "rb")
            paths["table"] = dynamic
            open(paths["table"], "rb")
        """)
        self.assertEqual([i["resource"] for i in self.scan()["resources"]],
                         ["rows.csv", "folder/b.jpg", "folder/hero.png", "demo.json",
                          "settings.toml", "data.npy"])

    def test_real_reader_keywords(self):
        self.write("app.py", """
            import torch as t, numpy as np, pandas as pd
            from PIL import Image as Img
            from scipy.io import loadmat as read
            import cv2
            t.load(f="weights.pt")
            np.loadtxt(fname="rows.txt")
            pd.read_excel(io="table.xlsx")
            Img.open(fp="logo.png")
            read(file_name="data.mat")
            cv2.imread(filename="image.jpg")
            pd.read_json('{"a":1}')
            pd.read_parquet("s3://bucket/x")
            np.save("result.npy", arr)
            t.save(model, "model.pt")
        """)
        self.assertEqual(self.scan()["counts"]["PH004"], 6)

    def test_catalog_positional_and_keyword(self):
        for function, keywords in READERS.items():
            with self.subTest(reader=function):
                keyword = sorted(keywords)[0]
                tree = ast.parse(f"{function}('assets/file.bin')\n{function}({keyword}='assets/file.bin')")
                refs = inspect_resources(tree, self.root, Path("test.py"))
                self.assertEqual([r["rule"] for r in refs], ["PH004", "PH004"])

    def test_write_modes(self):
        self.write("app.py", """
            import gzip, zipfile, h5py, io, tarfile
            gzip.open("out.gz", "wb")
            zipfile.ZipFile("file.zip", mode="w")
            h5py.File("x.h5", "a")
            io.open("new.txt", "w", encoding="utf8")
            tarfile.open("out.tar", "w:gz")
            gzip.open("in.gz", "rb")
        """)
        self.assertEqual([r["resource"] for r in self.scan()["resources"]], ["in.gz"])

    @unittest.skipUnless(sys.version_info >= (3, 12), "requires Python 3.12 syntax")
    def test_type_statement(self):
        self.write("demo.py", 'type Vector[T] = list[T]\nopen("sample.txt", "rb")')
        self.assertEqual(self.scan()["counts"], {"PH004": 1})

    def test_pure_path_helper(self):
        self.write("main.py", """
            from pathlib import Path
            folder, ext = "images", ".png"
            def asset(name):
                return Path(__file__).parent / folder / (name + ext)
            def loop(x):
                return loop(x)
            open(asset("hero"), "rb")
            open(asset(name="boss"), "rb")
            open(asset(dynamic), "rb")
            open(loop("missing"), "rb")
        """)
        items = self.scan()["resources"]
        self.assertEqual([item["resource"] for item in items], ["images/hero.png", "images/boss.png"])
        self.assertIn(["asset", 3], items[0]["origins"])

    def test_variable_environment_and_shadow(self):
        self.write(".env.example", "OTHER=")
        self.write("main.py", """
            import os as system
            KEY = "DB_" + "HOST"
            system.getenv(KEY)
            def read(system):
                system.getenv("SHADOWED")
            system = client
            system.environ["IGNORED"]
        """)
        self.assertEqual([i["detail"] for i in self.scan()["issues"]], ["DB_HOST"])

    def test_notebook_file_unknown(self):
        self.write("file.ipynb", json.dumps({"cells": [
            {"cell_type": "code", "source": 'from pathlib import Path\nopen(Path(__file__).parent / "x", "rb")'},
        ]}))
        self.assertEqual(self.scan()["resources"], [])
