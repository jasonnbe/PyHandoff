from .i18n import tr
from rich.panel import Panel
from rich.table import Table
from rich.padding import Padding
from rich import box
from collections import defaultdict
from pathlib import Path

from rich.text import Text

from .theme import console

from .config import (
    VERSION,
    AUTHOR,
    DESCRIPTION,
)

from .display import safe_text
from .project_tree import ProjectTree


# ============================================================
# Logo
# ============================================================

LOGO = r"""
      ____        _   _                 _       __  __
     |  _ \ _   _| | | | __ _ _ __   __| | ___ / _|/ _|
     | |_) | | | | |_| |/ _` | '_ \ / _` |/ _ \ |_| |_
     |  __/| |_| |  _  | (_| | | | | (_| |  __/  _|  _|
     |_|    \__, |_| |_|\__,_|_| |_|\__,_|\___|_| |_|
            |___/
"""


# ============================================================
# Status styles
# ============================================================

STATUS_STYLES = {
    "PASS": "success",
    "WARN": "warning",
    "ERROR": "error",
    "SKIP": "skip",
    "PARTIAL": "info",
    "N/A": "muted",
    "FOUND": "success",
    "TRACKED": "success",
    "DECLARED": "success",
    "MISSING": "warning",
    "UNTRACKED": "warning",
    "IGNORED": "warning",
    "CWD_RISK": "warning",
    "UNDECLARED": "warning",
    "UNVERIFIED": "skip",
}


# ============================================================
# Separator
# ============================================================

def separator():

    width = max(
        10,
        min(console.width - 8, 62)
    )

    console.print()

    console.print(
        "    " + "─" * width,
        style="separator"
    )

    console.print()


# ============================================================
# Section heading
# ============================================================

def heading(title, style="inspection"):

    console.print(
        f"    [*] {title}",
        style=style
    )

    console.print()


# ============================================================
# Display logo and information
# ============================================================

def print_header():

    console.print(
        LOGO,
        style="logo"
    )

    console.print(
        f"    PyHandoff v{VERSION}",
        style="project"
    )

    console.print(
        f"    {tr(DESCRIPTION)}",
        style="normal"
    )

    console.print(
        f"    {tr('Author')}: {AUTHOR}",
        style="muted"
    )

    console.print()

    print_legend()

    separator()


# ============================================================
# Color legend
# ============================================================

def print_legend():

    rows = [
        [
            (tr("Structure"), "structure"),
            (tr("Warning"), "warning"),
            (tr("Error"), "error"),
            (tr("Details"), "normal"),
        ],
        [
            (tr("Inspection"), "inspection"),
            (tr("Rule ID"), "rule"),
            (tr("Summary"), "summary"),
        ],
    ]

    for row in rows:

        text = Text("    ")

        for name, style in row:

            text.append("● ", style=style)

            text.append(
                f"{name:<13}",
                style=style
            )

        console.print(text)


# ============================================================
# Project input
# ============================================================

def prompt_project_path():

    prompt = Text(
        tr("    [>] Enter project path: "),
        style="input"
    )

    return console.input(prompt)


# ============================================================
# Display labeled values
# ============================================================

def print_value(label, value, style="number"):

    line = Text("    ")

    line.append(
        f"{label:<24}",
        style="normal"
    )

    line.append(
        safe_text(value),
        style=style
    )

    console.print(line)


# ============================================================
# Project overview
# ============================================================

