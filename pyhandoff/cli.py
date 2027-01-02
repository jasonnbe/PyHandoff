from .rules.environment import check_environment
from contextlib import nullcontext
from collections import Counter
from .progress import LineProgress, ScanProgress
from .project_tree import ProjectTree

import argparse
import os
import sys

from .i18n import tr, set_language
from .json_reporter import json_report, workspace_json

from pathlib import Path
from time import perf_counter

from .config import VERSION
from .core.targets import SYSTEMS
from .core.python_versions import python_versions

from .theme import console

from .scanner import SOURCE_TYPES, detect_projects, scan_python_files, sibling_modules

from .analyzer import (
    analyze_project,
    get_local_modules,
    classify_imports,
)

from .rules.delivery import VERIFY
from .rules.git import inspect_git
from .rules.resources import check_spelling, impact_references
from .rules.dependencies import resolve_package_name

from .report import build_report, collect_dependencies, RULE_NAMES

from .output import (
    print_header,
    prompt_project_path,
    render_report,
)


# ============================================================
# Command-line arguments
# ============================================================

def parse_arguments():

    language = argparse.ArgumentParser(add_help=False)
    language.add_argument("--lang", choices=("en", "zh"), default="en")
    set_language(language.parse_known_args()[0].lang)
    parser = argparse.ArgumentParser(
        prog="pyhandoff",
        description=tr("Python Project Portability Inspector"),
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="help", help=tr("Show help and exit"))
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help=tr("Terminal language"))
    parser.add_argument(
        "--target", choices=("all", *SYSTEMS), default="all",
        help=tr("Target operating system (default: all)"),
    )
    parser.add_argument("--asset", action="append", default=[], metavar="PATH",
                        help=tr("Require a project-relative file (repeatable)"))
    parser.add_argument("--delivery", action="store_true", help=tr("Check delivery risks and Git changes"))
    parser.add_argument("--hash-resources", action="store_true", help=tr("Record SHA-256 checksums in a JSON manifest"))
    parser.add_argument("--root", type=Path, help=tr("Recipient project directory"))
    parser.add_argument("--venv", type=Path, help=tr("Verify metadata in this virtual environment"))
    parser.add_argument("--extra", action="append", default=[], metavar="GROUP",
                        help=tr("Require a pyproject optional group (repeatable)"))
    parser.add_argument("--include-aux", action="store_true", help=tr("Verify auxiliary dependencies and resources"))
    parser.add_argument("--manifest", type=Path, metavar="FILE", help=tr("Write a new handoff checklist (.md or .json)"))
    parser.add_argument("--sarif", type=Path, metavar="FILE", help=tr("Write a new SARIF 2.1.0 report"))
    parser.add_argument("--verify-external", action="store_true", help=tr("Check local external paths for the manifest"))
    parser.add_argument("--output", type=Path, help=tr("Write a new JSON file"))
    parser.add_argument("--exclude", action="append", default=[], help=tr("Exclude a name or glob (repeatable)"))
    parser.add_argument("--no-auto-root", action="store_true",
                        help=tr("Use the selected directory as a single project root"))
    parser.add_argument("--stubs", action="store_true", help=tr("Include .pyi stub files"))
    parser.add_argument("--no-notebooks", action="store_true", help=tr("Skip Jupyter notebooks"))
    parser.add_argument("--virtual-clone", metavar="REV", help=tr("Compare local files against a local Git commit"))
    parser.add_argument("--explain", type=str.upper, choices=RULE_NAMES, metavar="RULE",
                        help=tr("Explain one rule without scanning"))
    parser.add_argument("--ignore-rule", action="append", default=[], type=str.upper, metavar="RULE",
                        choices=[r for r in RULE_NAMES if r != "PARSE" and r not in VERIFY], help=tr("Omit a rule (repeatable)"))
    parser.add_argument("--incremental", action="store_true", help=tr("Reuse unchanged static analysis"))
    parser.add_argument("--impact", metavar="PATH", help=tr("Find references to a project resource"))
    parser.add_argument("--strict", action="store_true", help=tr("Exit with code 1 on warnings"))

    parser.add_argument(
        "--version",
        action="version",
        help=tr("Show version and exit"),
        version=f"PyHandoff v{VERSION}",
    )

    parser.add_argument(
        "command",
        nargs="?",
        choices=["check", "rules", "verify"],
        help=tr("Inspect a Python project"),
    )

    parser.add_argument(
        "path",
        nargs="?",
        help=tr("Project directory or source file"),
    )

    parser.add_argument("--tree", choices=("auto", "issues", "all"), default="auto",
                        help=tr("Choose which directories to expand"))
    parser.add_argument("--reference", type=Path, help=tr("Open a saved UTF-8 text report alongside this scan"))
    parser.add_argument("--browse", action="store_true", help=tr("Browse directories after the report"))

    pst = parser.add_mutually_exclusive_group()
    pst.add_argument("--pst", action="store_true", help=tr("Run the configured local PST1-Sol reviewer"))
    pst.add_argument("--no-pst", action="store_true", help=tr("Skip local PST1-Sol review"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help=tr("Print JSON only"))

    mode.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help=tr("Display detailed inspection results"),
    )

    mode.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help=tr("Display summary only"),
    )

    args = parser.parse_intermixed_args()
    if (args.command == "rules" or args.explain) and (args.asset or args.delivery or args.hash_resources):
        parser.error("Delivery options require a scan")
    if args.command == "verify":
        if not args.path or any((args.asset, args.manifest, args.delivery, args.hash_resources, args.pst, args.explain,
                                 args.sarif, args.incremental, args.browse, args.reference, args.impact,
                                 args.ignore_rule, args.exclude, args.virtual_clone, args.target != "all",
                                 args.stubs, args.no_auto_root, args.no_notebooks)):
            parser.error("verify requires a JSON handoff manifest and verification options")
    elif args.root or args.venv or args.include_aux or args.extra:
        parser.error("--root, --venv, --extra and --include-aux require verify")
    if args.hash_resources and (not args.manifest or args.manifest.suffix.lower() != ".json"):
        parser.error("--hash-resources requires --manifest FILE.json")
    if args.verify_external and not args.manifest:
        parser.error("--verify-external requires --manifest")
    if args.manifest and (args.explain or args.manifest.suffix.lower() not in {".md", ".json"}
                          or args.manifest == args.output):
        parser.error("--manifest requires a separate .md or .json file and a project scan")
    if args.sarif and (args.explain or args.sarif in {args.output, args.manifest}):
        parser.error("--sarif requires a separate file and a project scan")
    return args


