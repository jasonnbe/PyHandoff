from pathlib import Path

from packaging.utils import canonicalize_name

from ..config import IMPORT_PACKAGE_MAP, PACKAGE_ALTERNATIVES
from ..display import separator
from ..core.declarations import DEPENDENCY_FILES, Declarations, find_dependency_files


def load_dependencies(dependency_files, diagnostics=None, constraints=None, evidence=None):
    if not dependency_files:
        return set(), True
    name, path = next(iter(dependency_files.items()))
    root = path.parents[len(name.split("/")) - 1]
    parser = Declarations(root)
    for path in dependency_files.values():
        parser.read(path)
    if diagnostics is not None:
        diagnostics.extend(parser.diagnostics)
    if constraints is not None:
        constraints.update({k: sorted(v) for k, v in parser.constraints.items()})
    if evidence is not None:
        evidence.update(runtime={k: sorted(v) for k, v in sorted(parser.runtime.items())},
                        extras={label: {k: sorted(v) for k, v in sorted(group.items())}
                                for label, group in sorted(parser.extras.items())},
                        sources=sorted(parser.sources))
    return parser.packages, not parser.diagnostics


def resolve_package_name(module):

    package_name = IMPORT_PACKAGE_MAP.get(
        module,
        module
    )

    return canonicalize_name(package_name)


AUXILIARY_DIRS = {
    "example": "examples", "examples": "examples", "demo": "examples", "demos": "examples",
    "samples": "examples", "tutorials": "examples", "scripts": "tools", "tools": "tools", "doc": "docs", "docs": "docs",
    "benchmarks": "benchmarks", "benchmark": "benchmarks",
}


def dependency_scope(file):
    """Classify relative source paths, keeping ordinary package submodules in core."""
    path = Path(file)
    dirs = [part.casefold() for part in path.parts[:-1]]
    stem = path.stem.casefold()
    if dirs and dirs[0] in AUXILIARY_DIRS:
        return AUXILIARY_DIRS[dirs[0]]
    if path.suffix.lower() == ".ipynb" or (dirs and dirs[0] == "notebooks"):
        return "notebooks"
    if (any(part in {"tests", "test"} for part in dirs) or stem == "conftest"
            or stem.startswith("test_") or stem.endswith("_test")):
        return "tests"
    return "core"


def dependency_usage(modules, project_imports, path_imports=None, roles=None):
    usage = {name: [] for name in sorted(modules)}
    for file, imports in project_imports.items():
        scope = roles[file.as_posix()] if roles else dependency_scope(file)
        for module in modules.intersection(imports):
            routed = module in (path_imports or {}).get(file, ())
            usage[module].append({"file": file, "line": None, "scope": "external_path" if routed else scope})
    for refs in usage.values():
        refs.sort(key=lambda r: (r["scope"] != "core", str(r["file"]).casefold()))
    return usage


# ============================================================
# Find module usage
# ============================================================

def find_module_usage(module, project_imports):

    used_files = []

    for file_path, imports in project_imports.items():

        if module in imports:
            used_files.append(file_path)

    return sorted(
        used_files,
        key=lambda path: str(path).lower()
    )


# ============================================================
# Display dependency file status
# ============================================================

def print_dependency_files(dependency_files):

    print("    Dependency Files")

    for index, file_name in enumerate(DEPENDENCY_FILES):

        is_last = index == len(DEPENDENCY_FILES) - 1

        connector = "└── " if is_last else "├── "

        if file_name in dependency_files:
            status = "[FOUND]"
        else:
            status = "[NOT FOUND]"

        print(
            f"    {connector}{file_name:<25}{status}"
        )


# ============================================================
# PH103 - Missing dependency declaration file
# ============================================================

def report_ph103(third_party):

    print(
        "\n    [!] PH103: Missing dependency declaration file"
    )

    print("\n        Detected candidates:")

    modules = sorted(
        third_party,
        key=str.lower
    )

    for index, module in enumerate(modules):

        is_last = index == len(modules) - 1

        connector = "└── " if is_last else "├── "

        print(f"        {connector}{module}")

    print("\n        Suggestion:")

    print(
        "        Declare your project dependencies in"
    )

    print(
        "        requirements.txt or pyproject.toml."
    )


