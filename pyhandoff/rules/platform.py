"""Static portability checks. Never import or run the inspected code."""

import ast
import re
from pathlib import PureWindowsPath


PLATFORM_RULES = {
    "PH401": "Windows-only modules",
    "PH402": "Unix-only modules",
    "PH403": "Platform-specific commands",
    "PH405": "Platform-specific executables",
    "PH407": "Platform-specific system calls",
}

WINDOWS_MODULES = {
    "winreg", "msvcrt", "winsound", "_winapi", "nt", "win32api",
    "win32com", "win32con", "win32gui", "win32process", "pythoncom",
}
UNIX_MODULES = {
    "fcntl", "grp", "pwd", "termios", "tty", "pty", "posix", "resource",
    "syslog", "spwd", "nis", "crypt", "readline",
}

WINDOWS_COMMANDS = {
    "cls", "dir", "copy", "del", "ren", "xcopy", "robocopy",
    "ipconfig", "tasklist", "taskkill", "cmd", "powershell", "reg", "wmic",
}
UNIX_COMMANDS = {
    "ls", "rm", "cp", "mv", "chmod", "chown", "grep", "sed", "awk",
    "uname", "sudo", "clear", "bash", "sh", "systemctl", "apt", "yum",
}

SYSTEM_CALLS = {
    "Windows": {"os.startfile", "os.add_dll_directory"},
    "Unix": {
        "os.fork", "os.forkpty", "os.getuid", "os.geteuid", "os.getgid",
        "os.getegid", "os.setuid", "os.setgid", "os.chown", "os.chroot",
        "os.setsid", "os.killpg", "os.uname", "os.mkfifo",
    },
}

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
WINDOWS_SUFFIXES = {".exe", ".bat", ".cmd"}


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


class PlatformVisitor(ast.NodeVisitor):
    def __init__(self, file_path, local_modules):
        self.file_path = file_path
        self.local_modules = local_modules
        self.aliases = {}
        self.issues = []

    def warn(self, node, rule, detail):
        self.issues.append({
            "rule": rule,
            "file": self.file_path,
            "line": node.lineno,
            "detail": detail,
        })

    def check_module(self, node, module):
        root = module.partition(".")[0]
        if root in self.local_modules:
            return
        if root in WINDOWS_MODULES:
            self.warn(node, "PH401", module)
        elif root in UNIX_MODULES:
            self.warn(node, "PH402", module)

    def visit_Import(self, node):
        for alias in node.names:
            self.check_module(alias, alias.name)
            root = alias.name.partition(".")[0]
            self.aliases[alias.asname or root] = alias.name if alias.asname else root

    def visit_ImportFrom(self, node):
        if not node.level:
            self.check_module(node, node.module)
        for alias in node.names:
            self.aliases[alias.asname or alias.name] = (
                None if node.level else f"{node.module}.{alias.name}"
            )

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.aliases.pop(node.id, None)

    def visit_FunctionDef(self, node):
        self.aliases.pop(node.name, None)
        outer = self.aliases
        self.aliases = outer.copy()
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.aliases.pop(arg.arg, None)
        self.generic_visit(node)
        self.aliases = outer

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        outer = self.aliases
        self.aliases = outer.copy()
        self.generic_visit(node)
        self.aliases = outer
        outer.pop(node.name, None)

    def function_name(self, func):
        if isinstance(func, ast.Name):
            return self.aliases.get(func.id)
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            module = self.aliases.get(func.value.id)
            if module:
                return f"{module}.{func.attr}"
        return None

    def check_executable(self, node, value):
        if not value or "://" in value or "\n" in value:
            return
        path = PureWindowsPath(value)
        if path.suffix.lower() in WINDOWS_SUFFIXES:
            self.warn(node, "PH405", f"{value} (Windows)")

    def visit_Assign(self, node):
        value = literal(node.value)
        # Without an execution context, avoid treating prose as a bare filename.
        if value and ("/" in value or "\\" in value or not any(c.isspace() for c in value)):
            self.check_executable(node.value, value)
        self.generic_visit(node)

    visit_AnnAssign = visit_Assign

    def check_command(self, arg):
        if isinstance(arg, (ast.List, ast.Tuple)):
            if not arg.elts:
                return
            arg = arg.elts[0]
            program = literal(arg)
        else:
            match = COMMAND_HEAD.match(literal(arg) or "")
            program = match.group(1).strip().strip("\"'") if match else None
        if not program:
            return

        self.check_executable(arg, program)
        name = PureWindowsPath(program).name
        if name.lower() in WINDOWS_COMMANDS:
            self.warn(arg, "PH403", f"{name} (Windows)")
        elif name in UNIX_COMMANDS:
            self.warn(arg, "PH403", f"{name} (Unix)")

    def visit_Call(self, node):
        function = self.function_name(node.func)
        for platform, calls in SYSTEM_CALLS.items():
            if function in calls:
                self.warn(node, "PH407", f"{function}() ({platform})")

        if function in COMMAND_CALLS:
            keywords = {kw.arg: kw.value for kw in node.keywords}
            arg = node.args[0] if node.args else keywords.get(COMMAND_CALLS[function])
            self.check_command(arg)
            executable = keywords.get("executable")
            self.check_executable(executable, literal(executable))
        elif function in {"os.startfile", "pathlib.Path", "shutil.which"} and node.args:
            self.check_executable(node.args[0], literal(node.args[0]))
        self.generic_visit(node)


def inspect_platform(tree, file_path, local_modules=()):
    visitor = PlatformVisitor(file_path, local_modules)
    visitor.visit(tree)
    return sorted(visitor.issues, key=lambda item: item["line"])
