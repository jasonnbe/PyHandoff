from .config import VERSION, AUTHOR, DESCRIPTION


# ============================================================
# Logo
# ============================================================

def logo():
    print(r"""
      ____        _   _                 _       __  __
     |  _ \ _   _| | | | __ _ _ __   __| | ___ / _|/ _|
     | |_) | | | | |_| |/ _` | '_ \ / _` |/ _ \ |_| |_
     |  __/| |_| |  _  | (_| | | | | (_| |  __/  _|  _|
     |_|    \__, |_| |_|\__,_|_| |_|\__,_|\___|_| |_|
            |___/
    """)


# ============================================================
# Project information
# ============================================================

def info():
    print(f"    PyHandoff v{VERSION}")
    print(f"    {DESCRIPTION}")
    print(f"    Author: {AUTHOR}")
    print()


# ============================================================
# Separator
# ============================================================

def separator():
    print()
    print("    " + "─" * 40)
    print()


# ============================================================
# Build directory tree
# ============================================================

def build_tree(project_path, python_files):

    tree = {}

    for file_path in python_files:

        relative_path = file_path.relative_to(project_path)

        current = tree

        # Create nested directory structure
        for part in relative_path.parts[:-1]:
            current = current.setdefault(part, {})

        # Add Python file
        current[relative_path.name] = None

    return tree


# ============================================================
# Print directory tree
# ============================================================

def print_tree(tree, prefix="    "):

    # Sort directories first, then files
    items = sorted(
        tree.items(),
        key=lambda item: (
            item[1] is None,
            item[0].lower()
        )
    )

    for index, (name, content) in enumerate(items):

        is_last = index == len(items) - 1

        connector = "└── " if is_last else "├── "

        # Directory
        if isinstance(content, dict):

            print(f"{prefix}{connector}{name}/")

            extension = "    " if is_last else "│   "

            print_tree(content, prefix + extension)

        # File
        else:

            print(f"{prefix}{connector}{name}")


# ============================================================
# Count directories
# ============================================================

def count_directories(tree):

    count = 0

    for content in tree.values():

        if isinstance(content, dict):

            count += 1

            count += count_directories(content)

    return count


# ============================================================
# Display project structure
# ============================================================

def display_project_tree(project_path, python_files):

    # Build directory tree
    directory_tree = build_tree(
        project_path,
        python_files
    )

    # Display root directory
    project_name = project_path.name

    if project_name:
        print(f"    {project_name}/")
    else:
        print(f"    {project_path}")

    # Display directory structure
    print_tree(directory_tree)

    # Count directories
    directory_count = count_directories(directory_tree)

    separator()

    # Display statistics
    print(f"    [+] Directories: {directory_count}")
    print(f"    [+] Python files: {len(python_files)}")


# ============================================================
# Display detailed import analysis
# ============================================================

def print_imports(project_imports):

    print("\n    [*] Import analysis\n")

    if not project_imports:
        print("    [!] No import information available.")
        return

    items = sorted(
        project_imports.items(),
        key=lambda item: str(item[0]).lower()
    )

    for index, (file_path, imports) in enumerate(items):

        is_last = index == len(items) - 1

        connector = "└── " if is_last else "├── "

        prefix = "    " if is_last else "│   "

        # Display file path
        print(f"    {connector}{file_path}")

        # No imported modules
        if not imports:

            print(f"    {prefix}└── No imports")

            continue

        # Sort imported modules
        modules = sorted(imports, key=str.lower)

        for i, module in enumerate(modules):

            is_last_module = i == len(modules) - 1

            branch = "└── " if is_last_module else "├── "

            print(f"    {prefix}{branch}{module}")


# ============================================================
# Display dependency classification
# ============================================================

def print_dependencies(dependencies):

    standard = dependencies["standard"]
    third_party = dependencies["third_party"]
    local = dependencies["local"]

    total = len(standard) + len(third_party) + len(local)

    print("\n    [*] Dependency analysis\n")

    print(f"    Dependencies ({total})")

    groups = [
        ("Standard Library", standard),
        ("Third-party Candidates", third_party),
        ("Local Modules", local)
    ]

    for index, (title, modules) in enumerate(groups):

        is_last = index == len(groups) - 1

        connector = "└── " if is_last else "├── "

        prefix = "    " if is_last else "│   "

        # Display category
        print(f"    {connector}{title} ({len(modules)})")

        # Sort modules
        sorted_modules = sorted(
            modules,
            key=str.lower
        )

        # Display module names
        for i, module in enumerate(sorted_modules):

            is_last_module = i == len(sorted_modules) - 1

            branch = "└── " if is_last_module else "├── "

            print(f"    {prefix}{branch}{module}")

    separator()

    # Display dependency statistics
    print(f"    [+] Standard library: {len(standard)}")
    print(f"    [+] Third-party candidates: {len(third_party)}")
    print(f"    [+] Local modules: {len(local)}")