# ============================================================
# PH101 - Possible undeclared dependency
# ============================================================

def report_ph101(module, project_imports):

    package_name = resolve_package_name(module)

    print(
        "\n    [!] PH101: Possible undeclared dependency"
    )

    print(f"\n        Module: {module}")

    print(f"        Package candidate: {package_name}")

    print("\n        Used in:")

    used_files = find_module_usage(
        module,
        project_imports
    )

    for index, file_path in enumerate(used_files):

        is_last = index == len(used_files) - 1

        connector = "└── " if is_last else "├── "

        print(
            f"        {connector}{file_path.as_posix()}"
        )

    print("\n        Suggestion:")

    print(
        "        Verify the corresponding package and add it"
    )

    print(
        "        to your dependency declaration if required."
    )


# ============================================================
# Compare detected and declared dependencies
# ============================================================

def compare_dependencies(third_party, declared, complete):

    results = {}

    modules = sorted(
        third_party,
        key=str.lower
    )

    for module in modules:

        package_name = resolve_package_name(module)

        alternatives = {canonicalize_name(name) for name in PACKAGE_ALTERNATIVES.get(module, ())}
        if package_name in declared or declared.intersection(alternatives):

            status = "DECLARED"

        elif not complete:

            status = "UNVERIFIED"

        else:

            status = "UNDECLARED"

        results[module] = status

    return results


# ============================================================
# Display dependency comparison
# ============================================================

def print_dependency_results(results):

    print("\n    Dependencies")

    items = list(results.items())

    for index, (module, status) in enumerate(items):

        is_last = index == len(items) - 1

        connector = "└── " if is_last else "├── "

        if status == "DECLARED":

            label = "[DECLARED]"

        elif status == "UNVERIFIED":

            label = "[UNVERIFIED]"

        else:

            label = "[UNDECLARED?]"

        print(
            f"    {connector}{module:<25}{label}"
        )


# ============================================================
# Display dependency check summary
# ============================================================

def print_dependency_summary(results):

    declared_count = 0
    undeclared_count = 0
    unverified_count = 0

    for status in results.values():

        if status == "DECLARED":
            declared_count += 1

        elif status == "UNDECLARED":
            undeclared_count += 1

        elif status == "UNVERIFIED":
            unverified_count += 1

    separator()

    print(
        f"    [+] Declared: {declared_count}"
    )

    print(
        f"    [*] Possibly undeclared: {undeclared_count}"
    )

    print(
        f"    [*] Unverified: {unverified_count}"
    )


# ============================================================
# Main dependency inspection
# ============================================================

def check_dependencies(
    project_path,
    dependencies,
    project_imports
):

    third_party = dependencies["third_party"]

    print(
        "\n    [*] Dependency declaration check\n"
    )

    # Find dependency declaration files
    dependency_files = find_dependency_files(
        project_path
    )

    # Display dependency file status
    print_dependency_files(dependency_files)

    # No third-party candidates detected
    if not third_party:

        print(
            "\n    [+] No third-party candidates detected."
        )

        return

    # PH103 - Missing dependency declaration file
    if not dependency_files:

        report_ph103(third_party)

        return

    # Load dependency declarations
    declared, complete = load_dependencies(
        dependency_files
    )

    # Compare dependencies
    results = compare_dependencies(
        third_party,
        declared,
        complete
    )

    # Display comparison results
    print_dependency_results(results)

    # Report incomplete parsing
    if not complete:

        print(
            "\n    [!] Some dependency declarations "
            "could not be fully verified."
        )

    # PH101 - Possible undeclared dependencies
    for module, status in results.items():

        if status == "UNDECLARED":

            report_ph101(
                module,
                project_imports
            )

    # Display dependency summary
    print_dependency_summary(results)

    # Successful name matching
    if complete and all(
        status == "DECLARED"
        for status in results.values()
    ):

        print(
            "\n    [+] All detected candidates have "
            "matching declarations."
        )