def version_fields(report):
    info = report.get("python_version")
    if not info:
        return
    if info["declared"]:
        yield "Python requirement", f'{info["declared"]} ({info["source"]})'
    env = info["environment"]
    effective = info
    if effective["conflict"]:
        yield "Python range", tr("No matching version")
    else:
        yield "Python minimum (est.)", effective["minimum"] or tr("Unknown version")
        upper = effective["upper_bound"]
        if not upper:
            upper = tr("No upper bound" if info["declared"] and not info["invalid"] else "Upper bound unknown")
        yield "Python upper bound", upper
    if env:
        yield "With local .venv", env["constraints"]
        if env["conflict"]:
            yield "Local environment", tr("No matching version")
        if env["missing"]:
            yield "No version metadata", ", ".join(env["missing"])
    if info["target"]:
        yield "Pipfile target", info["target"]
    if info["evidence"]:
        item = info["evidence"]
        yield "Syntax requires", f'>={info["syntax_minimum"]}  {item["feature"]}  {item["file"]}:L{item["line"]}'
    if info["incomplete"]:
        invalid = ", ".join(str(item) for item in info["invalid"] if item)
        yield "Python analysis", (tr("Incomplete version evidence") + (" " + invalid if invalid else "")).rstrip()


def print_overview(report, verbose=False, tree=None):

    heading(tr("Project Overview"))

    if report.get("project_root", ".") != ".":
        print_value(tr("Detected project root"), report["project_root"])
    print_value(tr("Target OS"), report["target"])
    if "project_type" in report:
        print_value(tr("Project type"), tr(report["project_type"]))
    for label, value in version_fields(report):
        print_value(tr(label), value)
    if verbose:
        for entry in report.get("python_version", {}).get("installed", []):
            print_value(entry["package"] + " " + entry["version"], "Python " + entry["requires"])
    file_count = len(report["python_files"])

    tree = tree or ProjectTree(report, verbose=verbose)
    if not tree.interactive:
        tree.draw(console)
    if not tree.interactive and not tree.full:
        console.print(tr("    Use --browse to toggle folders or --tree all to show everything."), style="muted")

    console.print()

    print_value(
        tr("Python files"),
        file_count
    )

    print_value(
        tr("Dependencies"),
        len(report["dependencies"]["third_party"])
    )

    print_value(
        tr("Resource refs"),
        len(report["resources"])
    )

    git = report["git"]

    if git["is_repository"]:

        print_value(
            tr("Git repository"),
            tr("Yes"),
            "success"
        )

    else:

        print_value(
            tr("Git repository"),
            tr("Unavailable"),
            "skip"
        )


# ============================================================
# Inspection results
# ============================================================

# ============================================================
# Inspection results
# ============================================================

def coverage_detail(check):
    parts = [f'{check["inspected"]} {tr(check["unit"])}']
    if check["unresolved"]:
        parts.append(f'{tr("Unresolved")} {check["unresolved"]}')
    return " · ".join(parts)


def auxiliary_note(item):
    refs = item["references"]
    scopes = ", ".join(sorted({tr(r["scope"]) for r in refs}))
    return f'{item["module"]} [{scopes}]  {refs[0]["file"]}'


def print_inspection_results(report, verbose=False):

    heading(tr("Inspection Results"))

    table = Table.grid(
        padding=(0, 1)
    )

    table.add_column(
        width=9,
        no_wrap=True
    )

    table.add_column(
        width=10,
        no_wrap=True
    )

    table.add_column(
        min_width=12,
        max_width=30
    )

    table.add_column(
        justify="right"
    )

    for check in report["checks"]:

        status = check["status"]

        style = STATUS_STYLES.get(
            status,
            "normal"
        )

        rule = check.get("rule", "")

        title = Text(
            tr(check["title"]),
            style="normal"
        )

        if check["coverage"] == "PARTIAL" and status != "PARTIAL":
            title.append(" · " + tr("PARTIAL"), style="info")
        if verbose and check["coverage"] not in {"SKIP", "N/A"}:
            title.append("\n" + coverage_detail(check), style="muted")
        elif check["unresolved"]:
            title.append(f' · {tr("Unresolved")} {check["unresolved"]}', style="muted")

        count = check["count"]

        count_text = Text(
            str(count) if count else "—",
            style="number" if count else "muted"
        )

        table.add_row(
            Text(
                f"[{status}]",
                style=style
            ),
            Text(
                rule,
                style="rule"
            ),
            title,
            count_text,
        )

    console.print(
        Padding(table, (0, 0, 0, 4))
    )

