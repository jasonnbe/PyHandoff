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


class ExtendedTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(dedent(text).lstrip(), encoding="utf-8")
        return path

    def scan(self, *flags, code=0):
        argv = ["pyhandoff", "check", str(self.root), "--json", *flags]
        with patch("sys.argv", argv), redirect_stdout(StringIO()) as out:
            self.assertEqual(cli.main(), code)
        return json.loads(out.getvalue())

    def rules(self, report):
        return [issue["rule"] for issue in report["issues"]]

    def test_windows_separator_resolution(self):
        tree = ast.parse(
            'from pathlib import Path\n'
            'import os\n'
            'a = Path("sub\\\\dir\\\\file.txt").name\n'
            'b = Path("sub\\\\dir\\\\file.txt").stem\n'
            'c = os.path.basename("C:\\\\dir\\\\file.txt")\n'
        )
        resolver = Resolver(tree, Path("game.py"))
        resolver.visit(tree)
        values = [resolver.resolve(node.value).text for node in tree.body[2:]]
        self.assertEqual(values, ["file.txt", "file", "file.txt"])

    def test_invalid_ignore_file_does_not_crash(self):
        (self.root / ".pyhandoffignore").write_bytes(b"\xff\xfe\x00")
        self.write("app.py", "value = 1\n")
        report = self.scan()
        self.assertEqual(report["files"], ["app.py"])

    def test_empty_encoding_is_reported(self):
        self.write("app.py", """
            with open("out.txt", "w", encoding="") as stream:
                stream.write("x")
            mode = "w"
            open("other.txt", mode, encoding=mode)
        """)
        details = [issue for issue in self.scan()["issues"] if issue["rule"] == "PH404"]
        self.assertEqual([issue["line"] for issue in details], [1])

    def test_template_secret_detection(self):
        self.write(".env.example", """
            API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456
            PASSWORD=changeme
            TOKEN=your-token-here
            OTHER=private-value
        """)
        self.write("app.py", 'import os\nvalue = os.environ["API_KEY"]\n')
        report = self.scan()
        issues = [issue for issue in report["issues"] if issue["rule"] == "PH204"]
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["detail"], "API_KEY")
        self.assertEqual(issues[0]["line"], 1)
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz123456", json.dumps(report))

    def test_runtime_dependency_rules(self):
        self.write("app.py", """
            import os, requests, sqlite3, pymysql, torch, time
            from pathlib import Path
            from datetime import datetime
            from PIL import ImageFont

            home = Path.home()
            expanded = os.path.expanduser("~/data")
            text = open("~/file.txt").read()
            response = requests.get("https://user:secret@example.com:8443/api?token=abc")
            database = sqlite3.connect("app.db")
            memory = sqlite3.connect(":memory:")
            mysql = pymysql.connect(host="db.local", port=3306, password="hidden")
            gpu = torch.cuda.is_available()
            device = torch.device("cuda")
            font = ImageFont.truetype("arial.ttf", 12)
            bundled = ImageFont.truetype("assets/font.ttf", 12)
            now = datetime.now()
            local = time.strftime("%b %d")
            fixed = time.strftime("%Y-%m-%d")
        """)
        report = self.scan()
        by_rule = {}
        for issue in report["issues"]:
            by_rule.setdefault(issue["rule"], []).append(issue)
        self.assertEqual({issue["line"] for issue in by_rule["PH005"]}, {6, 7, 8})
        self.assertEqual([issue["detail"] for issue in by_rule["PH502"]], ["https://example.com:8443"])
        self.assertEqual({issue["line"] for issue in by_rule["PH503"]}, {10, 12})
        self.assertEqual(
            [issue["detail"] for issue in by_rule["PH503"]],
            ["sqlite3.connect (app.db)", "pymysql.connect (db.local:3306)"],
        )
        self.assertNotIn("secret", json.dumps(report))
        self.assertNotIn("hidden", json.dumps(report))
        self.assertEqual({issue["line"] for issue in by_rule["PH504"]}, {15})
        self.assertEqual(
            [issue["detail"] for issue in by_rule["PH505"]],
            ["torch.device(cuda)"],
        )
        self.assertEqual({issue["line"] for issue in by_rule["PH506"]}, {17, 18})
        self.assertIn("score", report["summary"])
        self.assertIn("grade", report["summary"])

    def test_rules_command(self):
        with patch("sys.argv", ["pyhandoff", "rules", "--json", "--lang", "zh"]), redirect_stdout(StringIO()) as out:
            self.assertEqual(cli.main(), 0)
        data = json.loads(out.getvalue())
        rules = {item["rule"]: item for item in data["rules"]}
        self.assertEqual(rules["PH502"]["title"], "硬编码网络地址")
        self.assertIn("配置", rules["PH502"]["advice"])
        self.assertIn("PH204", rules)

    def test_sarif_export(self):
        self.write("app.py", 'from pathlib import Path\np = Path("missing.txt").read_text()\n')
        output = self.root / "report.sarif"
        report = self.scan("--sarif", str(output))
        data = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], "2.1.0")
        results = data["runs"][0]["results"]
        self.assertTrue(any(item["ruleId"] == "PH004" for item in results))
        location = next(item for item in results if item["ruleId"] == "PH004")["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], "app.py")
        self.assertEqual(location["region"]["startLine"], 2)
        self.assertEqual(data["runs"][0]["properties"]["score"], report["summary"]["score"])

    def test_service_secrets_stay_out_of_exports(self):
        self.write("db #1.py", """
            import sqlite3, psycopg, requests
            sqlite3.connect("file:demo.db?key=private-sample", uri=True)
            psycopg.connect("host=db;password=private-sample user=admin")
            psycopg.connect(host="db", port="private-sample")
            requests.get("https://user:private-sample@example.org/x?secret=private-sample")
            requests.post(dynamic, data="https://private-sample.example.org")
        """)
        sarif = self.root / "results.sarif"
        manifest = self.root / "delivery.json"
        report = self.scan("--sarif", str(sarif), "--manifest", str(manifest))
        self.assertEqual(report["counts"]["PH502"], 1)
        self.assertEqual(report["counts"]["PH503"], 3)
        for output in (json.dumps(report), sarif.read_text(encoding="utf8"), manifest.read_text(encoding="utf8")):
            self.assertNotIn("private-sample", output)
        self.assertIn("db%20%231.py", sarif.read_text(encoding="utf8"))

    def test_hardware_probe_and_explicit_device(self):
        self.write("app.py", """
            import torch
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            torch.zeros(2, device="cuda:0")
            try:
                import cupy
            except ImportError:
                pass
        """)
        self.assertEqual([i["line"] for i in self.scan()["issues"] if i["rule"] == "PH505"], [3])

    def test_unreadable_template_is_not_a_clean_secret_scan(self):
        self.write("app.py", "pass")
        (self.root / ".env.example").write_bytes(b"\xff")
        check = next(c for c in self.scan()["checks"] if c["rule"] == "PH204")
        self.assertEqual(check["coverage"], "PARTIAL")
