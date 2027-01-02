"""Interactive report view. Textual owns mouse capture and terminal restoration."""

from collections import defaultdict
from pathlib import Path
import re

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.events import Click
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Footer, Input, Static, TabbedContent, TabPane, Tree

from .display import safe_text
from .i18n import tr
from .output import auxiliary_note, coverage_detail, diagnostic_messages, issue_detail, version_fields
from .theme import BLUE, GREEN, ORANGE, PURPLE, RED, YELLOW


def location(item):
    file = safe_text(item.get("file") or tr("Project"))
    if item.get("cell"):
        return f"{file}  {tr('Cell')} {item['cell']} L{item['cell_line']}"
    return f"{file}  L{item['line']}" if item.get("line") else file


def report_pages(report, elapsed):
    """Keep project-wide findings visible independently of the tree selection."""
    checks, issues, data, notes = (Text() for _ in range(4))

    def heading(page, title):
        if page:
            page.append("\n")
        page.append(tr(title) + "\n", style=f"bold {BLUE}")

    def field(page, name, value):
        page.append(tr(name) + "  ", style="#a6adc8")
        page.append(safe_text(value) + "\n")

    def listing(page, title, values):
        field(page, title, ", ".join(sorted(map(str, values))) or "—")

    if "summary" in report:
        summary = report["summary"]
        git = report["git"]
        deps = report["dependencies"]
        checks.append(tr(summary["status"]) + "\n", style=f"bold {PURPLE}")
        if report.get("project_root", ".") != ".":
            field(checks, "Detected project root", report["project_root"])
        if report.get("project_type"):
            field(checks, "Project type", tr(report["project_type"]))
        for label, value in version_fields(report):
            field(checks, label, value)
        if git.get("commit"):
            field(checks, "Git commit", git["commit"])
        if report.get("ignored_rules"):
            listing(checks, "Ignored rules", report["ignored_rules"])
        if "impact" in report:
            field(data, "Resource references", report["impact"]["resource"])
            for ref in report["impact"]["references"]:
                field(data, "? " if ref["possible"] else "↳", location(ref))
        field(checks, "Target OS", report["target"])
        field(checks, "Score", f'{summary.get("score", 100)} / 100 ({summary.get("grade", "A")})')
        field(checks, "Duration", f"{elapsed:.3f}s")
        field(checks, "Python files", len(report["python_files"]))
        field(checks, "Dependencies", len(deps["third_party"]))
        field(checks, "Resource refs", len(report["resources"]))
        field(checks, "Dynamic calls", len(report["dynamic"]))
        field(checks, "Git repository", tr("Yes" if git["is_repository"] else "Unavailable"))
        if summary["incomplete"]:
            checks.append(tr("Some checks are incomplete.") + "\n", style=ORANGE)
        heading(checks, "Inspection Results")
        for check in report["checks"]:
            status = check["status"]
            color = {"PASS": GREEN, "WARN": ORANGE, "ERROR": RED}.get(status, "#a6adc8")
            checks.append(status + " ", style=color)
            checks.append(check["rule"] + " ", style=YELLOW)
            checks.append(tr(check["title"]))
            if check["count"]:
                checks.append(f' ×{check["count"]}', style=ORANGE)
            if check["coverage"] == "PARTIAL" and status != "PARTIAL":
                checks.append(" · " + tr("PARTIAL"), style=BLUE)
            if check["coverage"] not in {"SKIP", "N/A"}:
                checks.append("\n" + coverage_detail(check), style="#a6adc8")
            checks.append("\n")

        heading(data, "Dependency Details")
        for title, kind in (("Third-party Candidates", "third_party"), ("Local Modules", "local"),
                            ("Standard Library", "standard")):
            listing(data, title, deps[kind])
        declared = report["dependency_report"]
        listing(data, "Dependency Declaration Details", declared["files"])
        if declared["auxiliary"]:
            heading(data, "Review auxiliary dependencies separately")
            for item in declared["auxiliary"]:
                data.append(safe_text(auxiliary_note(item)) + "\n")
        for module, status in sorted(declared["results"].items()):
            if module in declared["core"]:
                field(data, safe_text(module), status)
        heading(data, "Resource Details")
        for item in report["resources"]:
            field(data, item["status"], item["resource"])
            data.append(location(item) + "\n", style="#a6adc8")
        heading(data, "Environment configuration")
        env = report["environment"]
        listing(data, "Environment templates", env["templates"])
        listing(data, "Variables", env["variables"])
        heading(data, "Git Details")
        if git["error"]:
            data.append(safe_text(git["error"]))
        else:
            field(data, "Tracked files", git["tracked_count"])
            for item in git["resources"]:
                field(data, item["status"], item["resource"])
                for ref in item["references"]:
                    data.append(location(ref) + "\n", style="#a6adc8")
        for message in diagnostic_messages(report, verbose=True):
            notes.append(safe_text(message) + "\n\n")

    for issue in report["issues"]:
        color = RED if issue["severity"] == "error" else ORANGE
        issues.append(issue["rule"] + "  ", style=f"bold {color}")
        issues.append(location(issue) + "\n", style=BLUE)
        issues.append(issue_detail(issue) + "\n")
        if issue.get("origins"):
            chain = " → ".join(f"{name} L{line}" if line else name for name, line in issue["origins"])
            field(issues, "Source", chain)
        for ref in issue.get("references", ()):
            if location(ref) != location(issue):
                issues.append("↳ " + location(ref) + "\n", style="#a6adc8")
        issues.append("\n")
    if "pst" in report:
        from .pst import advisory_lines
        for line in advisory_lines(report):
            issues.append(line + "\n", style=BLUE)
    return (checks, issues or Text(tr("No issues")), data, notes or Text(tr("No diagnostics")))



