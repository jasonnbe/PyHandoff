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

EXEC_CALLS = {f"os.{name}" for name in (
    "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
    "posix_spawn", "posix_spawnp",
)}
SPAWN_CALLS = {f"os.{name}" for name in (
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
)}
COMMAND_CALLS.update(dict.fromkeys(EXEC_CALLS | SPAWN_CALLS, "path"))
COMMAND_CALLS.update({"asyncio.subprocess.create_subprocess_exec": "program",
                      "asyncio.subprocess.create_subprocess_shell": "cmd"})

# Preserve Windows backslashes even when scanning on Unix.
COMMAND_HEAD = re.compile(r"""^\s*("[^"]+"|'[^']+'|[^\s;&|<>]+)""")



SHELL_BUILTINS = {
    "cd", "chdir", "cls", "copy", "del", "dir", "echo", "exit", "export",
    "if", "mkdir", "move", "pause", "pwd", "ren", "set", "source", "start",
    "type", "unset", "call", "test", "true", "false",
}


def command_path(node, resolver, dynamic=None, file_path=None):
    name = resolver.function_name(node)
    if name not in COMMAND_CALLS and name != "shutil.which":
        return None
    keywords = {kw.arg: kw.value for kw in node.keywords}
    offset = 1 if name in SPAWN_CALLS else 0
    arg = node.args[offset] if len(node.args) > offset else keywords.get(COMMAND_CALLS.get(name, "cmd"))
    if name in EXEC_CALLS or name in SPAWN_CALLS:
        arg = arg or keywords.get("file")
    command_line = (name not in EXEC_CALLS and name not in SPAWN_CALLS and name not in
                    {"shutil.which", "asyncio.create_subprocess_exec", "asyncio.subprocess.create_subprocess_exec"})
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
    if (isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute)
            and arg.func.attr == "split" and not arg.args and not arg.keywords):
        source = resolver.resolve(arg.func.value)
        if source and source.kind == "str" and source.text.strip():
            return command_token(source.text.split(None, 1)[0])
    value = resolver.resolve(arg) or resolver.programs.get(arg)
    if not value:
        # A complete first token is enough even when later arguments are unknown.
        prefix = resolver.prefixes.get(arg)
        match = COMMAND_HEAD.match(prefix.text) if command_line and prefix else None
        if match and prefix.text[match.end():][:1].isspace():
            return command_token(match.group(1).strip("\"'"))
        if dynamic is not None and arg and resolver.names.get(arg) != "sys.executable":
            choices = resolver.choices.get(arg)
            candidates = []
            if choices:
                for option in choices.values:
                    text = option.text
                    if command_line and option.kind != "path":
                        head = COMMAND_HEAD.match(text)
                        text = head.group(1).strip("\"'") if head else ""
                    if option.kind != "number" and command_token(text):
                        candidates.append({"program": PureWindowsPath(text).name})
            dynamic.append(dict(file=file_path, line=node.lineno, function=name,
                                reason="DYNAMIC_COMMAND", candidates=candidates))
        return None
    if value.kind == "number":
        return None
    text = value.text
    if command_line and value.kind != "path":
        match = COMMAND_HEAD.match(text)
        if not match:
            return None
        text = match.group(1).strip("\"'")
    return command_token(text)


def command_token(text):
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


def inspect_external(tree, file_path, resolver, target="all", reach=None, dynamic=None, metrics=None):
    reach = reach or Reachability(tree, resolver, target)
    issues = []
    for node, context in reach.nodes.items():
        if not isinstance(node, ast.Call) or not context.systems:
            continue
        if metrics is not None and (resolver.function_name(node) in COMMAND_CALLS
                                    or resolver.function_name(node) == "shutil.which"):
            metrics["commands"] += 1
        text = command_path(node, resolver, dynamic, file_path)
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