# ============================================================
# Display analysis errors
# ============================================================

def print_analysis_errors(errors):

    if not errors:
        return

    print("\n    [!] Analysis errors\n")

    for index, (file_path, message) in enumerate(errors):

        is_last = index == len(errors) - 1

        connector = "└── " if is_last else "├── "

        prefix = "    " if is_last else "│   "

        print(f"    {connector}{file_path}")
        print(f"    {prefix}└── {message}")

    separator()

    print(f"    [!] Failed files: {len(errors)}")
    print("    [!] Analysis results may be incomplete.")

# ============================================================
# Display PH001 path inspection results
# ============================================================

def print_path_issues(path_issues):

    print("\n    [*] Path inspection\n")

    # No issues detected
    if not path_issues:

        print(
            "    [+] No hardcoded absolute paths detected."
        )

        return

    # Group issues by file
    grouped_issues = {}

    for issue in path_issues:

        file_path = issue["file"]

        grouped_issues.setdefault(
            file_path,
            []
        ).append(issue)

    # Sort file paths
    files = sorted(
        grouped_issues.items(),
        key=lambda item: str(item[0]).lower()
    )

    print(f"    Path Issues ({len(path_issues)})")

    # Display affected files
    for file_index, (file_path, issues) in enumerate(files):

        is_last_file = file_index == len(files) - 1

        file_connector = "└── " if is_last_file else "├── "

        file_prefix = "    " if is_last_file else "│   "

        print(
            f"    {file_connector}{file_path.as_posix()}"
        )

        # Sort issues by line number
        issues = sorted(
            issues,
            key=lambda issue: (
                issue["line"],
                issue["column"]
            )
        )

        # Display individual issues
        for issue_index, issue in enumerate(issues):

            is_last_issue = issue_index == len(issues) - 1

            issue_connector = (
                "└── " if is_last_issue else "├── "
            )

            issue_prefix = (
                "    " if is_last_issue else "│   "
            )

            line = issue["line"]
            rule = issue["rule"]
            path_type = issue["type"]
            path_value = issue["path"]

            print(
                f"    {file_prefix}"
                f"{issue_connector}"
                f"Line {line} [{rule}]"
            )

            print(
                f"    {file_prefix}"
                f"{issue_prefix}"
                f"├── Type: {path_type}"
            )

            # Escape control characters for terminal output
            safe_path = "".join(
                char if char.isprintable()
                else repr(char)[1:-1]
                for char in path_value
            )

            print(
                f"    {file_prefix}"
                f"{issue_prefix}"
                f"└── {safe_path}"
            )

    separator()

    print(
        "    [!] PH001: Hardcoded absolute paths detected."
    )

    print()

    print(
        f"    [*] Affected files: {len(grouped_issues)}"
    )

    print(
        f"    [*] Absolute paths: {len(path_issues)}"
    )

    print("\n    Suggestion:")

    print(
        "    Use project-relative or configurable paths."
    )

# ============================================================
# Escape non-printable characters
# ============================================================

def safe_text(value):

    return "".join(
        char if char.isprintable()
        else repr(char)[1:-1]
        for char in str(value)
    )


# ============================================================
# Display resource inspection results
# ============================================================

def print_resource_results(resources):

    print("\n    [*] Resource inspection\n")

    if not resources:

        print(
            "    [*] No supported resource references detected."
        )

        return

    # Group resource references by source file
    grouped_resources = {}

    for resource in resources:

        file_path = resource["file"]

        grouped_resources.setdefault(
            file_path,
            []
        ).append(resource)

    # Sort files
    files = sorted(
        grouped_resources.items(),
        key=lambda item: str(item[0]).lower()
    )

    # Resource status labels
    status_labels = {
        "FOUND": "[FOUND]",
        "MISSING": "[MISSING?]",
        "CWD_RISK": "[CWD RISK]",
        "UNVERIFIED": "[UNVERIFIED]",
    }

    # Resource statistics
    counts = {
        "FOUND": 0,
        "MISSING": 0,
        "CWD_RISK": 0,
        "UNVERIFIED": 0,
    }

    print(f"    Resources ({len(resources)})")

    # Display source files
    for file_index, (file_path, items) in enumerate(files):

        is_last_file = file_index == len(files) - 1

        file_connector = (
            "└── " if is_last_file else "├── "
        )

        file_prefix = (
            "    " if is_last_file else "│   "
        )

        print(
            f"    {file_connector}"
            f"{safe_text(file_path.as_posix())}"
        )

        # Sort resource references by line number
        items = sorted(
            items,
            key=lambda item: item["line"]
        )

        # Display individual resources
        for item_index, item in enumerate(items):

            is_last_item = item_index == len(items) - 1

            item_connector = (
                "└── " if is_last_item else "├── "
            )

            item_prefix = (
                "    " if is_last_item else "│   "
            )

            line = item["line"]
            function = item["function"]
            resource_path = safe_text(item["resource"])
            status = item["status"]
            rule = item["rule"]

            counts[status] += 1

            label = status_labels[status]

            rule_label = f" [{rule}]" if rule else ""

            print(
                f"    {file_prefix}"
                f"{item_connector}"
                f"Line {line}{rule_label}"
            )

            print(
                f"    {file_prefix}"
                f"{item_prefix}"
                f"├── Function: {function}"
            )

            print(
                f"    {file_prefix}"
                f"{item_prefix}"
                f"└── {resource_path}  {label}"
            )

    separator()

    # Display PH004 warning
    if counts["MISSING"]:

        print(
            "    [!] PH004: Referenced resources "
            "may be missing."
        )

        print(
            "        Check whether these resources "
            "are included in the project."
        )

        print()

    # Display working-directory warning
    if counts["CWD_RISK"]:

        print(
            "    [!] PH003: Working directory "
            "dependency detected."
        )

        print(
            "        Resource availability may depend "
            "on the launch directory."
        )

        print()

    # Display statistics
    print(
        f"    [+] Found: {counts['FOUND']}"
    )

    print(
        f"    [*] Possibly missing: {counts['MISSING']}"
    )

    print(
        f"    [*] Working directory risks: "
        f"{counts['CWD_RISK']}"
    )

    print(
        f"    [*] Unverified: {counts['UNVERIFIED']}"
    )

    # All supported resource references found
    if counts["FOUND"] == len(resources):

        print(
            "\n    [+] All checked resource references "
            "were found."
        )