class SearchIndex:
    """Index all scanned paths, plus finding locations including project-level issues."""

    def __init__(self, report):
        root = report["project_path"]
        self.files = {p.relative_to(root): p.relative_to(root).as_posix().casefold()
                      for p in report["python_files"]}
        self.rules = defaultdict(list)
        for issue in report["issues"]:
            seen = set()
            for ref in [issue, *issue.get("references", ())]:
                path = Path(ref.get("file") or ".")
                if path not in self.files:
                    path = Path(".")
                label = location(ref)
                if (path, label) in seen:
                    continue
                seen.add((path, label))
                self.rules[issue["rule"]].append((path, f"{issue['rule']}  {label}  {issue_detail(issue)}"))
        for check in report.get("checks", ()):
            for code in check["rule"].split("/"):
                code = code if code.startswith("PH") else "PH" + code
                if code not in self.rules:
                    self.rules[code].append((Path("."), f"{code}  {check['status']}  {tr(check['title'])}"))

    def find(self, query):
        term = query.strip().replace("\\", "/").casefold()
        if not term:
            return []
        if re.fullmatch(r"(?:ph)?[0-9]{3}", term):
            return self.rules.get("PH" + term[-3:], [])
        if term.upper() in self.rules:
            return self.rules[term.upper()]
        matches = [p for p, name in self.files.items() if term in name]
        matches.sort(key=lambda p: (self.files[p] != term, p.name.casefold() != term, self.files[p]))
        return [(p, safe_text(p.as_posix())) for p in matches]


