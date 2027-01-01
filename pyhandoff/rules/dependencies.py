from packaging.requirements import Requirement, InvalidRequirement
from packaging.utils import canonicalize_name

from ..config import IMPORT_PACKAGE_MAP
from ..display import separator

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


# ============================================================
# Supported dependency files
# ============================================================

DEPENDENCY_FILES = (
    "requirements.txt",
    "pyproject.toml",
)


# ============================================================
# Find dependency declaration files
# ============================================================

def find_dependency_files(project_path):

    found_files = {}

    for file_name in DEPENDENCY_FILES:

        file_path = project_path / file_name

        if file_path.is_file():
            found_files[file_name] = file_path

    return found_files


# ============================================================
# Parse requirements.txt
# ============================================================

def parse_requirements(file_path):

    packages = set()

    complete = True

    try:

        with open(
            file_path,
            "r",
            encoding="utf-8-sig"
        ) as f:

            for line_number, line in enumerate(f, start=1):

                line = line.strip()

                # Skip empty lines and comments
                if not line or line.startswith("#"):
                    continue

                # Remove common inline comments
                line = line.split(" #", 1)[0].strip()

                if not line:
                    continue

                # Skip unsupported pip directives
                if line.startswith("-"):

                    complete = False

                    print(
                        f"    [!] Unsupported pip directive: "
                        f"{file_path.name}:{line_number}"
                    )

                    continue

                try:

                    requirement = Requirement(line)

                    package_name = canonicalize_name(
                        requirement.name
                    )

                    packages.add(package_name)

                except InvalidRequirement:

                    complete = False

                    print(
                        f"    [!] Invalid or unsupported requirement: "
                        f"{file_path.name}:{line_number}"
                    )

    except (OSError, UnicodeError) as error:

        print(
            f"    [-] Cannot read {file_path.name}: "
            f"{error}"
        )

        complete = False

    return packages, complete


# ============================================================
# Parse pyproject.toml
# ============================================================

def parse_pyproject(file_path):

    packages = set()

    complete = True

    try:

        with open(file_path, "rb") as f:
            data = tomllib.load(f)

        project = data.get("project", {})

        # Validate project configuration
        if not isinstance(project, dict):

            print(
                "    [!] Invalid [project] configuration."
            )

            return packages, False

        # Check whether dependencies are declared
        if "dependencies" not in project:

            print(
                "    [!] No supported project.dependencies "
                "section found."
            )

            complete = False

        dependencies = project.get("dependencies", [])

        # Validate dependency list
        if not isinstance(dependencies, list):

            print(
                "    [!] Invalid dependency list in pyproject.toml."
            )

            return packages, False

        # Detect optional dependencies
        if "optional-dependencies" in project:

            print(
                "    [!] Optional dependencies are not fully "
                "supported yet."
            )

            complete = False

        # Detect dynamic dependencies
        dynamic = project.get("dynamic", [])

        if not isinstance(dynamic, list):

            print(
                "    [!] Invalid dynamic configuration."
            )

            complete = False

        elif "dependencies" in dynamic:

            print(
                "    [!] Dynamic dependencies detected."
            )

            complete = False

        # Parse dependency declarations
        for dependency in dependencies:

            if not isinstance(dependency, str):

                complete = False

                print(
                    "    [!] Invalid dependency entry "
                    "in pyproject.toml."
                )

                continue

            try:

                requirement = Requirement(dependency)

                package_name = canonicalize_name(
                    requirement.name
                )

                packages.add(package_name)

            except InvalidRequirement:

                complete = False

                print(
                    "    [!] Invalid or unsupported dependency "
                    "in pyproject.toml."
                )

    except (OSError, ValueError) as error:

        print(
            f"    [-] Cannot read {file_path.name}: "
            f"{error}"
        )

        complete = False

    return packages, complete


# ============================================================
# Load dependency declarations
# ============================================================

def load_dependencies(dependency_files):

    declared = set()

    complete = True

    # Parse requirements.txt
    if "requirements.txt" in dependency_files:

        packages, parsed = parse_requirements(
            dependency_files["requirements.txt"]
        )

        declared.update(packages)

        complete = complete and parsed

    # Parse pyproject.toml
    if "pyproject.toml" in dependency_files:

        packages, parsed = parse_pyproject(
            dependency_files["pyproject.toml"]
        )

        declared.update(packages)

        complete = complete and parsed

    return declared, complete


# ============================================================
# Resolve import names to distribution names
# ============================================================

def resolve_package_name(module):

    package_name = IMPORT_PACKAGE_MAP.get(
        module,
        module
    )

    return canonicalize_name(package_name)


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

        if package_name in declared:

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