import ast
import re


# ============================================================
# PH201 - Undocumented environment variable
# PH202 - Missing environment template
# ============================================================

ENV_TEMPLATE_FILES = (
    ".env.example",
    ".env.sample",
    ".env.template",
)


# ============================================================
# Common system environment variables
# ============================================================

SYSTEM_ENV_VARIABLES = {
    "PATH",
    "HOME",
    "USER",
    "USERNAME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "TEMP",
    "TMP",
    "TMPDIR",
    "SYSTEMROOT",
    "COMSPEC",
    "SHELL",
    "LANG",
    "PWD",
    "VIRTUAL_ENV",
    "PYTHONPATH",
    "PROGRAMFILES",
    "PROGRAMDATA",
    "WINDIR",
    "COMPUTERNAME",
    "HOSTNAME",
}


# ============================================================
# Environment template key pattern
# ============================================================

ENV_KEY_PATTERN = re.compile(
    r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*="
)


# ============================================================
# Collect os module import aliases
# ============================================================

def collect_os_aliases(tree, reach=None):

    os_aliases = set()
    getenv_aliases = set()
    environ_aliases = set()

    for node in ast.walk(tree):
        if reach and not reach.reachable(node):
            continue

        # import os
        # import os as system
        if isinstance(node, ast.Import):

            for alias in node.names:

                if alias.name == "os":

                    os_aliases.add(
                        alias.asname or "os"
                    )

        # from os import getenv
        # from os import environ
        elif isinstance(node, ast.ImportFrom):

            if node.module != "os" or node.level != 0:
                continue

            for alias in node.names:

                if alias.name == "getenv":

                    getenv_aliases.add(
                        alias.asname or "getenv"
                    )

                elif alias.name == "environ":

                    environ_aliases.add(
                        alias.asname or "environ"
                    )

    return {
        "os": os_aliases,
        "getenv": getenv_aliases,
        "environ": environ_aliases,
    }


# ============================================================
# Identify os.environ expressions
# ============================================================

def is_environ_node(node, aliases):

    # from os import environ
    # environ["API_KEY"]
    if isinstance(node, ast.Name):

        return node.id in aliases["environ"]

    # os.environ
    if isinstance(node, ast.Attribute):

        if node.attr != "environ":
            return False

        return (
            isinstance(node.value, ast.Name)
            and node.value.id in aliases["os"]
        )

    return False


# ============================================================
# Identify environment access functions
# ============================================================

def get_environment_function(node, aliases):

    # getenv("API_KEY")
    if isinstance(node, ast.Name):

        if node.id in aliases["getenv"]:
            return "os.getenv"

    if isinstance(node, ast.Attribute):

        # os.getenv("API_KEY")
        if node.attr == "getenv":

            if (
                isinstance(node.value, ast.Name)
                and node.value.id in aliases["os"]
            ):
                return "os.getenv"

        # os.environ.get("API_KEY")
        if node.attr == "get":

            if is_environ_node(node.value, aliases):
                return "os.environ.get"

    return None


# ============================================================
# Extract literal environment variable name
# ============================================================

def extract_variable_name(node):

    if not isinstance(node, ast.Constant):
        return None

    if not isinstance(node.value, str):
        return None

    name = node.value

    if not name:
        return None

    if "\x00" in name or "=" in name:
        return None

    return name


# ============================================================
# Ignore common operating system variables
# ============================================================

def is_system_variable(name):

    return name in SYSTEM_ENV_VARIABLES


# ============================================================
# Extract function arguments
# ============================================================

def extract_call_arguments(node):

    key_node = None
    default_node = None

    if node.args:
        key_node = node.args[0]

    if len(node.args) >= 2:
        default_node = node.args[1]

    for keyword in node.keywords:

        if keyword.arg == "key":
            key_node = keyword.value

        elif keyword.arg == "default":
            default_node = keyword.value

    return key_node, default_node


# ============================================================
# Detect variable requirement type
# ============================================================

def get_requirement_type(default_node):

    if default_node is None:
        return "UNKNOWN"

    if isinstance(default_node, ast.Constant):

        if default_node.value is None:
            return "UNKNOWN"

        return "OPTIONAL"

    return "UNKNOWN"


# ============================================================
# Inspect environment function calls
# ============================================================

def inspect_environment_call(
    node,
    aliases,
    file_path
):

    function_name = get_environment_function(
        node.func,
        aliases
    )

    if function_name is None:
        return None

    key_node, default_node = extract_call_arguments(node)

    variable_name = extract_variable_name(key_node)

    if variable_name is None:
        return None

    if is_system_variable(variable_name):
        return None

    requirement = get_requirement_type(
        default_node
    )

    return {
        "name": variable_name,
        "file": file_path,
        "line": node.lineno,
        "function": function_name,
        "requirement": requirement,
    }


