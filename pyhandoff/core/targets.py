"""Reachability for three target systems. Unknown tests keep both branches."""

import ast
from dataclasses import dataclass
from .python_versions import FEATURES


SYSTEMS = {
    "windows": {"sys.platform": "win32", "os.name": "nt", "platform.system": "Windows"},
    "linux": {"sys.platform": "linux", "os.name": "posix", "platform.system": "Linux"},
    "macos": {"sys.platform": "darwin", "os.name": "posix", "platform.system": "Darwin"},
}
ALL = frozenset(SYSTEMS)
WINDOWS = frozenset({"windows"})
UNIX = ALL - WINDOWS


WINDOWS_MODULES = {
    "winreg", "msvcrt", "winsound", "_winapi", "nt", "win32api",
    "win32com", "win32con", "win32gui", "win32process", "pythoncom",
}
UNIX_MODULES = {
    "fcntl", "grp", "pwd", "termios", "tty", "pty", "posix", "resource",
    "syslog", "spwd", "nis", "crypt", "readline",
}


def operand(node, values, resolver):
    if isinstance(node, ast.Call) and not node.args and not node.keywords:
        if resolver.function_name(node) == "platform.system":
            return values["platform.system"]
    elif isinstance(node, (ast.Name, ast.Attribute)):
        name = resolver.names.get(node)
        if name in ("os.name", "sys.platform"):
            return values[name]
    value = resolver.resolve(node)
    if value and value.kind == "str" and not value.anchored:
        return value.text
    return None


def evaluate(node, values, resolver):
    if resolver.names.get(node) in {"typing.TYPE_CHECKING", "typing_extensions.TYPE_CHECKING"}:
        return False
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        result = evaluate(node.operand, values, resolver)
        return None if result is None else not result
    if isinstance(node, ast.BoolOp):
        results = [evaluate(part, values, resolver) for part in node.values]
        decisive = isinstance(node.op, ast.Or)
        if decisive in results:
            return decisive
        return None if None in results else not decisive
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "startswith" and len(node.args) == 1 and not node.keywords):
        text = operand(node.func.value, values, resolver)
        prefix = operand(node.args[0], values, resolver)
        if text is not None and prefix is not None:
            return text.startswith(prefix)
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        return None
    left = operand(node.left, values, resolver)
    right = node.comparators[0]
    op = node.ops[0]
    if left is None:
        return None
    if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
        options = [operand(item, values, resolver) for item in right.elts]
        if None not in options:
            return (left in options) == isinstance(op, ast.In)
    if isinstance(op, (ast.Eq, ast.NotEq)):
        text = operand(right, values, resolver)
        if text is not None:
            return (left == text) == isinstance(op, ast.Eq)
    return None


@dataclass(frozen=True)
class Context:
    systems: frozenset
    uncertain: bool = False
    optional: bool = False


class Reachability(ast.NodeVisitor):
    def __init__(self, tree, resolver, target="all", local_modules=()):
        self.local_modules = local_modules
        self.resolver = resolver
        self.root = Context(ALL if target == "all" else frozenset([target]))
        self.context = self.root
        self.nodes = {}
        self.syntax = (0, "", None)
        self.visit(tree)

    def visit(self, node):
        if isinstance(node, (ast.Name, ast.Constant, ast.expr_context, ast.operator, ast.cmpop)):
            return
        feature = FEATURES.get(type(node))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if getattr(node, "type_params", None):
                feature = (12, "type parameters")
            elif not isinstance(node, ast.ClassDef) and node.args.posonlyargs:
                feature = (8, "positional-only parameters")
        elif isinstance(node, ast.ImportFrom) and node.module == "__future__":
            if any(alias.name == "annotations" for alias in node.names):
                feature = (7, "future annotations")
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, ast.MatMult):
            feature = (5, "@")
        if feature and feature[0] > self.syntax[0]:
            self.syntax = (*feature, node.lineno)
        if isinstance(node, (ast.Call, ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign,
                             ast.Subscript, ast.If)):
            self.nodes[node] = self.context
        super().visit(node)

    def reachable(self, node):
        return bool(self.nodes.get(node, self.root).systems)

    def branch(self, nodes, context):
        previous = self.context
        self.context = context
        for child in nodes:
            self.visit(child)
        self.context = previous

    def visit_If(self, node):
        self.visit(node.test)
        states = {s: evaluate(node.test, SYSTEMS[s], self.resolver) for s in self.context.systems}
        for truth, body in ((True, node.body), (False, node.orelse)):
            possible = frozenset(s for s, state in states.items() if state is None or state == truth)
            uncertain = self.context.uncertain or None in states.values()
            self.branch(body if isinstance(body, list) else [body],
                        Context(possible, uncertain, self.context.optional))

    visit_IfExp = visit_If

    def visit_Try(self, node):
        def handles_import(handler):
            exceptions = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
            return any(isinstance(exc, ast.Name) and exc.id in {"ImportError", "ModuleNotFoundError"}
                       for exc in exceptions) and not any(isinstance(s, ast.Raise) for s in handler.body)

        compatible = any(handles_import(h) for h in node.handlers)
        ctx = self.context
        self.branch(node.body, Context(ctx.systems, ctx.uncertain, ctx.optional or compatible))
        # For a single platform import, its usual availability also constrains
        # the fallback and the try-else block. Leave compound tries uncertain.
        success = fallback = ctx.systems
        if compatible and len(node.body) == 1:
            statement = node.body[0]
            module = None
            if isinstance(statement, ast.Import) and len(statement.names) == 1:
                module = statement.names[0].name
            elif isinstance(statement, ast.ImportFrom) and not statement.level:
                module = statement.module
            if module and module not in self.local_modules:
                if module in WINDOWS_MODULES:
                    success, fallback = ctx.systems & WINDOWS, ctx.systems & UNIX
                elif module in UNIX_MODULES:
                    success, fallback = ctx.systems & UNIX, ctx.systems & WINDOWS
        for handler in node.handlers:
            systems = fallback if handles_import(handler) else ctx.systems
            self.branch([handler], Context(systems, True, ctx.optional))
        self.branch(node.orelse, Context(success, ctx.uncertain, ctx.optional))
        self.branch(node.finalbody, ctx)

    visit_TryStar = visit_Try

    def visit_FunctionDef(self, node):
        # An ImportError caught at definition time cannot protect a later call.
        ctx = self.context
        self.branch(node.body, Context(ctx.systems, ctx.uncertain))
        for item in node.decorator_list + [node.args]:
            self.visit(item)

    visit_AsyncFunctionDef = visit_FunctionDef