def browse_lines(tree, console, elapsed, reference=None):
    """Use ordinary input lines in IDE panes without cursor or mouse control."""
    index = SearchIndex(tree.report)
    path, directory = Path("."), tree.tree
    history = []
    query = ""
    offset = 0
    size = 15
    console.print(tr("PyCharm Run · Enter a command and press Enter. For mouse control use Terminal with --browse."))
    console.print(tr("ls: files · number: open · ..: back · n/p: next/previous · q: quit"))
    console.print(tr("checks / issues / data / notes · Search by filename or PH code"))
    if reference is not None:
        console.print(tr("ref: reference report"))
    while True:
        if query:
            rows = [(p, None, Text(label)) for p, label in index.find(query)]
        else:
            folders, issues, other = tree.entries(path, directory)
            rows = [(p, d, tree.label(p)) for p, d in folders]
            rows.extend((p, None, tree.file_label(p)) for p in issues + other)
        console.print(Text(f"{tree.name}/{'' if path == Path('.') else safe_text(path.as_posix())}  "
                           f"({offset + 1 if rows else 0}–{min(offset + size, len(rows))}/{len(rows)})",
                           style="project"))
        if not rows:
            console.print(tr("No matches"))
        for i, (_, _, label) in enumerate(rows[offset:offset + size], offset + 1):
            console.print(Text(f"{i:>4}  ", style="number") + label)
        while True:
            try:
                value = console.input(Text("PyHandoff > ", style="input")).strip()
            except (EOFError, KeyboardInterrupt):
                return
            cmd = value.casefold()
            pages = ("checks", "issues", "data", "notes")
            if cmd in ("q", "quit", "exit"):
                return
            if cmd in pages:
                console.print(report_pages(tree.report, elapsed)[pages.index(cmd)])
            elif cmd == "ref" and reference is not None:
                console.print(Text("\n".join(map(safe_text, reference.splitlines()))))
            elif cmd in ("ls", "..", ""):
                if query or cmd == "ls":
                    query, offset = "", 0
                elif history:
                    path, directory, offset = history.pop()
                break
            elif cmd in ("n", "p"):
                step = size if cmd == "n" else -size
                if 0 <= offset + step < len(rows):
                    offset += step
                    break
            elif cmd.isdecimal() and len(cmd) <= 9 and offset < int(cmd) <= offset + len(rows[offset:offset + size]):
                selected, children, _ = rows[int(cmd) - 1]
                if children is not None:
                    history.append((path, directory, offset))
                    path, directory, offset = selected, children, 0
                    break
                console.print(Text(safe_text(selected.as_posix()), style="project"))
                for line, rule, detail in tree.details.get(selected, ()):
                    console.print(Text(f"{rule}  L{line or '-'}  {detail}"))
                if selected != Path(".") and not tree.details.get(selected):
                    console.print(tr("No issues"))
            else:
                query, offset = value, 0
                break


class ReportScreen(ModalScreen):
    """A reversible report view. The browser underneath stays mounted."""

    BINDINGS = [("q", "back", "Q"), ("escape", "back", "Q")]

    def __init__(self, original, reference):
        super().__init__()
        self.original = original
        self.reference = reference

    def compose(self):
        yield Static(Text(tr("Q back · Ctrl+Q quit"), style="bold #bd93f9"), id="back")
        with TabbedContent():
            with TabPane(tr("Original report")):
                with VerticalScroll(classes="page"):
                    yield Static(self.original, markup=False)
            if self.reference is not None:
                with TabPane(tr("Reference"), id="reference"):
                    with VerticalScroll(classes="page"):
                        yield Static(self.reference, markup=False)
        yield Footer(show_command_palette=False)

    @on(Click, "#back")
    def action_back(self):
        self.dismiss()


class SmartTree(Tree):
    BINDINGS = [
        ("left", "close_branch", ""),
        ("right", "open_branch", ""),
    ]

    def reveal(self, node):
        # Resolve visible row numbers now, even before the first screen refresh.
        self.get_node_at_line(0)
        self.move_cursor(node)
        self.call_after_refresh(self.scroll_to_node, node, animate=False)

    def action_close_branch(self):
        node = self.cursor_node
        if node and node.allow_expand and node.is_expanded:
            node.collapse()
        else:
            self.action_cursor_parent()

    def action_open_branch(self):
        node = self.cursor_node
        if node and node.allow_expand:
            if not node.is_expanded:
                node.expand()
            elif node.children:
                self.move_cursor(node.children[0])