# ============================================================
# Inspect os.environ["VARIABLE"]
# ============================================================

def inspect_environment_subscript(
    node,
    aliases,
    file_path
):

    # Ignore assignments and deletions
    if not isinstance(node.ctx, ast.Load):
        return None

    if not is_environ_node(node.value, aliases):
        return None

    variable_name = extract_variable_name(
        node.slice
    )

    if variable_name is None:
        return None

    if is_system_variable(variable_name):
        return None

    return {
        "name": variable_name,
        "file": file_path,
        "line": node.lineno,
        "function": "os.environ[]",
        "requirement": "REQUIRED",
    }


# ============================================================
# Inspect environment usage in a Python file
# ============================================================

def inspect_environment(tree, file_path, reach=None):

    variables = []

    aliases = collect_os_aliases(tree, reach)

    for node in ast.walk(tree):
        if reach and not reach.reachable(node):
            continue

        result = None

        if isinstance(node, ast.Call):

            result = inspect_environment_call(
                node,
                aliases,
                file_path
            )

        elif isinstance(node, ast.Subscript):

            result = inspect_environment_subscript(
                node,
                aliases,
                file_path
            )

        if result:
            variables.append(result)

    return sorted(
        variables,
        key=lambda item: item["line"]
    )


# ============================================================
# Find environment template files
# ============================================================

def find_environment_templates(project_path):

    templates = []

    for file_name in ENV_TEMPLATE_FILES:

        file_path = project_path / file_name

        if file_path.is_file() and not file_path.is_symlink():

            templates.append(file_path)

    return templates


# ============================================================
# Parse environment template keys
# ============================================================

def parse_environment_template(file_path):

    variables = set()

    complete = True

    try:

        with file_path.open(
            "r",
            encoding="utf-8-sig"
        ) as f:

            for line in f:

                line = line.strip()

                if not line:
                    continue

                if line.startswith("#"):
                    continue

                match = ENV_KEY_PATTERN.match(line)

                if match:

                    variables.add(
                        match.group(1)
                    )

                else:

                    complete = False

    except (OSError, UnicodeError):

        complete = False

    return variables, complete


# ============================================================
# Group environment variable references
# ============================================================

def group_environment_variables(variables):

    grouped = {}

    priority = {
        "OPTIONAL": 0,
        "UNKNOWN": 1,
        "REQUIRED": 2,
    }

    for item in variables:

        name = item["name"]

        if name not in grouped:

            grouped[name] = {
                "name": name,
                "requirement": item["requirement"],
                "references": [],
            }

        current = grouped[name]

        # Keep the highest requirement level
        if (
            priority[item["requirement"]]
            > priority[current["requirement"]]
        ):
            current["requirement"] = item["requirement"]

        current["references"].append({
            "file": item["file"],
            "line": item["line"],
            "function": item["function"],
            "requirement": item["requirement"],
        })

    return grouped


# ============================================================
# Main environment declaration inspection
# ============================================================

def check_environment(project_path, variables):

    templates = find_environment_templates(
        project_path
    )

    grouped = group_environment_variables(
        variables
    )

    report = {
        "templates": templates,
        "variables": grouped,
        "declared": set(),
        "issues": [],
        "complete": True,
    }

    # No environment variables detected
    if not grouped:
        return report

    # Variables that may require configuration
    candidates = {
        name: item
        for name, item in grouped.items()
        if item["requirement"] != "OPTIONAL"
    }

    # PH202 - Missing environment template
    if not templates:

        if candidates:

            report["issues"].append({
                "rule": "PH202",
                "variable_count": len(candidates),
                "file": None,
                "line": None,
                "detail": (
                    "Missing environment template "
                    f"({len(candidates)} variables)"
                ),
                "severity": "warning",
                "references": [],
            })

        return report

    # Load environment template variable names
    for template in templates:

        declared, complete = parse_environment_template(
            template
        )

        report["declared"].update(declared)

        if not complete:
            report["complete"] = False

    # PH201 - Undocumented variable
    for name, item in sorted(candidates.items()):

        if name in report["declared"]:
            continue

        if not report["complete"]:
            continue

        references = item["references"]

        first_reference = next(
            (
                ref
                for ref in references
                if ref["requirement"] == item["requirement"]
            ),
            references[0]
        )

        report["issues"].append({
            "rule": "PH201",
            "file": first_reference["file"],
            "line": first_reference["line"],
            "detail": name,
            "severity": "warning",
            "references": references,
        })

    return report
