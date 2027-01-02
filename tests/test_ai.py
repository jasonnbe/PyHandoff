import json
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
