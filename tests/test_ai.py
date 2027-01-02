import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pyhandoff import cli
from pyhandoff.ai import LocalReviewer, Review, review_report


class LocalReviewTests(TestCase):
    def test_explicit_review_uses_detached_json_report(self):
        with TemporaryDirectory() as folder:
            Path(folder, "app.py").write_text("open('missing.dat', 'rb')", encoding="utf8")
            with patch("sys.argv", ["pyhandoff", "check", folder, "-q"]), patch.object(
                cli, "render_report"
            ) as render:
                self.assertEqual(cli.main(), 0)
            report, elapsed = render.call_args.args

        provider = Mock(spec=LocalReviewer)
        provider.review.return_value = Review("Test", ("Check missing.dat",))
        result = review_report(provider, report, elapsed=elapsed, language="zh")
        self.assertIs(result, provider.review.return_value)
        provider.review.assert_called_once()
        self.assertEqual(provider.review.call_args.kwargs, {"language": "zh"})
        payload = json.loads(provider.review.call_args.args[0])
        self.assertEqual(payload["counts"]["PH004"], 1)
        self.assertEqual(payload["files"], ["app.py"])
        self.assertNotIn("project_path", payload)
        self.assertNotIn("suggestions", report)

    def test_pst_matching_and_conflicting_advice(self):
        from pyhandoff.pst import PSTReviewer
        from types import SimpleNamespace
        with TemporaryDirectory() as folder, patch.object(Path, "is_file", return_value=True):
            reviewer = PSTReviewer(folder)
        response = dict(findings=[
            dict(issue_index=0, status="predicted", advisory=dict(priority="high",
                root_cause="missing_resource", repair_template="include_missing_resource")),
            dict(issue_index=1, status="predicted", advisory=dict(priority="low",
                root_cause="reserved_filename", repair_template="rename_reserved_filename")),
            dict(issue_index=2, status="skipped"),
        ])
        payload = dict(target="all", issues=[
            dict(rule="PH004", detail="image.png", references=["not forwarded"]),
            dict(rule="PH501", detail="git"), dict(rule="PH311", detail="x.py")])
        with patch("pyhandoff.pst.subprocess.run", return_value=SimpleNamespace(stdout=json.dumps(response))) as run:
            review = reviewer.review(json.dumps(payload), language="zh")
        self.assertEqual(review.suggestions, ("include_missing_resource",))
        self.assertEqual(review.advisory["statuses"], {"predicted": 1, "mismatch": 1, "skipped": 1})
        self.assertNotIn("advisory", review.advisory["findings"][1])
        self.assertNotIn("not forwarded", run.call_args.kwargs["input"])
        self.assertNotIn("PH311", json.loads(run.call_args.kwargs["input"])["rules"])

    def test_configured_review_is_optional(self):
        import io
        from contextlib import redirect_stdout
        with TemporaryDirectory() as folder, patch("pyhandoff.pst.PROFILE", Path(folder, "invalid.json")), patch(
            "pyhandoff.pst.os.environ", dict(os.environ, PYHANDOFF_PST_ROOT="")
        ):
            Path(folder, "app.py").write_text("open('missing.dat','rb')", encoding="utf8")
            def scan(*flags):
                args = ["pyhandoff", "check", folder, "--json", "--strict", *flags]
                with patch("sys.argv", args), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 1)
                return json.loads(output.getvalue())
            plain, checked = scan(), scan("--pst")
            self.assertNotIn("pst", plain)
            self.assertIn("error", checked["pst"])
            self.assertEqual(plain["issues"], checked["issues"])
            self.assertEqual(plain["summary"], checked["summary"])