# ============================================================
# Validate project path
# ============================================================

def validate_project_path(value):

    path = Path(
        value.strip().strip('"') or "."
    ).expanduser()

    if not path.exists():

        raise ValueError(
            tr("Path does not exist.")
        )

    if not path.is_dir() and not (path.is_file() and path.suffix.lower() in SOURCE_TYPES):

        raise ValueError(
            tr("Expected a project directory or Python source file.")
        )

    return path.resolve()


# ============================================================
# Interactive project selection
# ============================================================

def get_project_path():

    while True:

        try:

            value = prompt_project_path()

            return validate_project_path(value)

        except (
            ValueError,
            OSError,
            RuntimeError
        ) as error:

            console.print(
                f"    [ERROR] {error}",
                style="error"
            )


# ============================================================
# Main application
# ============================================================

def inspect_project(project_path, python_files, single_file, target, progress, revision=None, impact=None, incremental=False, ignored=(), delivery=False, assets=()):
    # Analyze Python files
    dynamic = []
    metrics = Counter()
    syntax = {}
    path_imports = {}
    guards = set()
    local_modules = get_local_modules(project_path, python_files)
    if single_file:
        local_modules.update(sibling_modules(project_path))
    cache = None
    if incremental:
        from .core.incremental import ScanCache
        cache = ScanCache(project_path, python_files, target, local_modules)
    (
        project_imports,
        errors,
        path_issues,
        resources,
        environment_variables,
        platform_issues,
    ) = analyze_project(
        project_path,
        python_files,
        local_modules,
        target=target, dynamic=dynamic, progress=progress, metrics=metrics, cache=cache, syntax=syntax,
        path_imports=path_imports, guards=guards,
    )

    if progress is not None:

        progress.stage("Classifying dependencies...")

    # Classify dependencies
    dependencies = classify_imports(
        project_imports,
        local_modules
    )

    if progress is not None:

        progress.stage("Inspecting Git repository...")

    # Git inspection
    if assets:
        from .rules.delivery import add_assets
        add_assets(project_path, resources, assets)
    check_spelling(project_path, resources)
    git_report = inspect_git(project_path, resources, python_files, revision)

    from .core.layout import layout
    roles, entries = layout(project_path, python_files, guards)
    environment_report = check_environment(
        project_path,
        environment_variables, single_file=single_file, roles=roles
    )

    if progress is not None:

        progress.stage("Generating inspection report...")

    # Build unified report
    deps = collect_dependencies(project_path, dependencies, project_imports, path_imports, roles)
    core_syntax = {p: v for p, v in syntax.items() if roles[p.as_posix()] == "core"}
    version = python_versions(
        deps["files"], core_syntax or syntax, errors, project_path, {resolve_package_name(m) for m in deps["core"]},
    )
    report = build_report(
        dependency_report=deps, delivery=delivery, version=version,
        project_path=project_path,
        python_files=python_files,
        project_imports=project_imports,
        dependencies=dependencies,
        path_issues=path_issues,
        resources=resources,
        git_report=git_report,
        errors=errors,
        environment_report=environment_report,
        platform_issues=platform_issues,
        dynamic=dynamic, metrics=metrics, ignored=ignored, path_imports=path_imports, roles=roles,
        target=target,
    )

    report["python_version"] = version
    report["entry_points"] = entries
    if report["project_type"] in {"library", "script"} and any(e["kind"] == "console" for e in entries):
        report["project_type"] = "cli"
    if core_syntax:
        extra = max(((v[0], p.as_posix()) for p, v in syntax.items() if p not in core_syntax and v[0]), default=None)
        if extra:
            report["python_version"]["auxiliary_syntax"] = dict(minimum=f"3.{extra[0]}", file=extra[1])
    if cache:
        report["incremental"] = cache.stats
    if impact:
        report["impact"] = impact_references(project_path, impact, resources, dynamic)
    return report


