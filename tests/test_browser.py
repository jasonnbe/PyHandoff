from io import StringIO
from pathlib import Path
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory

from pyhandoff import cli

from rich.console import Console
from textual.widgets import Static, TabbedContent
from textual.events import MouseScrollDown

from pyhandoff.analyzer import tracked
from pyhandoff.browser import ReportScreen, TreeBrowser
from pyhandoff.progress import LineProgress, ScanProgress
from pyhandoff.project_tree import ProjectTree
from pyhandoff.theme import THEME


def sample():
    root = Path("demo")
    files = [root / "clean" / f"item{i}.py" for i in range(32)]
    files.extend(root / f for f in ("pkg/broken.py", "pkg/ok.py", "other/also.py"))
    return dict(project_path=root, project_name="demo", python_files=files, issues=[
        dict(file=Path("pkg/broken.py"), line=7, rule="PH004", severity="warning",
             detail="absent.png", references=[dict(file="other/also.py", line=2)]),
        dict(file=None, line=None, rule="PH103", severity="warning", detail="demo"),
    ])


class DisplayTests(TestCase):
    def test_subtree_counts_rank_and_focus(self):
        report = sample()
        report["issues"][0]["references"].append(dict(file="pkg/ok.py", line=3))
        report["issues"].extend([
            dict(file="clean/item1.py", rule="PH404", severity="warning", detail="encoding"),
            dict(file="clean/item0.py", rule="PARSE", severity="error", detail="bad syntax"),
            dict(file="pkg/ok.py", rule="PH001", severity="warning", detail="absolute"),
            dict(file="pkg/ok.py", rule="PH003", severity="warning", detail="cwd"),
        ])
        model = ProjectTree(report, interactive=True)
        folders, _, _ = model.entries(Path("."), model.tree)
        self.assertEqual([p.name for p, _ in folders], ["clean", "pkg", "other"])
        self.assertEqual(model.errors[Path(".")], 1)
        self.assertEqual(model.warnings[Path(".")], 5)
        self.assertEqual(model.warnings[Path("pkg")], 3)
        self.assertEqual(model.focus_path, Path("pkg"))
        self.assertEqual(model.affected[Path("pkg")], 2)
        self.assertEqual(model.entries(Path("pkg"), model.tree["pkg"])[1][0], Path("pkg/ok.py"))

    def test_focus_and_all(self):
        output = StringIO()
        console = Console(file=output, theme=THEME, width=90)
        ProjectTree(sample()).draw(console)
        text = output.getvalue()
        self.assertIn("▶ clean/", text)
        self.assertIn("▼ pkg/", text)
        self.assertIn("also.py  PH004", text)
        self.assertNotIn("item0.py", text)
        self.assertNotIn("ok.py", text)
        ProjectTree(sample(), mode="all").draw(console)
        self.assertIn("item0.py", output.getvalue())
        self.assertIn("ok.py", output.getvalue())

    def test_ide_progress_stays_on_one_line(self):
        stream = StringIO()
        with LineProgress(Console(file=stream, width=80)) as scan:
            list(tracked([Path("one.py")], "Parsing", scan))
        self.assertIn("100%", stream.getvalue())
        self.assertIn("\r", stream.getvalue())
        self.assertEqual(stream.getvalue().count("\n"), 1)
        self.assertIn("100%", stream.getvalue().rsplit("\r", 1)[1])

    def test_progress_in_place(self):
        files = [Path("first.py"), Path("second.py")]
        progress = Mock()
        self.assertEqual(list(tracked(files, "Parsing", progress)), files)
        self.assertEqual([c.args[1] for c in progress.update.call_args_list], [0, 1, 2])
        stream = StringIO()
        console = Console(file=stream, theme=THEME, force_terminal=True, width=80,
                          legacy_windows=False, _environ={"TERM": "xterm"})
        with ScanProgress(console) as scan:
            list(tracked(files, "Parsing", scan))
        self.assertIn("2/2", stream.getvalue())
        self.assertIn("\r", stream.getvalue())
        self.assertIn("\x1b[2K", stream.getvalue())


