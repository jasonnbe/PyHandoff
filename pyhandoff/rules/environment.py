import ast
import re
from pathlib import Path
from .dependencies import dependency_scope

from ..core.resolver import Resolver


# ============================================================
# PH201 - Undocumented environment variable
# PH202 - Missing environment template
# ============================================================

ENV_TEMPLATE_FILES = (
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
    ".env.defaults",
    "example.env",
    "sample.env",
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
    "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "PYCHARM_HOSTED",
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

SECRET_KEY_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|credential)"
)
SECRET_VALUE_PREFIX = re.compile(
    r"^(?:sk-[A-Za-z0-9_-]{10,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|-----BEGIN )"
)
PLACEHOLDER_VALUE = re.compile(
    r"(?i)^(?:<.*>|\$\{?[^}]*\}?|%[^%]+%|\{[^}]*\}|change[-_ ]?me|your[-_ ].*"
    r"|example.*|sample.*|placeholder|dummy|test.*|none|null|todo|xxx+|\*+|\.{3,}|-+|_+)$"
)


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
# Identify environment variables in reachable expressions.
# ============================================================

def has_default(node, resolver):
    if isinstance(node, ast.Call) and resolver.function_name(node) in {"os.getenv", "os.environ.get"}:
        _, node = extract_call_arguments(node)
    return get_requirement_type(node) == "OPTIONAL" or bool(resolver.resolve(node))


def inspect_environment(tree, file_path, reach=None, metrics=None):
    resolver = reach.resolver if reach else Resolver(tree, file_path)
    variables = []
    for node in reach.nodes if reach else ast.walk(tree):
        if reach and not reach.reachable(node):
            continue
        if isinstance(node, ast.Call):
            function = resolver.function_name(node)
            if function not in {"os.getenv", "os.environ.get"}:
                continue
            key, default = extract_call_arguments(node)
            requirement = get_requirement_type(default)
            if has_default(default, resolver) or (reach and node in reach.optional_env):
                requirement = "OPTIONAL"
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            if resolver.names.get(node.value) != "os.environ":
                continue
            function, key, requirement = "os.environ[]", node.slice, "REQUIRED"
        else:
            continue
        name = resolver.resolve(key)
        if metrics is not None and key and not name and not isinstance(key, ast.Constant):
            metrics["unknown_keys"] += 1
        if not name or name.kind != "str" or not name.text or name.text in SYSTEM_ENV_VARIABLES:
            continue
        if "=" in name.text or "\x00" in name.text:
            continue
        variables.append(dict(name=name.text, file=file_path, line=node.lineno,
                              function=function, requirement=requirement))
    return sorted(variables, key=lambda item: item["line"])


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

def find_template_secrets(file_path):
    findings = []
    try:
        with file_path.open("r", encoding="utf-8-sig") as stream:
            for number, raw in enumerate(stream, 1):
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                match = ENV_KEY_PATTERN.match(line)
                if not match:
                    continue
                key = match.group(1)
                value = line[match.end():].strip()
                if " #" in value:
                    value = value.split(" #", 1)[0].strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                    value = value[1:-1].strip()
                if not value or PLACEHOLDER_VALUE.match(value):
                    continue
                if SECRET_VALUE_PREFIX.match(value) or (
                    SECRET_KEY_PATTERN.search(key) and len(value) >= 16 and not any(c.isspace() for c in value)
                ):
                    findings.append((key, number))
    except (OSError, UnicodeError):
        return None
    return findings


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
            **{k: item[k] for k in ("cell", "cell_line") if k in item},
        })

    return grouped


# ============================================================
# Main environment declaration inspection
# ============================================================

def check_environment(project_path, variables, single_file=False, roles=None):

    templates = find_environment_templates(
        project_path
    )

    primary, secondary = [], []
    for item in variables:
        path = item["file"]
        role = roles[path.as_posix()] if roles else dependency_scope(path)
        (primary if single_file or role == "core" else secondary).append(item)
    grouped = group_environment_variables(primary)
    auxiliary = group_environment_variables(secondary)

    report = {
        "templates": templates,
        "variables": grouped,
        "auxiliary": auxiliary,
        "declared": set(),
        "issues": [],
        "complete": True,
    }

    for template in templates:

        declared, complete = parse_environment_template(template)
        report["declared"].update(declared)

        if not complete:
            report["complete"] = False

        secrets = find_template_secrets(template)
        if secrets is None:
            report["unreadable_templates"] = report.get("unreadable_templates", 0) + 1
            continue
        for key, number in secrets:
            report["issues"].append({
                "rule": "PH204",
                "file": Path(template.name),
                "line": number,
                "detail": key,
                "severity": "warning",
                "references": [],
            })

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
            **{k: first_reference[k] for k in ("cell", "cell_line") if k in first_reference},
            "severity": "warning",
            "references": references,
        })

    return report
