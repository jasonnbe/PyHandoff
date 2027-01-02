"""Static portability checks. Never import or run the inspected code."""

import ast
import re
from pathlib import PureWindowsPath

from ..core.resolver import Resolver
from ..core.readers import pattern_input, MODE_READERS, DIRECTORY_READERS
from ..core.targets import ALL, UNIX, WINDOWS, UNIX_MODULES, WINDOWS_MODULES, Reachability
from .external import command_path
from .resources import get_resource_argument, RESOURCE_FUNCTIONS


PLATFORM_RULES = {
    "PH401": "Windows-only modules",
    "PH402": "Unix-only modules",
    "PH403": "Platform-specific commands",
    "PH404": "Implicit file encoding",
    "PH405": "Platform-specific executables",
    "PH406": "Incompatible filenames",
    "PH407": "Platform-specific system calls",
}

WINDOWS_COMMANDS = {
    "cls", "pause", "dir", "copy", "del", "ren", "xcopy", "robocopy",
    "ipconfig", "tasklist", "taskkill", "cmd", "powershell", "reg", "wmic",
}
UNIX_COMMANDS = {
    "ls", "rm", "cp", "mv", "chmod", "chown", "grep", "sed", "awk",
    "uname", "sudo", "clear", "bash", "sh",
}

SYSTEM_CALLS = {
    "Windows": {"os.startfile", "os.add_dll_directory"},
    "Unix": {
        "os.fork", "os.forkpty", "os.getuid", "os.geteuid", "os.getgid",
        "os.getegid", "os.setuid", "os.setgid", "os.chown", "os.chroot",
        "os.setsid", "os.killpg", "os.uname", "os.mkfifo",
    },
}

WINDOWS_SUFFIXES = {".exe", ".bat", ".cmd"}


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


COMMAND_PLATFORMS = {
    **{name: WINDOWS for name in WINDOWS_COMMANDS},
    **{name: UNIX for name in UNIX_COMMANDS},
    **{name: {"linux"} for name in ("xdg-open", "apt", "yum", "systemctl")},
    "open": {"macos"},
}
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


def incompatible_filename(text):
    if not text or "://" in text or text.startswith("data:"):
        return False
    path = PureWindowsPath(text)
    for part in path.parts:
        if part in (path.anchor, ".", ".."):
            continue
        if RESERVED.match(part) or part.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', part):
            return True
    return False


def implicit_encoding(node, function, resolver):
    if any(isinstance(arg, ast.Starred) for arg in node.args) or any(
            kw.arg is None for kw in node.keywords):
        return False
    kwargs = {kw.arg: kw.value for kw in node.keywords}

    def argument(index, key):
        return node.args[index] if len(node.args) > index else kwargs.get(key)

    if function in ("open", "io.open", "Path.open", "builtins.open", "aiofiles.open", "anyio.open_file"):
        offset = 0 if function == "Path.open" else 1
        mode = argument(offset, "mode")
        if mode is not None:
            value = resolver.resolve(mode)
            if not value or value.kind != "str" or "b" in value.text:
                return False
        encoding = argument(offset + 2, "encoding")
    elif function in {"gzip.open", "bz2.open", "lzma.open", "zstandard.open"}:
        mode = resolver.resolve(argument(1, "mode"))
        if not mode or "t" not in mode.text:
            return False
        encoding = kwargs.get("encoding") if function != "gzip.open" else argument(3, "encoding")
    elif function in ("Path.read_text", "Path.write_text"):
        encoding = argument(int(function == "Path.write_text"), "encoding")
    else:
        return False
    if encoding is None:
        return True
    if isinstance(encoding, ast.Constant):
        return encoding.value is None or encoding.value == ""
    value = resolver.resolve(encoding)
    if value is not None:
        return value.kind == "str" and not value.text
    return False


def inspect_platform(tree, file_path, local_modules=(), target="all", resolver=None, reach=None):
    resolver = resolver or Resolver(tree, file_path, target=target)
    reach = reach or Reachability(tree, resolver, target, local_modules)
    issues = []
    seen = set()

    def warn(rule, detail, affected, *, likely=False):
        platforms = context.systems & affected
        key = (rule, node.lineno, detail, tuple(sorted(platforms)))
        if platforms and key not in seen:
            seen.add(key)
            issues.append(dict(rule=rule, file=file_path, line=node.lineno, detail=detail,
                               platforms=sorted(platforms),
                               confidence="low" if context.uncertain or likely else "high"))

    def executable(text):
        if text and "://" not in text and "\n" not in text:
            if PureWindowsPath(text).suffix.lower() in WINDOWS_SUFFIXES:
                warn("PH405", f"{text} (Windows)", UNIX)

    for node, context in reach.nodes.items():
        if not context.systems or isinstance(node, (ast.Subscript, ast.If)):
            continue
        imported = resolver.resolve(resolver.import_argument(node))
        if isinstance(node, (ast.Import, ast.ImportFrom)) or (imported and imported.kind == "str"):
            if context.optional or (isinstance(node, ast.ImportFrom) and node.level):
                continue
            if imported:
                modules = [imported.text]
            else:
                modules = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            for module in modules:
                root = module.partition(".")[0]
                if root in local_modules:
                    continue
                if root in WINDOWS_MODULES:
                    warn("PH401", module, UNIX)
                elif root in UNIX_MODULES:
                    warn("PH402", module, WINDOWS)
            continue

        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            text = literal(node.value)
            if text and ("/" in text or "\\" in text or not any(c.isspace() for c in text)):
                executable(text)
            continue

        function = resolver.function_name(node)
        for label, calls in SYSTEM_CALLS.items():
            if function in calls:
                warn("PH407", f"{function}() ({label})", UNIX if label == "Windows" else WINDOWS)

        path = None
        if function in {"pathlib.Path", "Path"}:
            path = resolver.resolve(node)
        elif function in DIRECTORY_READERS:
            path = resolver.resolve(node.args[0] if node.args else next(
                (kw.value for kw in node.keywords if kw.arg == DIRECTORY_READERS[function]), None))
        elif function in RESOURCE_FUNCTIONS or function == "os.startfile":
            path = resolver.resolve(get_resource_argument(node, function))
        elif isinstance(node.func, ast.Attribute):
            receiver = resolver.resolve(node.func.value)
            if receiver and receiver.kind == "path":
                function = f"Path.{node.func.attr}"
                path = receiver

        if implicit_encoding(node, function, resolver):
            warn("PH404", f"{function}(): no explicit text encoding", ALL, likely=True)
        if (path and not pattern_input(function, path.text)
                and not (function in RESOURCE_FUNCTIONS and function not in MODE_READERS and path.text.lstrip().startswith(("{", "[", "<")))
                and incompatible_filename(path.text)):
            warn("PH406", path.text, WINDOWS)
        if function in {"os.startfile", "pathlib.Path", "Path"} and node.args:
            executable(literal(node.args[0]))

        command = command_path(node, resolver)
        if command:
            executable(command)
            name = PureWindowsPath(command).name
            key = name.lower() if name.lower() in WINDOWS_COMMANDS else name
            supported = COMMAND_PLATFORMS.get(key)
            if supported:
                warn("PH403", name, ALL - supported, likely=True)
    return sorted(issues, key=lambda issue: issue["line"])