# ============================================================
# Display issues grouped by source file
# ============================================================

def issue_detail(issue):
    detail = safe_text(issue["detail"])
    if issue["rule"] == "PH404":
        return detail.partition(":")[0] + " " + tr("has no explicit text encoding")
    if issue["rule"] == "PH202" and "variable_count" in issue:
        return tr("Missing environment template ({count} variables)").format(
            count=issue["variable_count"]
        )
    if issue.get("platforms"):
        systems = ", ".join(issue["platforms"])
        prefix = tr("Possible") + " " if issue["confidence"] == "low" else ""
        return f"{prefix}{detail} [{systems}]"
    return detail


def print_issues(report, verbose=False):

    issues = report["issues"]

    if not issues:

        console.print(
            tr("    [+] No issues detected by completed checks."),
            style="success"
        )

        return

    console.print(
        tr("    [!] Issues"),
        style="warning"
    )

    console.print()

    grouped = defaultdict(list)

    for issue in issues:

        file_path = issue["file"]

        if file_path is None:
            file_name = tr("Project")
        else:
            file_name = Path(file_path).as_posix()

        grouped[file_name].append(issue)

    for file_name in sorted(
        grouped,
        key=str.lower
    ):

        console.print(
            f"    {safe_text(file_name)}",
            style="filename"
        )

        file_issues = sorted(
            grouped[file_name],
            key=lambda item: (
                item["line"] or 0,
                item["rule"]
            )
        )
        encoding_lines = [str(i["line"]) for i in file_issues if i["rule"] == "PH404"]
        if file_name.endswith(".ipynb"):
            encoding_lines = []
        if not verbose and len(encoding_lines) > 1:
            first = next(i for i in file_issues if i["rule"] == "PH404")
            file_issues = [i for i in file_issues if i["rule"] != "PH404" or i is first]

        for index, issue in enumerate(file_issues):

            is_last = index == len(file_issues) - 1

            connector = (
                "└── " if is_last else "├── "
            )

            line_number = issue["line"]

            location = (
                f"L{line_number}"
                if line_number is not None
                else "-"
            )

            if issue.get("cell"):
                location = f"{tr('Cell')} {issue['cell']} L{issue['cell_line']} "

            line = Text("    ")

            line.append(
                connector,
                style="structure"
            )

            line.append(
                f"{location:<7}",
                style="info"
            )

            line.append(
                f"{issue['rule']:<8}",
                style=(
                    "error"
                    if issue["severity"] == "error"
                    else "rule"
                )
            )

            detail = issue_detail(issue)
            if issue["rule"] == "PH404" and not verbose and len(encoding_lines) > 1:
                detail = tr("No explicit text encoding") + " (L" + ", L".join(encoding_lines) + ")"
            line.append(
                detail,
                style=(
                    "error"
                    if issue["severity"] == "error"
                    else "detail"
                )
            )

            references = issue.get(
                "references",
                []
            )

            if len(references) > 1:
                extra_count = len(references) - 1

                ref_label = "ref" if extra_count == 1 else "refs"

                line.append(
                    f"  (+{extra_count} {tr(ref_label)})",
                    style="warning"
                )

            console.print(line)

            if verbose and issue.get("origins"):
                chain = " -> ".join(
                    f"{name} (L{number})" if number else name
                    for name, number in issue["origins"]
                )
                console.print(Text(f"            {tr('Source')}: {chain}", style="muted"))

            # Show all references in verbose mode
            if verbose and len(references) > 1:

                for ref in references:

                    ref_file = Path(
                        ref["file"]
                    ).as_posix()

                    ref_line = ref.get("line")

                    location = (
                        f"{ref_file}:{ref_line}"
                        if ref_line
                        else ref_file
                    )

                    console.print(
                        f"            └── {safe_text(location)}",
                        style="muted"
                    )

        console.print()


    if any(issue["rule"] == "PH404" for issue in issues):
        console.print(Text(tr('    PH404  Specify the file encoding, e.g. encoding="utf-8".'), style="info"))
        console.print()


