import ast
import os
import stat

from pathlib import Path, PureWindowsPath

from ..core.readers import READERS, MODE_READERS
from ..core.resolver import Resolver
from ..core.targets import SYSTEMS, evaluate
from .paths import get_path_type


# ============================================================
# PH004 - Missing referenced resources
# ============================================================

RULE_ID = "PH004"


# ============================================================
# Supported resource reading functions
# ============================================================

RESOURCE_FUNCTIONS = READERS.keys()


# Supported resource keyword arguments
# ============================================================

RESOURCE_KEYWORDS = {
    "file",
    "filename",
    "filepath",
    "filepath_or_buffer",
    "path",
    "path_or_buf",
    "fp",
}


# ============================================================
# Determine whether open() requires an existing file
# ============================================================

def requires_existing_file(node, resolver, position=1):
    mode_node = node.args[position] if len(node.args) > position else None
    for keyword in node.keywords:
        if keyword.arg is None:
            return None
        if keyword.arg == "mode":
            mode_node = keyword.value
    if mode_node is None:
        return True
    mode = resolver.resolve(mode_node)
    if not mode or mode.kind != "str":
        return None
    if mode.text.startswith(("w", "a", "x")):
        return False
    return True if "r" in mode.text else None


# Extract resource argument
# ============================================================

def get_resource_argument(node, function=None):

    # Positional argument
    if node.args:
        return node.args[0]

    # Keyword argument
    for keyword in node.keywords:

        if keyword.arg in READERS.get(function, RESOURCE_KEYWORDS):
            return keyword.value

    return None


# ============================================================
# Determine whether the value is a resource candidate
# ============================================================

def is_resource_candidate(value):

    if not isinstance(value, str):
        return False

    if not value.strip():
        return False

    # Ignore null bytes and multiline strings
    if any(char in value for char in ("\x00", "\n", "\r")):
        return False

    # Ignore URLs and remote resources
    if "://" in value:
        return False

    # Ignore data URLs
    if value.lower().startswith("data:"):
        return False

    # Absolute paths are handled by PH001
    if get_path_type(value) is not None:
        return False

    return True


# ============================================================
# Check whether a project-local file exists
# ============================================================

def local_status(project_path, base_path, resource):
    """Return status and a stable reason code without reading file contents."""
    try:
        windows = PureWindowsPath(resource)
        if windows.drive or windows.root or (os.name != "nt" and "\\" in resource):
            return "UNVERIFIED", "PATH_FORMAT"
        if resource.startswith(("~", "$", "%")):
            return "UNVERIFIED", "EXPANSION"
        if os.name == "nt":
            reserved = os.path.isreserved(resource) if hasattr(os.path, "isreserved") else windows.is_reserved()
            if ":" in resource or reserved:
                return "UNVERIFIED", "PATH_FORMAT"

        root = project_path.resolve()
        resolved = (base_path / resource).resolve(strict=False)
        if not resolved.is_relative_to(root):
            return "UNVERIFIED", "OUTSIDE_PROJECT"
        if stat.S_ISREG(resolved.stat().st_mode):
            return "FOUND", None
        return "UNVERIFIED", "NOT_REGULAR_FILE"
    except (FileNotFoundError, NotADirectoryError):
        return "MISSING", None
    except (OSError, ValueError, RuntimeError):
        return "UNVERIFIED", "FILESYSTEM_ERROR"


def resource_status(project_path, file_path, resource, fixed_base):
    status, reason = local_status(project_path, project_path, resource)
    if fixed_base or status != "MISSING" or file_path.parent == Path("."):
        return status, reason
    status, reason = local_status(project_path, project_path / file_path.parent, resource)
    return ("CWD_RISK" if status == "FOUND" else status), reason


def inspect_resource_call(node, project_path, file_path, resolver, cwd, dynamic=None):
    function_name = resolver.function_name(node)
    mode_position = None
    if function_name in RESOURCE_FUNCTIONS:
        argument = get_resource_argument(node, function_name)
        if function_name in MODE_READERS:
            mode_position = 1
        elif function_name in {"numpy.memmap", "np.memmap"}:
            mode_position = 2
    elif isinstance(node.func, ast.Attribute) and node.func.attr in {
        "open", "read_text", "read_bytes"
    }:
        argument = node.func.value
        options = resolver.choices.get(argument)
        known_path = argument in resolver.path_nodes or (
            options and all(v.kind == "path" for v in options.values)
        )
        if not known_path:
            return None
        function_name = f"Path.{node.func.attr}"
        if node.func.attr == "open":
            mode_position = 0
    else:
        return None

    if argument is None:
        return None
    reading = True
    if mode_position is not None:
        reading = requires_existing_file(node, resolver, mode_position)
        if reading is False:
            return None

    def check(value):
        return check_value(value, argument, function_name, reading, project_path, file_path, cwd)

    value = resolver.resolve(argument)
    if value:
        return check(value)
    if dynamic is None or isinstance(argument, (ast.Constant, ast.Dict, ast.List, ast.Tuple)):
        return None
    options = resolver.choices.get(argument)
    candidates = []
    if options:
        for option in options.values:
            result = check(option)
            if result:
                candidates.append({k: result[k] for k in ("resource", "status", "reason", "origins")})
        if not candidates:
            return None
    dynamic.append(dict(file=file_path, line=argument.lineno, function=function_name,
                        reason=options.reason if options else "DYNAMIC_PATH", candidates=candidates))