class TreeBrowser(App):
    CSS = """
    Screen { background: #161821; }
    #title { height: 1; background: #292c3c; color: #bd93f9; padding: 0 1; text-style: bold; }
    ReportScreen { background: #161821; }
    ReportScreen TabbedContent { height: 1fr; }
    #searchbar { height: 1; background: #292c3c; }
    #query { width: 1fr; height: 1; border: none; padding: 0 1; }
    #counter { width: auto; padding: 0 1; color: #f1fa8c; }
    #workspace { height: 1fr; }
    #sidebar { width: 43%; border-right: solid #52617a; }
    #report { width: 1fr; height: 1fr; }
    TabPane { padding: 0; height: 1fr; }
    TabbedContent ContentSwitcher { height: 1fr; }
    .page { height: 1fr; padding: 0 1; scrollbar-size: 1 1; }
    #stats { height: auto; padding: 0 1; background: #222537; }
    Tree { height: 1fr; padding: 0 1; background: #161821; scrollbar-size: 1 1; }
    Tree > .tree--guides { color: #52617a; }
    Tree:focus > .tree--cursor { background: #354561; }
    #info { height: 5; border-top: solid #52617a; padding: 0 1; scrollbar-size: 1 1; }
    Footer { background: #292c3c; }
    """
    ENABLE_COMMAND_PALETTE = False

    def __init__(self, model, elapsed=0, original="", reference=None):
        super().__init__()
        self.bind("slash", "search", description=tr("Search"))
        self.bind("ctrl+f", "search", show=False)
        self.bind("f3", "next_match(1)", show=False)
        self.bind("shift+f3", "next_match(-1)", show=False)
        self.bind("a", "expand", description=tr("Expand all"))
        self.bind("c", "collapse", description=tr("Collapse all"))
        self.bind("r", "reset", description=tr("Focus issues"))
        self.bind("f", "width", description=tr("Report width"))
        self.bind("q", "report", description=tr("Report"))
        self.bind("ctrl+q", "quit", description=tr("Quit"))
        self.bind("escape", "cancel_search", show=False)
        self.original = Text.from_ansi(original) if original else Text(model.name)
        self.reference = reference
        self.index = SearchIndex(model.report)
        self.matches = []
        self.position = -1
        self.nodes = {}
        self.elapsed = elapsed
        self.model = model
        self.directory = SmartTree(model.label(Path(".")), data=Path("."))
        self.directory.show_root = True
        self.directory.guide_depth = 3
        self.directory.auto_expand = True

    def compose(self) -> ComposeResult:
        yield Static(Text("PyHandoff  /  " + self.model.name + "    " + tr("Click a folder or press Enter")), id="title")
        report = self.model.report
        if "summary" in report:
            stats = Text()
            for key, title, color in (("passed", "Passed checks", GREEN), ("warnings", "Warnings", ORANGE),
                                      ("errors", "Errors", RED), ("partial", "Partial checks", BLUE),
                                      ("skipped", "Skipped checks", "#a6adc8"), ("not_applicable", "N/A", "#a6adc8")):
                stats.append(f"{tr(title)} {report['summary'][key]}   ", style=f"bold {color}")
            yield Static(stats, id="stats")
        with Horizontal(id="searchbar"):
            yield Input(placeholder="/  " + tr("File or PH code") + "  ↵", compact=True, select_on_focus=False, id="query")
            yield Static("F3 / Shift+F3", id="counter", markup=False)
        with Horizontal(id="workspace"):
            with Vertical(id="sidebar"):
                yield self.directory
                with VerticalScroll(id="info"):
                    yield Static(id="details", markup=False)
            with TabbedContent(id="report"):
                for title, page in zip(("Checks", "Issues", "Data", "Notes"), report_pages(report, self.elapsed)):
                    with TabPane(tr(title), id=title.lower()):
                        with VerticalScroll(classes="page"):
                            yield Static(page, markup=False)

        yield Footer(show_command_palette=False)

    def on_mount(self):
        self.populate(self.model.full)
        self.directory.focus()

    def populate(self, full):
        tree = self.directory
        model = self.model
        target = tree.root
        self.nodes = {Path("."): tree.root}

        def add(parent, path, directory):
            nonlocal target
            if path == model.focus_path:
                target = parent
            folders, issues, other = model.entries(path, directory)
            for child, children in folders:
                branch = parent.add(model.label(child), data=child, expand=full or bool(model.affected[child]))
                add(branch, child, children)
            for child in issues:
                leaf = parent.add_leaf(model.file_label(child), data=child)
                self.nodes[child] = leaf
                if child == model.focus_path:
                    target = leaf
            if other and (path == Path(".") or model.affected[path]):
                parent = parent.add(Text(tr("{n} other files").format(n=len(other)), style="#a6adc8"),
                                    expand=full)
            for child in other:
                self.nodes[child] = parent.add_leaf(model.file_label(child), data=child)

        with self.batch_update():
            tree.clear()
            add(tree.root, Path("."), model.tree)
            tree.root.expand()
            tree.move_cursor(tree.root)
            tree.scroll_home(animate=False)
        tree.reveal(target)
        self.show_details(target)

    def show_details(self, node):
        path = node.data
        if path is None:
            text = node.label.copy()
        else:
            text = Text(self.model.name if path == Path(".") else safe_text(path.as_posix()), style="bold #61afef")
            if path in self.model.counts:
                text.append(f"    {self.model.counts[path]} " + tr("files"), style="#a6adc8")
                text.append(f"\n{tr('Errors')} {self.model.errors[path]}  ", style=RED)
                text.append(f"{tr('Warnings')} {self.model.warnings[path]}  ", style=ORANGE)
                text.append(f"{self.model.affected[path]} " + tr("affected files"), style="#a6adc8")
            if self.matches and self.matches[self.position][0] == path:
                text.append("\n" + self.matches[self.position][1], style=f"bold {YELLOW}")
            for line, rule, detail in self.model.details.get(path, ()):
                text.append("\n" + (f"L{line}  " if line else "") + rule + "  ", style="#f1fa8c")
                text.append(detail, style="#f8f8f2")
        self.query_one("#details", Static).update(text)
        self.query_one("#info", VerticalScroll).scroll_home(animate=False)

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted):
        self.show_details(event.node)

    def action_report(self):
        self.push_screen(ReportScreen(self.original, self.reference))

    @on(Click, "#counter")
    def next_on_click(self):
        if self.matches:
            self.action_next_match(1)
        else:
            self.action_search()

    def action_search(self):
        query = self.query_one("#query", Input)
        # Widget.focus() schedules a later callback and may drop the first keystroke.
        query.value = ""
        self.screen.set_focus(query)

    def action_cancel_search(self):
        self.query_one("#query", Input).value = ""
        if self.query_one("#sidebar").display:
            self.directory.focus()
        else:
            self.query_one(TabbedContent).active_pane.query_one(VerticalScroll).focus()

    def on_input_changed(self, event: Input.Changed):
        self.matches = []
        self.position = -1
        self.query_one("#counter", Static).update("F3 / Shift+F3")
        if self.directory.cursor_node:
            self.show_details(self.directory.cursor_node)

    def on_input_submitted(self, event: Input.Submitted):
        self.matches = self.index.find(event.value)
        self.position = -1
        if not self.matches:
            event.input.select_all()
            self.query_one("#counter", Static).update(tr("No matches"))
            return
        self.action_next_match(1)

    def action_next_match(self, step):
        if not self.matches:
            return
        self.position = (self.position + step) % len(self.matches)
        path, _ = self.matches[self.position]
        target = self.nodes[path]
        self.query_one("#sidebar").display = True
        self.screen.set_focus(self.directory)
        parent = target.parent
        while parent is not None:
            parent.expand()
            parent = parent.parent
        self.query_one("#counter", Static).update(f"{self.position + 1}/{len(self.matches)}  F3 / Shift+F3")
        self.directory.reveal(target)
        self.show_details(target)

    def action_width(self):
        sidebar = self.query_one("#sidebar")
        sidebar.display = not sidebar.display
        if sidebar.display:
            self.directory.focus()
        else:
            self.query_one(TabbedContent).active_pane.query_one(VerticalScroll).focus()

    def action_expand(self):
        self.directory.root.expand_all()

    def action_collapse(self):
        self.directory.root.collapse_all().expand()
        self.directory.move_cursor(self.directory.root)

    def action_reset(self):
        self.query_one("#sidebar").display = True
        self.action_cancel_search()
        self.populate(False)