# ============================================================
# Show additional inspection information
# ============================================================

def print_verbose_details(report):

    heading(tr("Dependency Details"))

    dependencies = report["dependencies"]

    groups = [
        (tr("Standard Library"), dependencies["standard"]),
        (tr("Third-party Candidates"), dependencies["third_party"]),
        (tr("Local Modules"), dependencies["local"]),
    ]

    for title, modules in groups:

        console.print(
            f"    {title} ({len(modules)})",
            style="inspection"
        )

        sorted_modules = sorted(
            modules,
            key=str.lower
        )

        for index, module in enumerate(sorted_modules):

            connector = (
                "└── "
                if index == len(sorted_modules) - 1
                else "├── "
            )

            console.print(
                f"    {connector}{safe_text(module)}",
                style="structure"
            )

        console.print()

    heading(tr("Dependency Declaration Details"))

    dependency_report = report["dependency_report"]

    for name in sorted(set(dependency_report["files"]) | {"requirements.txt", "pyproject.toml"}):

        found = name in dependency_report["files"]

        print_value(
            name,
            "FOUND" if found else "NOT FOUND",
            "success" if found else "muted",
        )

    for module, status in dependency_report["results"].items():
        if module not in dependency_report["core"]:
            continue
        print_value(
            module,
            status,
            STATUS_STYLES.get(status, "normal")
        )

    console.print()

    heading(tr("Resource Details"))

    for item in report["resources"]:

        status = item["status"]

        line = Text("    ")

        line.append(
            f"[{status}] ",
            style=STATUS_STYLES.get(
                status,
                "normal"
            )
        )

        line.append(
            safe_text(item["resource"]),
            style="normal"
        )

        location = (f"{tr('Cell')} {item['cell']} L{item['cell_line']}"
                    if item.get("cell") else str(item["line"]))
        line.append(
            f"  {safe_text(item['file'])}:{location}",
            style="info"
        )

        console.print(line)

    console.print()

    heading(tr("Git Details"))

    git = report["git"]

    if git["error"]:

        console.print(
            f"    [SKIP] {git['error']}",
            style="skip"
        )

    else:

        print_value(
            tr("Tracked files"),
            git["tracked_count"]
        )

        console.print()

        for item in git["resources"]:

            status = item["status"]

            line = Text("    ")

            line.append(
                f"[{status}] ",
                style=STATUS_STYLES.get(
                    status,
                    "normal"
                )
            )

            line.append(
                safe_text(item["resource"]),
                style="detail"
            )

            console.print(line)

            for ref in item["references"]:

                console.print(
                    f"        └── "
                    f"{safe_text(ref['file'])}:{ref['line']}",
                    style="muted"
                )


# ============================================================
# Display incomplete or skipped checks
# ============================================================