def check_value(value, argument, function_name, reading, project_path, file_path, cwd):
    if value.kind == "number" or not is_resource_candidate(value.text):
        return None

    # Several readers also accept inline data, templates, patterns or URLs.
    text = value.text.strip()
    if function_name in RESOURCE_FUNCTIONS and function_name not in MODE_READERS:
        if text.startswith(("{", "[", "<", "data:", "http:", "https:")):
            return None
        if function_name.startswith(("polars.", "pl.", "pandas.", "pd.", "pyarrow.")):
            if any(c in text for c in "*?[]"):
                return None
        if function_name == "PIL.ImageFont.truetype" and "/" not in text and "\\" not in text:
            return None
    resource = value.text
    directory, reason, changed_at = cwd if not value.anchored else (None, None, None)
    if directory is not None and not PureWindowsPath(resource).anchor:
        resource = (directory / resource).as_posix()
    if reading is None:
        reason = "UNKNOWN_MODE"
    if reason:
        status = "UNVERIFIED"
    else:
        status, reason = resource_status(
            project_path, file_path, resource, value.anchored or changed_at is not None
        )

    rule = {"MISSING": RULE_ID, "CWD_RISK": "PH003"}.get(status)
    if reason == "OUTSIDE_PROJECT":
        rule = "PH008"
    return {
        "rule": rule,
        "file": file_path,
        "line": argument.lineno,
        "resource": resource,
        "origins": value.origins,
        "anchored": value.anchored,
        "function": function_name,
        "status": status,
        "reason": reason,
        "chdir_line": changed_at,
        "severity": "warning" if rule else "info",
    }


class ResourceVisitor(ast.NodeVisitor):
    """Track a project-relative working directory within each execution scope."""

    def __init__(self, project_path, file_path, resolver, reach, dynamic):
        self.dynamic = dynamic
        self.root = project_path
        self.file = file_path
        self.resolver = resolver
        self.reach = reach
        self.resources = []
        # None for the initial base preserves the source-directory fallback.
        self.cwd = (None, None, None)

    def change_directory(self, node):
        arg = get_resource_argument(node)
        value = self.resolver.resolve(arg)
        if not value or value.kind == "number" or not value.text:
            return None, "DYNAMIC_CWD", node.lineno
        text = value.text
        base, reason, _ = self.cwd
        if value.anchored:
            base = Path(".")
        elif get_path_type(text):
            if not Path(text).is_absolute() or text.startswith(("//", "\\\\")):
                return None, "EXTERNAL_CWD", node.lineno
            try:
                text = str(Path(text).relative_to(self.root))
            except ValueError:
                return None, "EXTERNAL_CWD", node.lineno
            base = Path(".")
        elif reason:
            return None, reason, node.lineno
        elif PureWindowsPath(text).anchor or (os.name != "nt" and "\\" in text):
            return None, "PATH_FORMAT", node.lineno
        try:
            root = self.root.resolve()
            directory = (root / (base or ".") / text).resolve(strict=False)
            if not directory.is_relative_to(root):
                return None, "EXTERNAL_CWD", node.lineno
            if not directory.is_dir():
                return None, "INVALID_CWD", node.lineno
            return directory.relative_to(root), None, node.lineno
        except (OSError, RuntimeError, ValueError):
            return None, "FILESYSTEM_ERROR", node.lineno

    def visit_Call(self, node):
        if self.reach and not self.reach.reachable(node):
            return
        self.generic_visit(node)
        if self.resolver.function_name(node) == "os.chdir":
            self.cwd = self.change_directory(node)
            return
        if self.dynamic is not None and node in self.resolver.invocations:
            self.inspect_wrapper(node)
        result = inspect_resource_call(node, self.root, self.file, self.resolver, self.cwd, self.dynamic)
        if result:
            self.resources.append(result)

    def inspect_wrapper(self, call):
        returned, scope = self.resolver.invocations[call]
        while returned in scope.invocations:
            returned, scope = scope.invocations[returned]
        pending = []
        result = inspect_resource_call(returned, self.root, scope.file, scope, self.cwd, pending)
        if result:
            candidates = [{k: result[k] for k in ("resource", "status", "reason", "origins")}]
            reader = result["function"]
        elif pending and pending[0]["candidates"]:
            candidates = pending[0]["candidates"]
            reader = pending[0]["function"]
        else:
            return
        self.dynamic.append(dict(file=self.file, line=call.lineno, function=reader,
                                 definition=scope.file, definition_line=(result or pending[0])["line"],
                                 reason="CALL_ARGUMENT", candidates=candidates))

    def visit_FunctionDef(self, node):
        outer = self.cwd
        self.generic_visit(node)
        self.cwd = outer

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def block(self, body, initial):
        self.cwd = initial
        for statement in body:
            self.visit(statement)
        return self.cwd

    def merge(self, states, line):
        if all(state[:2] == states[0][:2] for state in states):
            self.cwd = states[0]
        else:
            self.cwd = (None, "CONDITIONAL_CWD", line)

    def visit_If(self, node):
        self.visit(node.test)
        initial = self.cwd
        targets = self.reach.nodes.get(node, self.reach.root).systems if self.reach else SYSTEMS
        results = {evaluate(node.test, SYSTEMS[t], self.resolver) for t in targets}
        branches = []
        for condition, body in ((True, node.body), (False, node.orelse)):
            if condition in results or None in results:
                branches.append(self.block(body, initial))
        if branches:
            self.merge(branches, node.lineno)

    def visit_Try(self, node):
        initial = self.cwd
        normal = self.block(node.body + node.orelse, initial)
        self.merge([initial, normal], node.lineno)
        partial = self.cwd
        alternatives = [self.block(h.body, partial) for h in node.handlers]
        self.merge([normal, *alternatives], node.lineno)
        self.block(node.finalbody, self.cwd)

    visit_TryStar = visit_Try

    def visit_For(self, node):
        initial = self.cwd
        self.generic_visit(node)
        self.merge([initial, self.cwd], node.lineno)

    visit_AsyncFor = visit_For
    visit_While = visit_For


