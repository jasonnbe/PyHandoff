"""An in-memory view of the scanned files. Browsing never rescans the project."""

from collections import Counter, defaultdict
from pathlib import Path

from rich.tree import Tree
from rich.text import Text

from .display import build_tree, safe_text
from .i18n import tr
from .theme import GREEN, ORANGE, RED, YELLOW, GRAY


LARGE_PROJECT = 30


class ProjectTree:
    def __init__(self, report, mode="auto", verbose=False, interactive=False):
        self.report = report
        self.name = safe_text(report["project_name"])
        root = report["project_path"]
        files = report["python_files"]
        self.tree = build_tree(root, files)
        self.interactive = interactive
        self.details = defaultdict(list)
        self.rules = defaultdict(set)
        self.errors = Counter()
        self.warnings = Counter()
        self.counts = Counter()
        self.affected = Counter()
        for issue in report["issues"]:
            # A single finding may refer to multiple files, even across folders.
            # Count it once in each affected subtree and once in the project.
            touched = {Path(".")}
            locations = [issue, *issue.get("references", [])]
            for location in locations:
                if location.get("file"):
                    path = Path(location["file"])
                    touched.add(path)
                    touched.update(path.parents)
                    self.rules[path].add(issue["rule"])
                    detail = (location.get("line"), issue["rule"], safe_text(issue["detail"]))
                    if detail not in self.details[path]:
                        self.details[path].append(detail)
            if issue["severity"] == "error":
                self.errors.update(touched)
            elif issue["severity"] == "warning":
                self.warnings.update(touched)
        for file in files:
            path = file.relative_to(root)
            for parent in path.parents:
                self.counts[parent] += 1
                if path in self.rules:
                    self.affected[parent] += 1

        self.full = mode == "all" or (mode == "auto" and (verbose or (not interactive and len(files) <= LARGE_PROJECT)))
        # Prefer the deepest directory containing the same set of findings.
        candidates = [p for p in self.affected if p != Path(".")]
        self.focus_path = min(candidates, key=lambda p: (
            -self.errors[p] - self.warnings[p], -self.errors[p], -len(p.parts), p.as_posix().casefold()
        ), default=Path("."))
        if not candidates and self.rules:
            self.focus_path = min(self.rules, key=self.rank)

    def rank(self, path):
        return (-self.errors[path], -self.warnings[path], path.name.casefold(), path.name)

    def label(self, path, *, arrows=False):
        label = Text()
        if arrows and path != Path("."):
            label.append("▼ " if self.full or self.affected[path] else "▶ ", style="structure")
        label.append((self.name if path == Path(".") else safe_text(path.name)) + "/", style=f"bold {GREEN}")
        if self.errors[path] or self.warnings[path]:
            if self.errors[path]:
                label.append(f"  {tr('Error')} {self.errors[path]}", style=RED)
            if self.warnings[path]:
                label.append(f"  {tr('Warning')} {self.warnings[path]}", style=ORANGE)
        else:
            label.append(f"  {self.counts[path]} " + tr("files"), style=GRAY)
        return label

    def file_label(self, path):
        color = RED if path in self.errors else ORANGE
        line = Text(safe_text(path.name), style=color if path in self.rules else GREEN)
        if path in self.rules:
            line.append("  " + " ".join(sorted(self.rules[path])), style=YELLOW)
        return line

    def entries(self, path, directory):
        folders, issues, other = [], [], []
        for name, children in sorted(directory.items(), key=lambda item: item[0].lower()):
            child = path / name
            if children is not None:
                folders.append((child, children))
            elif child in self.rules:
                issues.append(child)
            else:
                other.append(child)
        folders.sort(key=lambda pair: self.rank(pair[0]))
        issues.sort(key=self.rank)
        return folders, issues, other

    def draw(self, console):
        def populate(parent, path, entries):
            folders, issues, other = self.entries(path, entries)
            for child, children in folders:
                branch = parent.add(self.label(child, arrows=True))
                if self.full or self.affected[child]:
                    populate(branch, child, children)
            for child in issues + (other if self.full else []):
                parent.add(self.file_label(child))
            if other and not self.full:
                parent.add(Text("▶ " + tr("{n} other files").format(n=len(other)), style="muted"))

        root = Tree(self.label(Path(".")), guide_style="structure")
        populate(root, Path("."), self.tree)
        console.print(root)
