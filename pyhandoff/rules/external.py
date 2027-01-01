"""PH501: flag statically identifiable program dependencies, never run them."""

import ast
import re
from pathlib import PureWindowsPath

from .platform import COMMAND_CALLS, COMMAND_HEAD


SHELL_BUILTINS = {
    "cd", "chdir", "cls", "copy", "del", "dir", "echo", "exit", "export",
    "if", "mkdir", "move", "pause", "pwd", "ren", "set", "source", "start",
    "type", "unset", "call", "test", "true", "false",
}


def program_name(node, resolver):
    name = resolver.function_name(node)
    if name not in COMMAND_CALLS and name != "shutil.which":
        return None
    keywords = {kw.arg: kw.value for kw in node.keywords}
    arg = node.args[0] if node.args else keywords.get(COMMAND_CALLS.get(name, "cmd"))
    command_line = name not in {"shutil.which", "asyncio.create_subprocess_exec"}
    if "executable" in keywords:
        arg = keywords["executable"]
        command_line = False
    elif isinstance(arg, (ast.List, ast.Tuple)):
        arg = arg.elts[0] if arg.elts else None
        command_line = False
    value = resolver.resolve(arg)
    if not value or value.kind == "number":
        return None
    text = value.text
    if command_line and value.kind != "path":
        match = COMMAND_HEAD.match(text)
        if not match:
            return None
        text = match.group(1).strip("\"'")
    if not text or text.startswith(("-", "$", "%", "~")) or any(c in text for c in "\r\n\0="):
        return None
    program = PureWindowsPath(text).name
    if not program or program.lower() in SHELL_BUILTINS:
        return None
    if re.fullmatch(r"(python(w)?(\d+(\.\d+)?)?|py)(\.exe)?", program, re.I):
        return None
    return program


def inspect_external(tree, file_path, resolver):
    issues = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            program = program_name(node, resolver)
            if program:
                issues.append(dict(rule="PH501", file=file_path, line=node.lineno, detail=program))
    return sorted(issues, key=lambda issue: issue["line"])