def inspect_resources(tree, project_path, file_path, resolver=None, reach=None, dynamic=None):
    resolver = resolver or Resolver(tree, file_path)
    visitor = ResourceVisitor(project_path, file_path, resolver, reach, dynamic)
    if reach and not any(resolver.function_name(n) == "os.chdir" for n in reach.nodes):
        # Without cwd transitions, each call can be checked directly in the shared index.
        for node, context in reach.nodes.items():
            if not isinstance(node, ast.Call) or not context.systems:
                continue
            if dynamic is not None and node in resolver.invocations:
                visitor.inspect_wrapper(node)
            result = inspect_resource_call(node, project_path, file_path, resolver, visitor.cwd, dynamic)
            if result:
                visitor.resources.append(result)
    else:
        visitor.visit(tree)
    return sorted(visitor.resources, key=lambda item: item["line"])

def check_spelling(root, resources):
    """Compare the spelling of each path component even on case-insensitive hosts."""
    directories = {}
    for item in resources:
        if item["status"] not in {"FOUND", "MISSING", "CWD_RISK"}:
            continue
        base = item["file"].parent if item["status"] == "CWD_RISK" else Path(".")
        requested = Path(os.path.normpath(base / item["resource"]))
        item["local_path"] = requested.as_posix()
        if requested.anchor or ".." in requested.parts:
            continue
        current = root
        try:
            for part in requested.parts:
                if current not in directories:
                    names = {}
                    for name in os.listdir(current):
                        names.setdefault(name.casefold(), []).append(name)
                    directories[current] = names
                matches = directories[current].get(part.casefold(), ())
                if part not in matches and len(matches) != 1:
                    break
                current /= part if part in matches else matches[0]
                if not current.resolve().is_relative_to(root):
                    break
            else:
                actual = current.relative_to(root).as_posix()
                if actual != requested.as_posix() and current.is_file():
                    item.update(rule="PH009", local_path=actual, severity="warning")
                    if item["status"] == "MISSING":
                        item["status"] = "CASE_MISMATCH"
        except (OSError, RuntimeError, ValueError):
            continue


def impact_references(root, query, resources, dynamic):
    def key(name):
        return os.path.normcase(os.path.normpath(root / name))

    wanted = key(query)
    hits = []
    for record in [*resources, *dynamic]:
        options = record.get("candidates", [record])
        for option in options:
            if "resource" not in option:
                continue
            if wanted not in {key(option["resource"]), key(option.get("local_path", option["resource"]))}:
                continue
            hits.append(dict(file=record["file"], line=record["line"], function=record["function"],
                             possible="candidates" in record or option["status"] == "UNVERIFIED",
                             origins=option.get("origins", ())))
            break
    return dict(resource=query, references=hits)
