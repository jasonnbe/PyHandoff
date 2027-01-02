from .rules.environment import check_environment
from contextlib import nullcontext
from collections import Counter
from .progress import LineProgress, ScanProgress
from .project_tree import LARGE_PROJECT, ProjectTree

import argparse
import os
import sys

from .i18n import tr, set_language
from .json_reporter import json_report

from pathlib import Path
from time import perf_counter

from .config import VERSION
from .core.targets import SYSTEMS

from .theme import console

from .scanner import SOURCE_TYPES, scan_python_files, sibling_modules

from .analyzer import (
    analyze_project,
    get_local_modules,
    classify_imports,
)

from .rules.git import inspect_git

from .report import build_report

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
    parser.add_argument("--output", type=Path, help=tr("Write a new JSON file"))
    parser.add_argument("--exclude", action="append", default=[], help=tr("Exclude a name or glob (repeatable)"))
    parser.add_argument("--stubs", action="store_true", help=tr("Include .pyi stub files"))
    parser.add_argument("--no-notebooks", action="store_true", help=tr("Skip Jupyter notebooks"))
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
        choices=["check"],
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

    return parser.parse_intermixed_args()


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

def main():

    args = parse_arguments()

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

        elif args.quiet or args.json or args.output or args.strict:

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
            python_files = scan_python_files(
                project_path, exclude=args.exclude, stubs=args.stubs, notebooks=not args.no_notebooks
            )
            single_file = project_path.is_file()
            if single_file:
                project_path = project_path.parent

            if not python_files:

                print(tr("No Python files found."), file=sys.stderr)

                return 1

            # Analyze Python files
            dynamic = []
            metrics = Counter()
            local_modules = get_local_modules(project_path, python_files)
            if single_file:
                local_modules.update(sibling_modules(project_path))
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
                target=args.target, dynamic=dynamic, progress=progress, metrics=metrics,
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
            git_report = inspect_git(
                project_path,
                resources
            )

            environment_report = check_environment(
                project_path,
                environment_variables
            )

            if progress is not None:

                progress.stage("Generating inspection report...")

            # Build unified report
            report = build_report(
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
                dynamic=dynamic, metrics=metrics,
                target=args.target,
            )

    except (OSError, UnicodeError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 2

    except KeyboardInterrupt:

        print(tr("Cancelled."), file=sys.stderr)

        return 130

    # Calculate elapsed time
    elapsed = perf_counter() - start_time
    exit_code = 0
    if report["summary"]["errors"]:
        exit_code = 2
    elif args.strict and report["summary"]["warnings"]:
        exit_code = 1

    if args.json or args.output:
        payload = json_report(report, elapsed)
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

    prompted = not (args.command or args.output or args.strict or args.quiet)
    browse = (args.browse or (prompted and len(python_files) > LARGE_PROJECT))
    if browse and not (live and sys.stdin.isatty() and console.file.isatty()):
        if not args.quiet:
            console.print(tr("Enable terminal emulation for interactive browsing."), style="muted")
        browse = False
    tree = None if args.quiet else ProjectTree(report, args.tree, args.verbose, browse)

    # Display final report
    with console.capture() if browse and tree else nullcontext() as capture:
        render_report(report, elapsed, verbose=args.verbose, quiet=args.quiet, tree=tree)
    if capture:
        from .browser import TreeBrowser
        original = capture.get()
        console.file.write(original)
        console.file.flush()
        TreeBrowser(tree, elapsed, original, reference).run(mouse=True)

    return exit_code