# ============================================================
# Display Git handoff inspection
# ============================================================

def print_git_results(report):

    print("\n    [*] Git handoff inspection\n")

    error = report["error"]

    # Git not installed
    if error == "GIT_NOT_INSTALLED":

        print(
            "    [!] Git is not installed or not available in PATH."
        )

        print(
            "    [*] Git inspection skipped."
        )

        return

    # Repository unavailable
    if error == "REPOSITORY_UNAVAILABLE":

        print(
            "    [*] No accessible Git working tree detected."
        )

        print(
            "    [*] Git inspection skipped."
        )

        return

    # Git command failed
    if error == "GIT_COMMAND_FAILED":

        print(
            "    [!] Failed to retrieve Git information."
        )

        print(
            "    [*] Git inspection skipped."
        )

        return

    # Repository information
    print("    Repository")

    print("    ├── Git installed          [YES]")

    print("    ├── Git repository         [YES]")

    print(
        f"    └── Tracked files          "
        f"[{report['tracked_count']}]"
    )

    resources = report["resources"]

    if not resources:

        print(
            "\n    [*] No eligible local resources to inspect."
        )

        return

    # Git statistics
    counts = {
        "TRACKED": 0,
        "UNTRACKED": 0,
        "IGNORED": 0,
        "UNVERIFIED": 0,
    }

    print(
        f"\n    Resource Tracking ({len(resources)})"
    )

    # Display resource tree
    for index, item in enumerate(resources):

        is_last = index == len(resources) - 1

        connector = "└── " if is_last else "├── "

        prefix = "    " if is_last else "│   "

        resource_name = safe_text(item["resource"])

        status = item["status"]

        rule = item["rule"]

        counts[status] += 1

        rule_label = f" [{rule}]" if rule else ""

        print(
            f"    {connector}{resource_name} "
            f"[{status}]{rule_label}"
        )

        # Show reference locations for warnings
        if status not in {"UNTRACKED", "IGNORED"}:
            continue

        references = item["references"]

        for ref_index, reference in enumerate(references):

            is_last_ref = ref_index == len(references) - 1

            branch = (
                "└── " if is_last_ref else "├── "
            )

            file_path = safe_text(
                reference["file"].as_posix()
            )

            line = reference["line"]

            print(
                f"    {prefix}{branch}"
                f"{file_path}:{line}"
            )

    separator()

    # PH301
    if counts["UNTRACKED"]:

        print(
            "    [!] PH301: Untracked resources detected."
        )

        print(
            "        Verify whether these resources "
            "should be included in Git."
        )

        print()

    # PH302
    if counts["IGNORED"]:

        print(
            "    [!] PH302: Ignored resources detected."
        )

        print(
            "        Review Git ignore rules or provide "
            "resource setup instructions."
        )

        print()

    # Summary
    print(
        f"    [+] Tracked: {counts['TRACKED']}"
    )

    print(
        f"    [*] Untracked: {counts['UNTRACKED']}"
    )

    print(
        f"    [*] Ignored: {counts['IGNORED']}"
    )

    print(
        f"    [*] Unverified: {counts['UNVERIFIED']}"
    )

    if counts["TRACKED"] == len(resources):

        print(
            "\n    [+] All checked resources "
            "are tracked by Git."
        )