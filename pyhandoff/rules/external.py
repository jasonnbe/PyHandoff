"""PH501: flag statically identifiable program dependencies, never run them."""

import ast
import re
from pathlib import PureWindowsPath

from ..core.targets import Reachability
from .paths import get_path_type

# Keyword for the command argument when no positional argument is supplied.
COMMAND_CALLS = {
    "os.system": "command",
    "os.popen": "cmd",
    "subprocess.run": "args",
    "subprocess.Popen": "args",
    "subprocess.call": "args",
    "subprocess.check_call": "args",
    "subprocess.check_output": "args",
    "subprocess.getoutput": "cmd",
    "subprocess.getstatusoutput": "cmd",
    "asyncio.create_subprocess_exec": "program",
    "asyncio.create_subprocess_shell": "cmd",
}

# Preserve Windows backslashes even when scanning on Unix.
COMMAND_HEAD = re.compile(r"""^\s*("[^"]+"|'[^']+'|[^\s;&|<>]+)""")



SHELL_BUILTINS = {
    "cd", "chdir", "cls", "copy", "del", "dir", "echo", "exit", "export",
    "if", "mkdir", "move", "pause", "pwd", "ren", "set", "source", "start",
    "type", "unset", "call", "test", "true", "false",
}


def command_path(node, resolver):
    name = resolver.function_name(node)
    if name not in COMMAND_CALLS and name != "shutil.which":
        return None
    keywords = {kw.arg: kw.value for kw in node.keywords}
    arg = node.args[0] if node.args else keywords.get(COMMAND_CALLS.get(name, "cmd"))
    command_line = name not in {"shutil.which", "asyncio.create_subprocess_exec"}
    override = keywords.get("executable")
    if override and not (isinstance(override, ast.Constant) and override.value is None):
        arg = override
        command_line = False
    elif arg in resolver.argument_heads:
        arg = resolver.argument_heads[arg]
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
    if (not text or text.startswith(("-", "$", "%", "~")) or "://" in text
            or any(c in text for c in "\r\n\0=")):
        return None
    return text


def program_name(text):
    program = PureWindowsPath(text).name
    if not program or program.lower() in SHELL_BUILTINS:
        return None
    if re.fullmatch(r"(python(w)?(\d+(\.\d+)?)?|py)(\.exe)?", program, re.I):
        return None
    return program


def inspect_external(tree, file_path, resolver, target="all", reach=None):
    reach = reach or Reachability(tree, resolver, target)
    issues = []
    for node, context in reach.nodes.items():
        if not isinstance(node, ast.Call) or not context.systems:
            continue
        text = command_path(node, resolver)
        if not text:
            continue
        program = program_name(text)
        confidence = "low" if context.uncertain or resolver.function_name(node) == "shutil.which" else "high"
        def add(rule, detail):
            issues.append(dict(rule=rule, file=file_path, line=node.lineno, detail=detail,
                               platforms=sorted(context.systems), confidence=confidence))
        if program:
            add("PH501", program)
        if get_path_type(text):
            add("PH507", text)
    return sorted(issues, key=lambda issue: issue["line"])