def main():

    args = parse_arguments()

    if args.command == "verify":
        from .verify import run_verify
        return run_verify(args)

    if args.explain:
        from .explain import ADVICE
        import json
        rule = args.explain
        title = tr(RULE_NAMES[rule])
        advice = ADVICE[rule][int(args.lang == "zh")]
        if args.json:
            print(json.dumps(dict(schema_version=1, rule=rule, title=title, advice=advice)))
        else:
            console.print(f"{rule}  {title}\n{advice}")
        return 0

    if args.command == "rules":
        from .explain import ADVICE
        import json
        items = [
            {
                "rule": rule,
                "title": tr(title),
                "advice": ADVICE[rule][int(args.lang == "zh")],
            }
            for rule, title in RULE_NAMES.items()
        ]
        if args.json:
            print(json.dumps(dict(schema_version=1, rules=items)))
        else:
            for item in items:
                console.print(f'{item["rule"]}  {item["title"]}\n{item["advice"]}\n')
        return 0

    reference = None
    if args.reference:
        if args.quiet or args.json or not args.reference.is_file():
            print("[ERROR] --reference requires a text file and interactive output.", file=sys.stderr)
            return 2
        try:
            reference = args.reference.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            print(f"[ERROR] {error}", file=sys.stderr)
            return 2
        args.browse = True

    # Display logo and legend
    if not args.quiet and not args.json:

        print_header()

    try:

        if args.command == "check":

            project_path = validate_project_path(
                args.path or "."
            )

        elif args.quiet or args.json or args.output or args.manifest or args.strict or args.sarif:

            project_path = Path.cwd().resolve()

        else:

            project_path = get_project_path()

    except (
        ValueError,
        OSError,
        RuntimeError
    ) as error:

        print(f"[ERROR] {error}", file=sys.stderr)

        return 2

    except (KeyboardInterrupt, EOFError):

        print(tr("Cancelled."), file=sys.stderr)

        return 130

    from .pst import PROFILE, attach_review
    prompted = not (args.command or args.output or args.manifest or args.strict or args.quiet or args.json or args.sarif)
    use_pst = args.pst or (prompted and not args.no_pst and
                          (os.environ.get("PYHANDOFF_PST_ROOT") or PROFILE.is_file()))
    start_time = perf_counter()

    live = console.is_terminal and not console.is_dumb_terminal
    animation = nullcontext()
    if not (args.quiet or args.json):
        if os.environ.get("PYCHARM_HOSTED", ""):
            animation = LineProgress(console)
        elif live and console.file.isatty():
            animation = ScanProgress(console)
        elif console.is_terminal or args.browse or not args.command:
            animation = LineProgress(console)

    try:

        with animation as progress:

            # Scan Python files
            markers = {}
            python_files = scan_python_files(
                project_path, exclude=args.exclude, stubs=args.stubs, notebooks=not args.no_notebooks,
                markers=None if args.no_auto_root else markers,
            )
            single_file = project_path.is_file()
            if single_file:
                project_path = project_path.parent

            if not python_files:

                print(tr("No Python files found."), file=sys.stderr)

                return 1

            if single_file or args.no_auto_root:
                groups = [(project_path, python_files, None)]
            else:
                groups = detect_projects(project_path, python_files, markers, args.exclude)
            if not groups:
                print(tr("No Python files found."), file=sys.stderr)
                return 1

            if args.asset and len(groups) != 1:
                raise ValueError("--asset requires a single project root")
            results = []
            for base, files, marker in groups:
                started = perf_counter()
                report = inspect_project(
                    base, files, single_file, args.target, progress, revision=args.virtual_clone,
                    impact=args.impact, incremental=args.incremental, ignored=args.ignore_rule, delivery=args.delivery, assets=args.asset,
                )
                report["project_root"] = base.relative_to(project_path).as_posix()
                report["root_marker"] = marker
                if use_pst:
                    if progress:
                        progress.stage("Reviewing with PST1-Sol...")
                    attach_review(report, perf_counter() - started, args.lang)
                results.append((report, perf_counter() - started))

    except (OSError, ValueError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 2

    except KeyboardInterrupt:

        print(tr("Cancelled."), file=sys.stderr)

        return 130

    # Calculate elapsed time
    elapsed = perf_counter() - start_time
    exit_code = 0
    if any(r["summary"]["errors"] for r, _ in results):
        exit_code = 2
    elif args.strict and any(r["summary"]["warnings"] for r, _ in results):
        exit_code = 1

    if args.manifest:
        from .manifest import write_manifest
        try:
            write_manifest(args.manifest, results, args.lang, args.verify_external, args.hash_resources)
        except (OSError, ValueError) as error:
            print(f"[ERROR] {error}", file=sys.stderr)
            return 2
        if not args.json:
            console.print(tr("Handoff checklist"), str(args.manifest), markup=False)
    if args.sarif:
        from .json_reporter import sarif_report
        try:
            with args.sarif.open("x", encoding="utf-8") as stream:
                stream.write(sarif_report(results, project_path))
        except OSError as error:
            print(f"[ERROR] {error}", file=sys.stderr)
            return 2
    if args.json or args.output:
        payload = (json_report(results[0][0], elapsed) if len(results) == 1
                   else workspace_json(project_path, results, elapsed))
        if args.output:
            try:
                with args.output.open("x", encoding="utf-8") as stream:
                    stream.write(payload)
            except OSError as error:
                print(f"[ERROR] {error}", file=sys.stderr)
                return 2
        if args.json:
            sys.stdout.write(payload)
            return exit_code

    terminal = live and sys.stdin is not None and sys.stdin.isatty() and console.file.isatty()
    pycharm = bool(os.environ.get("PYCHARM_HOSTED"))
    browse = not args.quiet and (args.browse or prompted)
    line_mode = browse and pycharm and not terminal
    if browse and not (terminal or line_mode):
        if not args.quiet:
            console.print(tr("Enable terminal emulation for interactive browsing."), style="muted")
        browse = False
    for report, duration in results:
        show_report(report, elapsed if len(results) == 1 else duration, args, browse, reference, line_mode)
    return exit_code


def show_report(report, elapsed, args, browse, reference, line_mode=False):
    tree = None if args.quiet else ProjectTree(report, args.tree, args.verbose, browse and not line_mode)

    # Display final report
    with console.capture() if browse and tree and not line_mode else nullcontext() as capture:
        render_report(report, elapsed, verbose=args.verbose, quiet=args.quiet, tree=tree)
    if line_mode:
        from .browser import browse_lines
        browse_lines(tree, console, elapsed, reference)
    if capture:
        from .browser import TreeBrowser
        original = capture.get()
        console.file.write(original)
        console.file.flush()
        TreeBrowser(tree, elapsed, original, reference).run(mouse=True)
