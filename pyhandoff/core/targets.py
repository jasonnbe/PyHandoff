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


class SourceVisitor(ast.NodeVisitor):
    """Share dispatch per visitor class, without retaining visitor instances or ASTs."""
    def __init_subclass__(cls):
        cls.handlers = {}

    def visit(self, node):
        kind = type(node)
        handler = self.handlers.get(kind)
        if handler is None:
            cls = type(self)
            handler = self.handlers[kind] = getattr(cls, "visit_" + kind.__name__, cls.generic_visit)
        return handler(self, node)

    def generic_visit(self, node):
        visit = self.visit
        for field in node._fields:
            value = getattr(node, field, None)
            if isinstance(value, ast.AST):
                visit(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, ast.AST):
                        visit(item)


class Reachability(SourceVisitor):
    def __init__(self, tree, resolver, target="all", local_modules=()):
        self.local_modules = local_modules
        self.resolver = resolver
        self.root = Context(ALL if target == "all" else frozenset([target]))
        self.context = self.root
        self.nodes = {}
        self.optional_env = set()
        self.file_guards = {}
        self.written_before = {}
        self.active_files = frozenset()
        self.path_imports = set()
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
            if self.active_files and isinstance(node, ast.Call):
                self.file_guards[node] = self.active_files
        super().visit(node)

    def reachable(self, node):
        return bool(self.nodes.get(node, self.root).systems)

    def branch(self, nodes, context):
        previous = self.context
        self.context = context
        for child in nodes:
            self.visit(child)
        self.context = previous

    def visit_BoolOp(self, node):
        if isinstance(node.op, ast.Or):
            default = node.values[-1]
            if (self.resolver.resolve(default) or
                    isinstance(default, ast.Constant) and default.value is not None or
                    isinstance(default, ast.Call) and isinstance(default.func, ast.Attribute)
                    and default.func.attr in {"is_file", "exists", "is_dir"}):
                self.optional_env.update(node.values[:-1])
        self.generic_visit(node)

    def file_guard(self, test):
        if not isinstance(test, ast.Call):
            return None
        name = self.resolver.function_name(test)
        if name in {"os.path.exists", "os.path.isfile", "os.path.isdir"} and test.args:
            predicate = name.split(".")[-1]
            value = self.resolver.resolve(test.args[0])
        elif isinstance(test.func, ast.Attribute) and test.func.attr in {"exists", "is_file", "is_dir"}:
            predicate = test.func.attr
            value = self.resolver.resolve(test.func.value)
            if not value or value.kind != "path":
                return None
        else:
            return None
        directory = {"is_file": False, "isfile": False, "is_dir": True, "isdir": True}.get(predicate)
        return (value.text, value.anchored, directory) if value else None

    def visit_If(self, node):
        self.visit(node.test)
        negative = isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not)
        test = node.test.operand if negative else node.test
        guard = self.file_guard(test)
        missing_branch = node.body if negative else node.orelse
        if isinstance(node, ast.If) and any(isinstance(stmt, ast.Raise) for stmt in missing_branch):
            guard = None
        elif not negative and isinstance(test, ast.Call):
            self.optional_env.add(test)
        states = {s: evaluate(node.test, SYSTEMS[s], self.resolver) for s in self.context.systems}
        for truth, body in ((True, node.body), (False, node.orelse)):
            possible = frozenset(s for s, state in states.items() if state is None or state == truth)
            uncertain = self.context.uncertain or None in states.values()
            outer = self.active_files
            if guard and truth != negative:
                self.active_files = outer | {guard}
            self.branch(body if isinstance(body, list) else [body],
                        Context(possible, uncertain, self.context.optional))
            self.active_files = outer

    visit_IfExp = visit_If

    def visit_Try(self, node):
        def handles_import(handler):
            exceptions = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
            return any(isinstance(exc, ast.Name) and exc.id in {"ImportError", "ModuleNotFoundError"}
                       for exc in exceptions) and not any(isinstance(s, ast.Raise) for s in handler.body)

        compatible = any(handles_import(h) for h in node.handlers)
        ctx = self.context
        outer = self.active_files
        optional_missing = any(
            isinstance(handler.type, ast.Name) and handler.type.id == "FileNotFoundError"
            and all(isinstance(stmt, (ast.Pass, ast.Assign, ast.Return, ast.Continue))
                    for stmt in handler.body)
            for handler in node.handlers
        )
        self.active_files = outer | {None} if optional_missing else outer
        self.branch(node.body, Context(ctx.systems, ctx.uncertain, ctx.optional or compatible))
        self.active_files = outer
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
            self.active_files = outer
            systems = fallback if handles_import(handler) else ctx.systems
            self.branch([handler], Context(systems, True, ctx.optional))
        self.active_files = outer
        self.branch(node.orelse, Context(success, ctx.uncertain, ctx.optional))
        self.branch(node.finalbody, ctx)

    visit_TryStar = visit_Try

    def visit_Lambda(self, node):
        outer = self.active_files
        self.active_files = frozenset()
        self.generic_visit(node)
        self.active_files = outer

    def visit_Module(self, node):
        self.index_block(node.body)
        self.generic_visit(node)

    def output_path(self, stmt):
        if isinstance(stmt, ast.With) and len(stmt.items) == 1:
            call = stmt.items[0].context_expr
            if not all(isinstance(s, ast.Pass) or (
                    isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                    and isinstance(s.value.func, ast.Attribute)
                    and s.value.func.attr in {"write", "writelines"}) for s in stmt.body):
                return None
        elif isinstance(stmt, ast.Expr):
            call = stmt.value
        else:
            return None
        if not isinstance(call, ast.Call):
            return None
        name = self.resolver.function_name(call)
        path = self.resolver.resolve(call.func.value) if isinstance(call.func, ast.Attribute) else None
        method = call.func.attr if path and path.kind == "path" else ""
        if method in {"write_bytes", "write_text", "touch", "mkdir"}:
            return path, method == "mkdir"
        if name in {"os.mkdir", "os.makedirs"} and call.args:
            return self.resolver.resolve(call.args[0]), True
        if name not in {"open", "builtins.open", "io.open"} and method != "open":
            return None
        pos = 0 if method else 1
        mode = call.args[pos] if len(call.args) > pos else next(
            (kw.value for kw in call.keywords if kw.arg == "mode"), None)
        mode = self.resolver.resolve(mode)
        if mode and mode.kind == "str" and mode.text.startswith(("w", "a", "x")):
            if not method:
                path = self.resolver.resolve(call.args[0]) if call.args else None
            return path, False

    @staticmethod
    def safe_override_uses(body, name):
        for stmt in body:
            nodes = list(ast.walk(stmt))
            negated = {n.operand for n in nodes if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not)}
            for node in nodes:
                if (isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
                        and node not in negated):
                    return False
        return True

    def index_block(self, body):
        # Only straight-line writes count. End the proof at control flow or unknown side effects.
        written = set()
        for i, stmt in enumerate(body):
            # A named override followed by a conditional fallback (e.g. a CLI home).
            if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Call)
                    and self.resolver.function_name(stmt.value) in {"os.getenv", "os.environ.get"}
                    and i + 1 < len(body)):
                name = stmt.targets[0].id
                expr = getattr(body[i + 1], "value", None)
                if (isinstance(expr, ast.IfExp) and isinstance(expr.test, ast.Name)
                        and expr.test.id == name and self.resolver.resolve(expr.orelse)
                        and any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(expr.body))
                        and self.safe_override_uses(body[i + 2:], name)):
                    self.optional_env.add(stmt.value)
            output = self.output_path(stmt)
            if written and not output and isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Expr, ast.Return, ast.With)):
                expr = stmt.items[0].context_expr if isinstance(stmt, ast.With) else stmt.value
                if isinstance(expr, ast.Call):
                    self.written_before[expr] = frozenset(written)
                    if isinstance(expr.func, ast.Attribute) and isinstance(expr.func.value, ast.Call):
                        self.written_before[expr.func.value] = frozenset(written)
            if output and output[0]:
                value, directory = output
                written.add((value.text, value.anchored, directory))
            else:
                written.clear()

        # Only the immediately following import block can depend on the supplied root.
        for i, stmt in enumerate(body[:-1]):
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            if self.resolver.function_name(call) not in {"sys.path.insert", "sys.path.append"} or not call.args:
                continue
            path = call.args[-1]
            if not isinstance(path, ast.Subscript) or self.resolver.names.get(path.value) != "sys.argv":
                continue
            following = body[i + 1]
            if not isinstance(following, ast.Try) or not any(
                    isinstance(h.type, ast.Name) and h.type.id in {"ImportError", "ModuleNotFoundError"}
                    for h in following.handlers):
                continue
            root = None
            for child in following.body:
                if not isinstance(child, (ast.Import, ast.ImportFrom)):
                    break
                if isinstance(child, ast.ImportFrom):
                    module = child.module if not child.level else None
                else:
                    module = child.names[0].name if len(child.names) == 1 else None
                if not module or (root and module.split(".")[0] != root):
                    break
                root = module.split(".")[0]
                self.path_imports.add(child)

    def visit_FunctionDef(self, node):
        self.index_block(node.body)
        # An ImportError caught at definition time cannot protect a later call.
        ctx = self.context
        outer = self.active_files
        self.active_files = frozenset()
        self.branch(node.body, Context(ctx.systems, ctx.uncertain))
        self.active_files = outer
        for item in node.decorator_list + [node.args]:
            self.visit(item)

    visit_AsyncFunctionDef = visit_FunctionDef