def diagnostic_messages(report, verbose=False):

    messages = []
    aux_env = report["environment"].get("auxiliary", {})
    if aux_env:
        messages.append(tr("Auxiliary environment variables") + "  " + ", ".join(sorted(aux_env)))
    auxiliary = report["dependency_report"]["auxiliary"]
    if auxiliary:
        messages.append(tr("Review auxiliary dependencies separately"))
        messages.extend(auxiliary_note(item) for item in auxiliary)
    dynamic = report["dynamic"]
    labels = {
        "RUNTIME_CODE": "Runtime code was not executed or inspected",
        "CALL_ARGUMENT": "Paths from helper arguments",
        "SELECTION": "Collection paths",
        "BRANCH": "Conditional paths",
        "LOOP": "Loop paths",
        "ENV_DEFAULT": "Environment fallback",
        "DYNAMIC_PATH": "Unknown resource path",
        "DYNAMIC_IMPORT": "Unknown module name",
        "DYNAMIC_COMMAND": "Unknown program name",
    }
    for item in dynamic if verbose else dynamic[:5]:
        location = f'{item["file"]}:L{item["line"]}'
        if "cell" in item:
            location = f'{item["file"]} #{item["cell"]}:L{item["cell_line"]}'
        label = tr(labels.get(item["reason"], item["reason"]))
        if "definition" in item:
            location += f' → {item["definition"]}:L{item["definition_line"]}'
        options = ", ".join(
            f'{c["resource"]} ({tr(c["status"])})' if "resource" in c else c.get("program") or c.get("module", "")
            for c in item["candidates"]
        )
        messages.append(f'{location} {item["function"]}() {label} {options}'.rstrip())
    if not verbose and len(dynamic) > 5:
        messages.append(tr("Show {count} more dynamic calls with -v.").format(count=len(dynamic) - 5))

    reasons = {
        "EXTERNAL_CWD": "working directory outside the project or on another system",
        "DYNAMIC_CWD": "unknown working directory",
        "CONDITIONAL_CWD": "working directory depends on control flow",
        "INVALID_CWD": "working directory missing or inaccessible",
        "UNKNOWN_MODE": "unknown file mode",
        "OUTSIDE_PROJECT": "path outside the project",
        "PATH_FORMAT": "unsupported local path format",
        "EXPANSION": "path requires expansion",
        "NOT_REGULAR_FILE": "not a regular file",
        "FILESYSTEM_ERROR": "filesystem access failed",
    }
    groups = defaultdict(list)
    for item in report["resources"]:
        if item["status"] == "UNVERIFIED":
            key = (item["file"], item["reason"], item["chdir_line"])
            groups[key].append(f'L{item["line"]} {item["resource"]}')
    for (file, reason, changed_at), entries in groups.items():
        location = f"{file}:L{changed_at}" if changed_at else str(file)
        explanation = tr(reason)
        if explanation == reason:
            explanation = reasons.get(reason, reason)
        messages.append(f'{location}  {tr("Unverified")}: {explanation} — {", ".join(entries)}')

    git_error = report["git"]["error"]

    git_messages = {
        "GIT_NOT_INSTALLED": tr("Git is unavailable."),
        "REPOSITORY_UNAVAILABLE": tr("No accessible Git working tree."),
        "GIT_COMMAND_FAILED": tr("Git command failed."),
    }

    if git_error:

        messages.append(
            git_messages.get(
                git_error,
                git_error
            )
        )

    messages.extend(
        report["dependency_report"]["diagnostics"]
    )

    if report["summary"]["incomplete"]:

        messages.append(
            tr("Some checks could not be fully verified.")
        )

    return messages


def print_diagnostics(report, verbose=False):
    messages = diagnostic_messages(report, verbose)
    if not messages:
        return

    console.print()

    for message in messages:

        console.print(
            f"    [*] {safe_text(message)}",
            style="muted"
        )


# ============================================================
# Final inspection summary
# ============================================================