class BrowserTests(IsolatedAsyncioTestCase):
    async def test_search_reopen_and_reference(self):
        app = TreeBrowser(ProjectTree(sample(), interactive=True), original="Scan summary", reference="Saved scan")
        async with app.run_test(size=(96, 25)) as pilot:
            await pilot.press("c", "slash", *"item31.py", "enter")
            self.assertEqual(app.directory.cursor_node.data, Path("clean/item31.py"))
            await pilot.press("slash", *"ph004", "enter")
            self.assertEqual(app.directory.cursor_node.data, Path("pkg/broken.py"))
            self.assertEqual(len(app.matches), 2)
            await pilot.press("f3")
            self.assertEqual(app.directory.cursor_node.data, Path("other/also.py"))
            await pilot.press("q")
            self.assertIsInstance(app.screen, ReportScreen)
            self.assertIn("Scan summary", str(app.screen.query_one(TabbedContent).active_pane.query_one(Static).content))
            await pilot.click("#--content-tab-reference")
            self.assertIn("Saved scan", str(app.screen.query_one(TabbedContent).active_pane.query_one(Static).content))
            await pilot.press("q")
            self.assertEqual(app.directory.cursor_node.data, Path("other/also.py"))
            await pilot.press("shift+f3")
            self.assertEqual(app.directory.cursor_node.data, Path("pkg/broken.py"))
            await pilot.press("slash", *"103", "enter")
            self.assertEqual(app.directory.cursor_node.data, Path("."))
            self.assertIn("PH103", str(app.query_one("#details", Static).content))
            await pilot.press("slash", *"qwerty", "enter")
            self.assertFalse(app.matches)
            await pilot.press("escape", "ctrl+q")

    async def test_split_report(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "main.py").write_text(
                "import demo_dependency\nopen('missing.txt', 'rb')\nopen(input(), 'rb')", encoding="utf8"
            )
            with patch.object(cli, "render_report") as render, patch(
                "sys.argv", ["pyhandoff", "check", folder, "-q"]
            ):
                self.assertEqual(cli.main(), 0)
            report, elapsed = render.call_args.args
        app = TreeBrowser(ProjectTree(report, interactive=True), elapsed)
        async with app.run_test(size=(80, 24)) as pilot:
            tabs = app.query_one(TabbedContent)
            self.assertIn("Warnings", str(app.query_one("#stats", Static).content))
            for key, expected in (("checks", "PH004"), ("issues", "missing.txt"),
                                  ("data", "demo_dependency"), ("notes", "Unknown resource path")):
                await pilot.click("#--content-tab-" + key)
                self.assertEqual(tabs.active, key)
                self.assertIn(expected, str(tabs.active_pane.query_one(Static).content))
                self.assertTrue(app.directory.visible)
            await pilot.press("f")
            self.assertFalse(app.query_one("#sidebar").display)
            await pilot.press("f")
            self.assertTrue(app.query_one("#sidebar").display)
            self.assertEqual(tabs.active, "notes")
            await pilot.press("q")

    async def test_mouse_keyboard_and_details(self):
        app = TreeBrowser(ProjectTree(sample(), interactive=True))
        async with app.run_test(size=(90, 25)) as pilot:
            tree = app.directory
            other, pkg, clean = tree.root.children
            await pilot.pause()
            self.assertIs(tree.cursor_node, other)
            await pilot.press("left")
            self.assertFalse(other.is_expanded)
            await pilot.press("right", "right")
            self.assertEqual(tree.cursor_node.data, Path("other/also.py"))
            await pilot.press("left")
            self.assertIs(tree.cursor_node, other)
            self.assertFalse(clean.is_expanded)
            self.assertTrue(other.is_expanded and pkg.is_expanded)
            await pilot.click(tree, offset=(7, 6))
            self.assertTrue(clean.is_expanded)
            await pilot.click(tree, offset=(7, 6))
            self.assertFalse(clean.is_expanded)
            await pilot.click(tree, offset=(12, 4))
            self.assertIn("absent.png", str(app.query_one("#details", Static).content))
            await pilot.press("a")
            self.assertTrue(clean.is_expanded)
            tree.post_message(MouseScrollDown(tree, 3, 3, 0, 1, 0, False, False, False))
            await pilot.pause(0.3)
            self.assertGreater(tree.scroll_y, 0)
            await pilot.press("c")
            self.assertFalse(pkg.is_expanded)
            await pilot.press("r")
            self.assertTrue(tree.root.children[1].is_expanded)
            self.assertFalse(tree.root.children[2].is_expanded)
            self.assertEqual(tree.cursor_node.data, Path("other"))
            await pilot.press("q")
