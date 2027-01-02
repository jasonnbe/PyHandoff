import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

from pyhandoff import cli
from pyhandoff.rules.delivery import conflict, local_path
from pyhandoff.i18n import set_language


class VerifyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_language, "en")
        self.root = Path(tmp.name).resolve()
        self.manifest = self.root / "handoff.json"
        self.put("main.py", "raise RuntimeError('never execute this')\n")
        self.put("pyproject.toml", '[project]\nrequires-python = ">=3.10,<4"\n')

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8")
        return path

    def run_cli(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["pyhandoff", *map(str, args)]), redirect_stdout(out), redirect_stderr(err):
            status = cli.main()
        self.assertEqual(status, code, err.getvalue() + out.getvalue()[:500])
        return out.getvalue()

    def scan(self, *args):
        self.run_cli("check", self.root, "--delivery", "--manifest", self.manifest, "--json", *args)
        return json.loads(self.manifest.read_text("utf8"))["projects"][0]

    def verify(self, *args, code=0):
        return json.loads(self.run_cli("verify", self.manifest, "--json", *args, code=code))

    def test_ready_and_output(self):
        self.scan()
        output = self.root / "result.json"
        result = self.verify("--output", output)
        self.assertEqual(result["summary"]["status"], "READY")
        self.assertEqual(json.loads(output.read_text("utf8")), result)
        self.run_cli("verify", self.manifest, "--output", output, code=2)
        self.run_cli("verify", output, code=2)
        self.run_cli("verify", self.manifest, "--venv", self.root, code=2)

    def test_asset_integrity(self):
        weights = self.put("weights/model.pt", "original")
        p = self.scan("--asset", "weights/model.pt", "--asset", "weights/model.pt", "--hash-resources")
        self.assertEqual(len(p["resources"]), 1)
        self.assertEqual(len(p["sha256"]["weights/model.pt"]), 64)
        self.verify()
        weights.write_bytes(b"replaced")
        self.assertIn("Checksum mismatch", str(self.verify(code=1)))
        weights.unlink()
        self.assertIn("PH004", str(self.verify(code=1)))

    def test_pointer_and_empty(self):
        self.put("a.bin", "version https://git-lfs.github.com/spec/v1\noid sha256:" + "a"*64 + "\nsize 50\n")
        self.put("empty.bin", "")
        p = self.scan("--asset", "a.bin", "--asset", "empty.bin", "--hash-resources")
        self.assertNotIn("a.bin", p["sha256"])
        self.assertTrue({"PH010", "PH011"} <= p["counts"].keys())
        self.assertIn("PH010", str(self.verify(code=1)))

    def test_safety(self):
        for name in ("../other", "C:/test", "//server/share", "NUL", "a:b"):
            with self.assertRaises(ValueError):
                local_path(self.root, name)
        self.run_cli("check", self.root, "--asset", "../other", "--json", code=2)
        p = self.scan("--asset", "missing.pt")
        self.assertIn("PH004", p["counts"])
        for field, value in (("root", ".."), ("source_files", "a.py"), ("resources", ["x"]),
                             ("sha256", {"missing.pt": "bad"}), ("project", "")):
            with self.subTest(field=field):
                self.put("handoff.json", json.dumps(dict(schema_version=1, projects=[dict(p, **{field:value})])))
                self.run_cli("verify", self.manifest, code=2)

    def test_environment_and_program(self):
        self.put("main.py", 'import os, subprocess\nprint(os.environ["PH_VERIFY_KEY"])\n'
                 'subprocess.run(["ph_missing_program_79833"])\n')
        self.scan()
        with patch("os.environ", dict(os.environ, PH_VERIFY_KEY="")):
            self.assertIn("Missing or empty variable", str(self.verify(code=1)))
        with patch("os.environ", dict(os.environ, PH_VERIFY_KEY="secret-value")):
            result = str(self.verify(code=1))
            self.assertNotIn("secret-value", result)
            self.assertIn("Variable set", result)
            self.assertIn("Program not found", result)

    def test_venv_markers_and_versions(self):
        self.put("requirements.txt", "-r requirements/base.txt\n")
        self.put("requirements/base.txt", 'demo>=2\noldonly; python_version < "3.11"\n')
        self.put("requirements-dev.txt", "unrelated\n")
        p = self.scan()
        self.assertNotIn("unrelated", p["runtime_requirements"])
        env = self.put(".venv/pyvenv.cfg", "version_info = 3.13.1\n").parent
        self.put(".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python", "not executable")
        lib = ".venv/Lib" if os.name == "nt" else ".venv/lib/python3.13"
        dist = self.put(lib + "/site-packages/demo-1.dist-info/METADATA", "Name: demo\nVersion: 1\n")
        result = str(self.verify("--venv", env, code=1))
        self.assertIn("Marker does not apply", result)
        self.assertIn("Version mismatch", result)
        dist.write_text("Name: demo\nVersion: 2\n", encoding="utf8")
        self.verify("--venv", env)
        dist.write_text("Name: demo\nVersion: 2\nRequires-Python: <3.13\n", encoding="utf8")
        self.assertIn("PH606", str(self.verify("--venv", env, code=1)))
        self.put(".venv/pyvenv.cfg", "version_info = 3.13.1.final.0\n")
        dist.unlink()
        self.assertIn("Missing distribution", str(self.verify("--venv", env, code=1)))

    def test_selected_extra(self):
        self.put("main.py", "import missing_feature_1458")
        self.put("pyproject.toml", '[project]\nrequires-python=">=3.10"\n'
                 '[project.optional-dependencies]\nplot=["missing-feature-1458>=1"]')
        self.scan()
        self.assertNotIn("Missing distribution", str(self.verify()))
        self.assertIn("Missing distribution", str(self.verify("--extra", "plot", code=1)))
        self.run_cli("verify", self.manifest, "--extra", "unknown", code=2)

    def test_aux_and_strict(self):
        self.put("tests/test_x.py", "import missing_aux_888234\n")
        self.scan()
        self.assertNotIn("missing-aux", str(self.verify()))
        self.assertIn("Missing distribution", str(self.verify("--include-aux", "--strict", code=1)))

    def test_conflicts_and_privacy(self):
        self.put("pyproject.toml", '[project]\nrequires-python = ">=3.12,<3.10"\n')
        self.put("config.json", "{")
        self.put("requirements.txt", "demo>=3\ndemo<2\n-e .\n../local\npkg @ https://user:secret@example.org/a.whl\n")
        p = self.scan()
        self.assertTrue({"PH104", "PH106", "PH107", "PH108", "PH207"} <= p["counts"].keys())
        self.assertEqual(p["counts"]["PH107"], 1)
        self.assertNotIn("secret", self.manifest.read_text("utf8"))
        self.assertFalse(conflict(["==1", "==1+cpu"]))
        self.assertFalse(conflict(["==1", '==2 ; python_version < "3.9"']))

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_git_changes(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.org", *args],
                           cwd=self.root, check=True, capture_output=True)
        git("init")
        git("add", ".")
        git("commit", "-m", "base")
        git("branch", "base")
        git("branch", "--set-upstream-to=base")
        self.put("main.py", "x=1")
        git("commit", "-am", "ahead")
        self.put("main.py", "x=2")
        git("add", "main.py")
        self.put("main.py", "x=3")
        self.assertTrue({"PH305", "PH306", "PH307"} <= self.scan()["counts"].keys())

    def test_multi_root(self):
        p = self.scan()
        self.put("second/main.py", "pass")
        self.put("handoff.json", json.dumps(dict(schema_version=1, projects=[p, dict(p, root="second")])))
        self.assertEqual(len(self.verify()["projects"]), 2)
        (self.root / "second/main.py").unlink()
        self.verify(code=1)

    def test_catalog(self):
        info = json.loads(self.run_cli("--explain", "PH601", "--lang", "zh", "--json"))
        self.assertIn("解释器", info["title"])
        self.assertIn("PH611", self.run_cli("rules", "--json"))