def print_summary(report, elapsed):


    summary = report["summary"]

    status = summary["status"]

    # Select panel color
    status_styles = {
        "CHECKS PASSED": "success",
        "REVIEW REQUIRED": "warning",
        "ERRORS DETECTED": "error",
        "INCOMPLETE": "skip",
    }

    status_style = status_styles.get(
        status,
        "summary"
    )

    # Create summary table
    table = Table.grid(
        padding=(0, 1),
        expand=True
    )

    table.add_column(
        width=9,
        no_wrap=True
    )

    table.add_column(
        ratio=1
    )

    table.add_column(
        justify="right"
    )

    # Summary statistics
    rows = [
        ("PASS", tr("Passed checks"), summary["passed"]),
        ("WARN", tr("Warnings"), summary["warnings"]),
        ("ERROR", tr("Errors"), summary["errors"]),
        ("PARTIAL", tr("Partial checks"), summary["partial"]),
        ("SKIP", tr("Skipped checks"), summary["skipped"]),
        ("N/A", tr("Not applicable"), summary["not_applicable"]),
    ]

    for label, title, count in rows:

        style = STATUS_STYLES[label]

        # Dim inactive warnings and errors
        if count == 0 and label != "PASS":
            style = "muted"

        table.add_row(
            Text(
                f"[{label}]",
                style=style
            ),
            Text(
                title,
                style="normal"
            ),
            Text(
                str(count),
                style="number"
            )
        )

    # Empty row
    table.add_row("", "", "")

    # Final status
    table.add_row(
        Text(tr("Status"), style="normal"),
        Text(tr(status), style=status_style),
        ""
    )

    table.add_row(
        Text(tr("Score"), style="normal"),
        Text(f'{summary.get("score", 100)}/100  {summary.get("grade", "A")}', style="info"),
        ""
    )

    # Scan duration
    table.add_row(
        Text(tr("Duration"), style="normal"),
        Text(
            f"{elapsed:.3f}s",
            style="info"
        ),
        ""
    )

    # Incomplete inspection
    if summary["incomplete"]:

        table.add_row(
            Text(tr("Note"), style="muted"),
            Text(
                tr("Some checks are incomplete."),
                style="warning"
            ),
            ""
        )

    # Create summary panel
    panel = Panel(
        table,
        title=Text(
            tr(" Inspection Summary "),
            style="summary"
        ),
        title_align="center",
        border_style=status_style,
        box=box.ROUNDED,
        padding=(1, 2),
        width=max(
            20,
            min(console.width - 8, 62)
        ),
    )

    console.print(
        Padding(panel, (0, 0, 0, 4))
    )

    console.print()

def print_quiet(report):

    console.print(
        f"PyHandoff: {safe_text(report['project_root'] if report.get('project_root', '.') != '.' else report['project_name'])} [{report['target']}]",
        style="project"
    )

    console.print()

    for rule, count in sorted(report["counts"].items()):

        line = Text()

        line.append(
            f"{rule:<10}",
            style="rule"
        )

        line.append(
            str(count),
            style="number"
        )

        console.print(line)

    summary = report["summary"]

    console.print()

    console.print(
        tr("{warnings} warnings, {errors} errors, {partial} partial, {skipped} skipped, {not_applicable} N/A.").format(**summary),
        style="normal"
    )

    if summary["incomplete"]:

        console.print(
            tr("Results may be incomplete."),
            style="warning"
        )


# ============================================================
# Main output renderer
# ============================================================

def render_report(
    report,
    elapsed,
    verbose=False,
    quiet=False,
    tree=None,
):


    if report.get("ignored_rules"):
        print_value(tr("Ignored rules"), ", ".join(report["ignored_rules"]))
    if "incremental" in report:
        print_value(tr("Reused files"), report["incremental"]["reused"])
    if report["git"].get("commit"):
        print_value(tr("Git commit"), report["git"]["commit"])
    if "impact" in report:
        impact = report["impact"]
        print_value(tr("Resource references"), impact["resource"])
        for ref in impact["references"]:
            mark = "? " if ref["possible"] else ""
            console.print(Text(f"    {mark}{safe_text(ref['file'])}:L{ref['line']}  {safe_text(ref['function'])}"))
        if not impact["references"]:
            console.print(tr("No matches"))
    # Quiet mode
    if quiet:
        if "pst" in report:
            from .pst import advisory_lines
            console.print(Text(next(advisory_lines(report))))
        print_quiet(report)
        return

    console.print()

    # Project overview
    print_overview(
        report,
        tree=tree,
        verbose=verbose
    )

    separator()

    # Inspection results
    print_inspection_results(report, verbose)

    # Diagnostics
    print_diagnostics(report, verbose)

    # Detailed information
    if verbose:

        separator()

        print_verbose_details(report)

    # Issues
    if report["issues"]:

        separator()

        print_issues(
            report,
            verbose=verbose
        )

    else:

        console.print()

    if "pst" in report:
        from .pst import advisory_lines
        separator()
        for line in advisory_lines(report):
            console.print(Text("    " + line, style="info"))
        console.print()
    # Final summary
    print_summary(
        report,
        elapsed
    )
