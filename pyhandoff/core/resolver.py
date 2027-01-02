"""Bounded, source-ordered interpretation of a small set of AST expressions."""

import ast
import ntpath
import posixpath
import re
from string import Formatter
from dataclasses import dataclass, replace
from pathlib import PurePath, PurePosixPath

from .aliases import import_bindings, qualified_name
from .targets import SYSTEMS, SourceVisitor, evaluate


IMPORT_CALLS = {"__import__", "importlib.import_module", "builtins.__import__"}
MAX_LENGTH = 8192
MAX_ORIGINS = 64
MAX_ALTERNATIVES = 16


@dataclass(frozen=True)
class Alternatives:
    values: tuple
    reason: str


def alternatives(items, reason):
    unique = {}
    for value in items:
        if value is None and reason == "BRANCH":
            continue
        if not isinstance(value, (Value, Alternatives)):
            return None
        for option in value.values if isinstance(value, Alternatives) else (value,):
            unique[(option.text, option.kind, option.anchored)] = option
            if len(unique) > MAX_ALTERNATIVES:
                return None
    if not unique:
        return None
    return Alternatives(tuple(unique.values()), reason)

PATH_TYPES = {"Path", "PurePath", "pathlib.Path", "pathlib.PurePath",
              "pathlib.PureWindowsPath", "pathlib.PurePosixPath",
              "PureWindowsPath", "PurePosixPath"}


@dataclass(frozen=True)
class Value:
    text: str
    kind: str = "str"
    # Anchored values are already relative to the project root, never the CWD.
    anchored: bool = False
    origins: tuple = ()


def combine(text, parts, kind="str"):
    if len(text) > MAX_LENGTH:
        return None
    # A project-relative substitute for __file__ is sound only as a prefix.
    if any(p.anchored for p in parts[1:]):
        return None
    origins = {}
    for part in parts:
        for origin in part.origins:
            if len(origins) < MAX_ORIGINS:
                origins[origin] = None
    return Value(text, kind, any(p.anchored for p in parts), tuple(origins))


def join(parts, kind):
    # Keep path syntax independent of the operating system running the scan.
    if not parts or any(p is None or p.kind == "number" for p in parts):
        return None
    windows = any("\\" in p.text or ntpath.splitdrive(p.text)[0] for p in parts)
    path = ntpath if windows else posixpath
    text = ""
    used = []
    for part in parts:
        if part.anchored or path.isabs(part.text):
            used.clear()
            text = ""
        text = path.join(text, part.text)
        if len(text) > MAX_LENGTH:
            return None
        used.append(part)
    if kind == "path" and not windows:
        text = str(PurePosixPath(text))
    return combine(text, used, kind)


class LocalNames(SourceVisitor):
    """Python treats a binding anywhere in the function as local throughout it."""
    def __init__(self):
        self.bound = set()
        self.external = set()

    def visit(self, node):
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                self.bound.add(node.id)
        elif not isinstance(node, (ast.Constant, ast.expr_context, ast.operator, ast.cmpop)):
            super().visit(node)

    def visit_Import(self, node):
        self.bound.update(name for name, _ in import_bindings(node))

    visit_ImportFrom = visit_Import

    def visit_FunctionDef(self, node):
        self.bound.add(node.name)

    visit_ClassDef = visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_Lambda

    def visit_ExceptHandler(self, node):
        if node.name:
            self.bound.add(node.name)
        self.generic_visit(node)

    def visit_Global(self, node):
        self.external.update(node.names)

    visit_Nonlocal = visit_Global


class Resolver(SourceVisitor):
    """Index expressions once per file. Unknowns are never executed or guessed."""

    def __init__(self, tree, file_path, target="all", project=None, *, indexing=False):
        self.project = project
        self.file = PurePath(file_path)
        self.indexing = indexing
        self.class_outer = None
        self.helper_budget = [512]
        self.invocations = {}
        self.stack = ()
        self.choices = {}
        self.path_nodes = set()
        self.path_marker = object()
        self.defaults = {}
        self.target = target
        self.values = {}
        self.argument_heads = {}
        self.programs = {}
        self.prefixes = {}
        self.names = {}
        self.bindings = {
            "__file__": Value(PurePath(file_path).as_posix(), anchored=True,
                              origins=(("__file__", None),))
        }
        if self.file.suffix.lower() == ".ipynb":
            self.bindings["__file__"] = None
        self.visit(tree)

    def resolve(self, node):
        return self.values.get(node)

    def inferred(self, node):
        return self.values.get(node) or self.choices.get(node)

    def import_argument(self, node):
        if self.function_name(node) in IMPORT_CALLS:
            return node.args[0] if node.args else next(
                (k.value for k in node.keywords if k.arg == "name"), None)
        return None

    def condition(self, test):
        systems = [self.target] if self.target != "all" else SYSTEMS
        states = {evaluate(test, SYSTEMS[t], self) for t in systems}
        return next(iter(states)) if len(states) == 1 else None

    def function_name(self, node):
        return self.names.get(node, "")

    def visit(self, node):
        if isinstance(node, (ast.expr_context, ast.operator, ast.unaryop, ast.boolop, ast.cmpop)):
            return
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                self.visit_Name(node)
                return
        elif isinstance(node, ast.Constant):
            value = self.expression(node)
            if value:
                self.values[node] = value
            return
        else:
            super().visit(node)
        if not isinstance(node, ast.expr):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            binding = self.bindings.get(node.id)
            if binding is None:
                self.names[node] = "" if node.id in self.bindings else node.id
                return
            if isinstance(binding, (ast.List, ast.Tuple)):
                self.argument_heads[node] = binding.elts[0]
            elif binding in self.prefixes:
                self.prefixes[node] = self.prefixes[binding]
            elif isinstance(binding, ast.Call) and binding in self.programs:
                self.programs[node] = self.programs[binding]
        if isinstance(node, ast.Call) and self.function_name(node) == "shutil.which":
            arg = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "cmd"), None)
            if self.resolve(arg):
                self.programs[node] = self.resolve(arg)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            prefix = self.resolve(node.left) or self.prefixes.get(node.left)
            if prefix and prefix.kind == "str":
                self.prefixes[node] = prefix
            if node.left in self.argument_heads:
                self.argument_heads[node] = self.argument_heads[node.left]
            elif isinstance(node.left, (ast.List, ast.Tuple)) and node.left.elts:
                self.argument_heads[node] = node.left.elts[0]
        if isinstance(node, ast.JoinedStr) and node.values and self.resolve(node.values[0]):
            self.prefixes[node] = self.resolve(node.values[0])
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
            self.names[node] = qualified_name(node, self.bindings)
        if isinstance(node, ast.expr):
            result = self.expression(node)
            if isinstance(result, Value):
                self.values[node] = result
            elif isinstance(result, Alternatives):
                self.choices[node] = result
            elif result is None:
                self.propagate(node)
            if ((isinstance(node, ast.Call) and self.function_name(node) in PATH_TYPES)
                    or (isinstance(node, ast.Name) and self.bindings.get(node.id) is self.path_marker)
                    or (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
                        and (node.left in self.path_nodes or node.right in self.path_nodes))
                    or (isinstance(result, Value) and result.kind == "path")):
                self.path_nodes.add(node)

    def propagate(self, node):
        # One varying input only. Do not form a Cartesian product of unrelated branches.
        if not isinstance(node, (ast.BinOp, ast.JoinedStr, ast.FormattedValue, ast.Call, ast.Attribute)):
            return
        if node in self.invocations:
            return
        children = [item for item in ast.iter_child_nodes(node) if item in self.choices]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.value in self.choices:
                children.append(node.func.value)
        if isinstance(node, ast.Call):
            children.extend(kw.value for kw in node.keywords if kw.value in self.choices)
        if len(children) != 1:
            return
        child = children[0]
        options = self.choices[child]
        results = []
        try:
            for option in options.values:
                self.values[child] = option
                results.append(self.expression(node))
        finally:
            self.values.pop(child, None)
        result = alternatives(results, options.reason)
        if result:
            self.choices[node] = result

    def expression(self, node):
        if self.project and isinstance(node, (ast.Name, ast.Attribute)) and "." in self.names.get(node, ""):
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name) and isinstance(self.bindings.get(root.id), str):
                imported = self.project.lookup(self.names.get(node, ""))
                if imported:
                    return imported
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and len(node.value) <= MAX_LENGTH:
                return Value(node.value)
            if type(node.value) is int and node.value.bit_length() <= 128:
                return Value(str(node.value), "number")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            value = self.bindings.get(node.id)
            if isinstance(value, (Value, Alternatives)):
                return value
        elif isinstance(node, ast.IfExp):
            state = self.condition(node.test)
            if state is not None:
                return self.inferred(node.body if state else node.orelse)
            yes, no = self.inferred(node.body), self.inferred(node.orelse)
            if yes == no:
                return yes
            return alternatives((yes, no), "BRANCH")
        elif isinstance(node, ast.Subscript) and self.project and isinstance(node.value, (ast.Name, ast.Attribute)) and not (
                isinstance(node.value, ast.Attribute) and node.value.attr == "parents") and "." in self.names.get(node.value, ""):
            member = self.project.exported_member(self.names[node.value])
            if member:
                _, symbol, scope = member
                container = scope.bindings.get(symbol)
                key = self.resolve(node.slice)
                if isinstance(container, ast.Dict) and key is None:
                    return alternatives((scope.inferred(v) for v in container.values), "SELECTION")
                if isinstance(container, ast.Dict) and key:
                    for k, v in reversed(list(zip(container.keys, container.values))):
                        known = scope.resolve(k)
                        if not known:
                            break
                        if (known.kind, known.text) == (key.kind, key.text):
                            item = scope.resolve(v)
                            if item:
                                origin = (f"{scope.file.as_posix()}:{symbol}", container.lineno)
                                return replace(item, origins=(*item.origins, origin)[-MAX_ORIGINS:])
                            break
        elif isinstance(node, ast.Subscript) and isinstance(node.value, (ast.Name, ast.List, ast.Tuple, ast.Dict)):
            sequence = self.bindings.get(node.value.id) if isinstance(node.value, ast.Name) else node.value
            index = self.resolve(node.slice)
            if index is None and isinstance(sequence, (ast.List, ast.Tuple, ast.Dict)):
                items = sequence.values if isinstance(sequence, ast.Dict) else sequence.elts
                return alternatives((self.inferred(v) for v in items), "SELECTION")
            if isinstance(sequence, (ast.List, ast.Tuple)) and index and index.kind == "number":
                if int(index.text) < len(sequence.elts) and not any(isinstance(e, ast.Starred) for e in sequence.elts):
                    return self.inferred(sequence.elts[int(index.text)])
            if isinstance(sequence, ast.Dict) and index:
                for key, val in reversed(list(zip(sequence.keys, sequence.values))):
                    field = self.resolve(key)
                    if field is None:
                        return None
                    if (field.kind, field.text) == (index.kind, index.text):
                        return self.inferred(val)
        elif isinstance(node, ast.BinOp):
            a, b = self.resolve(node.left), self.resolve(node.right)
            if isinstance(node.op, ast.Mod) and a and a.kind == "str":
                args = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
                args = [self.resolve(arg) for arg in args]
                if all(args) and a.text.count("%s") == len(args) and "%" not in a.text.replace("%s", ""):
                    if sum(len(v.text) for v in args) + len(a.text) <= MAX_LENGTH:
                        return combine(a.text % tuple(v.text for v in args), [a, *args])
            if not a or not b:
                return None
            if isinstance(node.op, ast.Add) and a.kind == b.kind == "str":
                return combine(a.text + b.text, [a, b])
            if isinstance(node.op, ast.Div) and "path" in (a.kind, b.kind):
                return join([a, b], "path")
        elif isinstance(node, ast.FormattedValue):
            if node.format_spec and node.conversion == -1:
                number, spec = self.resolve(node.value), self.resolve(node.format_spec)
                if number and number.kind == "number" and spec and re.fullmatch(r"0?[1-9][0-9]?d", spec.text):
                    return combine(format(int(number.text), spec.text), [number, spec])
            if node.format_spec is None and node.conversion in (-1, 115):
                return self.resolve(node.value)
        elif isinstance(node, ast.JoinedStr):
            parts = [self.resolve(p) for p in node.values]
            if all(parts) and sum(len(p.text) for p in parts) <= MAX_LENGTH:
                return combine("".join(p.text for p in parts), parts)
        elif isinstance(node, ast.Attribute) and node.attr in {"name", "stem", "suffix"}:
            base = self.resolve(node.value)
            if base and base.kind == "path":
                return Value(getattr(PurePosixPath(base.text.replace("\\\\", "/")), node.attr), origins=base.origins)
        elif isinstance(node, ast.Attribute) and node.attr == "parent":
            base = self.resolve(node.value)
            if base and base.kind == "path":
                return self.parent(base)
        elif (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
              and node.value.attr == "parents" and isinstance(node.slice, ast.Constant)):
            base = self.resolve(node.value.value)
            index = node.slice.value
            if base and base.kind == "path" and type(index) is int and 0 <= index < 32:
                for _ in range(index + 1):
                    base = self.parent(base)
                return base
        elif isinstance(node, ast.Call):
            return self.call(node)
        return None

    @staticmethod
    def parent(base):
        path = ntpath if "\\" in base.text else posixpath
        text = path.dirname(base.text)
        if base.anchored and (base.text in ("", ".") or path.basename(base.text) == ".."):
            text = path.normpath(path.join(base.text, ".."))
        if not text and (base.anchored or base.kind == "path"):
            text = "."
        return replace(base, text=text)

    def formatted(self, node, base):
        # Parse field names, never evaluate attribute access or arbitrary format specs.
        values = [self.resolve(arg) for arg in node.args]
        keywords = {kw.arg: self.resolve(kw.value) for kw in node.keywords}
        if None in keywords:
            return None
        parts = []
        length = 0
        auto = 0
        try:
            for text, key, spec, conversion in Formatter().parse(base.text):
                if text:
                    parts.append(Value(text))
                    length += len(text)
                if key is None:
                    continue
                if spec or conversion not in (None, "s"):
                    return None
                if key == "":
                    key = str(auto)
                    auto += 1
                if re.fullmatch("[0-9]{1,5}", key):
                    item = values[int(key)]
                else:
                    item = keywords.get(key)
                if item is None or length + len(item.text) > MAX_LENGTH:
                    return None
                length += len(item.text)
                parts.append(item)
        except (ValueError, IndexError):
            return None
        return combine("".join(part.text for part in parts), parts)

    def call(self, node):
        name = self.function_name(node)
        if isinstance(node.func, ast.Name):
            helper = self.bindings.get(node.func.id)
            if isinstance(helper, ast.FunctionDef):
                return self.helper_result(helper, node, self)
        root = node.func
        while isinstance(root, ast.Attribute):
            root = root.value
        if (self.project and "." in name and isinstance(root, ast.Name)
                and isinstance(self.bindings.get(root.id), str)):
            imported = self.project.helper(name)
            if imported:
                return self.helper_result(imported[0], node, imported[1])
        if (isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                and 1 <= len(node.args) <= 2 and not node.keywords):
            receiver = node.func.value
            mapping = self.bindings.get(receiver.id) if isinstance(receiver, ast.Name) else receiver
            if isinstance(mapping, ast.Dict):
                key = self.resolve(node.args[0])
                default = self.inferred(node.args[1]) if len(node.args) == 2 else None
                if key is None:
                    items = [self.inferred(v) for v in mapping.values]
                    if len(node.args) == 2:
                        items.append(default)
                    return alternatives(items, "SELECTION")
                for field, value in reversed(list(zip(mapping.keys, mapping.values))):
                    current = self.resolve(field)
                    if not current:
                        return None
                    if (current.kind, current.text) == (key.kind, key.text):
                        return self.inferred(value)
                return default
        if name in {"os.getenv", "os.environ.get"}:
            fallback = node.args[1] if len(node.args) > 1 else next(
                (kw.value for kw in node.keywords if kw.arg == "default"), None)
            return alternatives([self.inferred(fallback)], "ENV_DEFAULT")
        if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            base = self.resolve(node.func.value)
            if base and base.kind == "str" and not base.anchored:
                return self.formatted(node, base)
        if node.keywords:
            return None
        if isinstance(node.func, ast.Attribute):
            base = self.resolve(node.func.value)
            if base and base.kind == "str" and not base.anchored:
                if node.func.attr == "replace" and len(node.args) == 2:
                    old, new = map(self.resolve, node.args)
                    if (old and new and old.kind == new.kind == "str"
                            and not old.anchored and not new.anchored and old.text):
                        size = len(base.text) + base.text.count(old.text) * (len(new.text) - len(old.text))
                        if size <= MAX_LENGTH:
                            return combine(base.text.replace(old.text, new.text), [base, old, new])
                if not node.args and node.func.attr in {"lower", "upper", "strip"}:
                    return combine(getattr(base.text, node.func.attr)(), [base])
                if node.func.attr == "join" and len(node.args) == 1:
                    seq = node.args[0]
                    if isinstance(seq, ast.Name):
                        seq = self.bindings.get(seq.id)
                    if isinstance(seq, (ast.Tuple, ast.List)) and len(seq.elts) <= 64:
                        items = [self.resolve(e) for e in seq.elts]
                        if all(i and i.kind == "str" and not i.anchored for i in items):
                            return combine(base.text.join(i.text for i in items), [base, *items])
        # Expand only bounded, immutable-at-this-point path components.
        if name in PATH_TYPES or name == "os.path.join":
            parts = []
            for arg in node.args:
                if isinstance(arg, ast.Starred):
                    seq = arg.value
                    if isinstance(seq, ast.Name):
                        seq = self.bindings.get(seq.id)
                    if not isinstance(seq, (ast.Tuple, ast.List)) or len(seq.elts) > 64:
                        return None
                    parts.extend(self.resolve(item) for item in seq.elts)
                else:
                    parts.append(self.resolve(arg))
                if len(parts) > 64:
                    return None
            return join(parts, "path" if name in PATH_TYPES else "str")
        parts = [self.resolve(arg) for arg in node.args]
        if not all(parts):
            return None
        if not parts and name in {"pathlib.Path.cwd", "Path.cwd"}:
            # Keep this relative so the resource visitor applies preceding chdir calls.
            return Value(".", "path")
        if self.project and name in {"importlib.resources.files", "importlib_resources.files"} and len(parts) == 1:
            package = self.project.modules.get(parts[0].text)
            if package and package[0].stem == "__init__":
                return Value(package[0].parent.as_posix(), "path", anchored=True,
                             origins=((name, node.lineno),))
        if len(parts) == 1:
            base = parts[0]
            if name in {"os.path.basename", "os.path.normpath"} and base.kind != "number":
                syntax = ntpath if "\\\\" in base.text else posixpath
                if name == "os.path.basename":
                    return Value(syntax.basename(base.text), origins=base.origins)
                return replace(base, kind="str", text=syntax.normpath(base.text))
            if name in {"str", "os.fspath"}:
                return replace(base, kind="str")
            if name == "os.path.dirname" and base.kind != "number":
                return replace(self.parent(base), kind="str")
            if name in {"os.path.abspath", "os.path.realpath"} and base.anchored:
                return replace(base, kind="str")
        if isinstance(node.func, ast.Attribute):
            base = self.resolve(node.func.value)
            if base and base.kind == "path":
                if node.func.attr in {"with_name", "with_suffix", "with_stem"} and len(parts) == 1:
                    arg = parts[0]
                    if arg.kind != "str" or arg.anchored:
                        return None
                    try:
                        path = PurePosixPath(base.text.replace("\\\\", "/"))
                        changed = getattr(path, node.func.attr)(arg.text)
                    except ValueError:
                        return None
                    return combine(str(changed), [base, arg], "path")
                if node.func.attr == "joinpath":
                    return join([base, *parts], "path")
                if node.func.attr in {"resolve", "absolute"} and base.anchored and not parts:
                    return base
        return None

    def helper_result(self, helper, call, scope):
        """Resolve bounded assignment/return helpers in their defining module."""
        if self.helper_budget[0] <= 0 or helper in self.stack or len(self.stack) >= 8:
            return None
        spec = helper.args
        params = spec.posonlyargs + spec.args
        if len(call.args) > len(params):
            return None
        args = {param.arg: self.inferred(arg) for param, arg in zip(params, call.args)}
        allowed = {p.arg for p in spec.args + spec.kwonlyargs}
        for keyword in call.keywords:
            if keyword.arg not in allowed or keyword.arg in args:
                return None
            args[keyword.arg] = self.inferred(keyword.value)
        for param in params + spec.kwonlyargs:
            if param.arg not in args:
                args[param.arg] = scope.defaults.get(helper, {}).get(param.arg)
        if not all(args.values()):
            return None
        self.helper_budget[0] -= 1
        nested = Resolver(ast.Module(body=[], type_ignores=[]), scope.file, self.target, self.project)
        nested.helper_budget = self.helper_budget
        nested.stack = (*self.stack, helper)
        nested.defaults = scope.defaults
        nested.bindings = scope.bindings.copy()
        nested.bindings.update(args)
        for statement in helper.body:
            nested.visit(statement)
        returned = helper.body[-1].value
        result = nested.inferred(returned)
        if not result and isinstance(returned, ast.Call) and not self.indexing:
            # Keep only the expression facts needed by the resource visitor.
            # Avoid retaining a copy of the full module namespace per call site.
            nested.bindings = {}
            nested.defaults = {}
            self.invocations[call] = (returned, nested)
        if result:
            name = helper.name if self.file == scope.file else f"{scope.file.as_posix()}:{helper.name}"
            def traced(item):
                return replace(item, origins=(*item.origins, (name, helper.lineno))[-MAX_ORIGINS:])
            if isinstance(result, Alternatives):
                return Alternatives(tuple(map(traced, result.values)), result.reason)
            return traced(result)
        return None

    def visit_Call(self, node):
        self.names[node] = qualified_name(node.func, self.bindings)
        self.generic_visit(node)
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            if node.func.attr not in {"get", "items", "keys", "values"}:
                self.invalidate_list(node.func.value)

    def invalidate_list(self, name):
        if isinstance(self.bindings.get(name.id), (ast.List, ast.Dict)):
            self.bindings[name.id] = None

    def visit_Subscript(self, node):
        if not isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Name):
            self.invalidate_list(node.value)
        self.generic_visit(node)

    def visit_Import(self, node):
        self.bindings.update(import_bindings(node))

    def visit_ImportFrom(self, node):
        if node.level and self.project:
            from .project import imported_module
            module = imported_module(node, self.file)
            for alias in node.names:
                self.bindings[alias.asname or alias.name] = f"{module}.{alias.name}" if module else None
        else:
            self.visit_Import(node)

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.bindings[node.id] = None

    def assign(self, target, value):
        self.visit(target)
        if isinstance(target, ast.Name) and value:
            origin = (target.id, target.lineno)
            if isinstance(value, Alternatives):
                self.bindings[target.id] = value
            else:
                self.bindings[target.id] = replace(
                    value, origins=(*value.origins, origin)[-MAX_ORIGINS:]
                )

    def bind_alias(self, target, expr):
        if not isinstance(target, ast.Name) or self.inferred(expr):
            return
        root = expr
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name) and (isinstance(self.bindings.get(root.id), str)
                or (root.id == "open" and root.id not in self.bindings)):
            self.bindings[target.id] = self.names.get(expr) or None

    def visit_AugAssign(self, node):
        before = self.bindings.get(node.target.id) if isinstance(node.target, ast.Name) else None
        self.visit(node.value)
        after = self.resolve(node.value)
        value = None
        if isinstance(before, Value) and after:
            if isinstance(node.op, ast.Add) and before.kind == after.kind == "str":
                value = combine(before.text + after.text, [before, after])
            elif isinstance(node.op, ast.Div) and before.kind == "path":
                value = join([before, after], "path")
        self.assign(node.target, value)

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        self.assign(node.target, self.inferred(node.value))
        if self.resolve(node.value):
            self.values[node] = self.resolve(node.value)

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            if (isinstance(target, (ast.Tuple, ast.List))
                    and isinstance(node.value, (ast.Tuple, ast.List))
                    and len(target.elts) == len(node.value.elts)
                    and not any(isinstance(e, ast.Starred) for e in target.elts + node.value.elts)):
                for name, expr in zip(target.elts, node.value.elts):
                    self.assign(name, self.resolve(expr))
                continue
            self.assign(target, self.inferred(node.value))
            self.bind_alias(target, node.value)
            if isinstance(target, ast.Name) and node.value in self.prefixes and not self.inferred(node.value):
                self.bindings[target.id] = node.value
            if isinstance(target, ast.Name) and isinstance(node.value, ast.Call) and node.value in self.programs:
                self.bindings[target.id] = node.value
            if isinstance(target, ast.Name) and node.value in self.path_nodes and not self.inferred(node.value):
                self.bindings[target.id] = self.path_marker
            if isinstance(target, ast.Name) and isinstance(node.value, ast.Dict):
                self.bindings[target.id] = node.value
            if isinstance(target, ast.Name) and isinstance(node.value, (ast.List, ast.Tuple)) and node.value.elts:
                self.bindings[target.id] = node.value

    def visit_AnnAssign(self, node):
        if node.value:
            self.visit(node.value)
            self.assign(node.target, self.inferred(node.value))
            self.bind_alias(node.target, node.value)

    def visit_FunctionDef(self, node):
        if not isinstance(node, ast.Lambda):
            for decorator in node.decorator_list:
                self.visit(decorator)
            self.bindings[node.name] = None
        self.visit(node.args)
        if isinstance(node, ast.FunctionDef):
            spec = node.args
            params = spec.posonlyargs + spec.args
            pairs = list(zip(reversed(params), reversed(spec.defaults)))
            pairs.extend(zip(spec.kwonlyargs, spec.kw_defaults))
            self.defaults[node] = {p.arg: self.inferred(v) for p, v in pairs}
        outer = self.bindings
        enclosing_class = self.class_outer
        self.class_outer = None
        self.bindings = (enclosing_class if enclosing_class is not None else outer).copy()
        if not self.indexing and not isinstance(node, ast.Lambda):
            names = LocalNames()
            for statement in node.body:
                names.visit(statement)
            for name in names.bound - names.external:
                self.bindings[name] = None
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.bindings[arg.arg] = None
        if self.indexing:
            pass
        elif isinstance(node, ast.Lambda):
            self.visit(node.body)
        else:
            for statement in node.body:
                self.visit(statement)
        self.bindings = outer
        self.class_outer = enclosing_class
        if (isinstance(node, ast.FunctionDef) and not node.decorator_list
                and len(node.body) <= 12 and isinstance(node.body[-1], ast.Return)
                and node.body[-1].value is not None and not node.args.vararg and not node.args.kwarg
                and all(isinstance(stmt, (ast.Assign, ast.AnnAssign))
                        or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
                        for stmt in node.body[:-1])
                and sum(1 for _ in ast.walk(node)) <= 160):
            self.bindings[node.name] = node

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_ListComp(self, node):
        outer = self.bindings
        self.bindings = outer.copy()
        for generator in node.generators:
            self.visit(generator.iter)
            self.bind_iteration(generator.target, generator.iter)
            for condition in generator.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.bindings = outer

    visit_DictComp = visit_ListComp
    visit_SetComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_ClassDef(self, node):
        self.bindings[node.name] = None
        outer = self.bindings
        self.bindings = outer.copy()
        previous = self.class_outer
        self.class_outer = outer if previous is None else previous
        self.generic_visit(node)
        self.class_outer = previous
        self.bindings = outer

    def branch(self, body):
        outer = self.bindings
        self.bindings = outer.copy()
        for statement in body:
            self.visit(statement)
        result = self.bindings
        self.bindings = outer
        return result

    def merge(self, branches):
        for name in set().union(*branches):
            value = branches[0].get(name)
            if all(b.get(name) == value for b in branches[1:]):
                self.bindings[name] = value
            else:
                self.bindings[name] = alternatives((b.get(name) for b in branches), "BRANCH")

    def visit_If(self, node):
        self.visit(node.test)
        state = self.condition(node.test)
        yes, no = self.branch(node.body), self.branch(node.orelse)
        if state is None:
            self.merge([yes, no])
        else:
            self.bindings.update(yes if state else no)

    def visit_Match(self, node):
        self.visit(node.subject)
        branches = [self.bindings.copy()]
        for case in node.cases:
            outer = self.bindings
            self.bindings = outer.copy()
            for pattern in ast.walk(case.pattern):
                if isinstance(pattern, (ast.MatchAs, ast.MatchStar)) and pattern.name:
                    self.bindings[pattern.name] = None
            self.visit(case)
            branches.append(self.bindings)
            self.bindings = outer
        self.merge(branches)

    def bind_iteration(self, target, iterable):
        seq = self.bindings.get(iterable.id) if isinstance(iterable, ast.Name) else iterable
        if (isinstance(iterable, ast.Call) and not iterable.args and not iterable.keywords
                and isinstance(iterable.func, ast.Attribute)):
            receiver = iterable.func.value
            mapping = self.bindings.get(receiver.id) if isinstance(receiver, ast.Name) else receiver
            if isinstance(mapping, ast.Dict) and None not in mapping.keys:
                method = iterable.func.attr
                if method == "items" and isinstance(target, (ast.Tuple, ast.List)) and len(target.elts) == 2:
                    self.visit(target)
                    for field, entries in zip(target.elts, (mapping.keys, mapping.values)):
                        if isinstance(field, ast.Name):
                            self.bindings[field.id] = alternatives((self.inferred(v) for v in entries), "LOOP")
                    return
                if method in {"keys", "values"}:
                    seq = ast.Tuple(elts=mapping.keys if method == "keys" else mapping.values, ctx=ast.Load())
        self.visit(target)
        if isinstance(target, ast.Name) and isinstance(seq, (ast.List, ast.Tuple, ast.Set)):
            self.bindings[target.id] = alternatives((self.inferred(v) for v in seq.elts), "LOOP")

    def visit_For(self, node):
        self.visit(node.iter)
        initial = self.bindings.copy()
        self.bind_iteration(node.target, node.iter)
        self.merge([initial, self.branch(node.body)])
        self.merge([self.bindings.copy(), self.branch(node.orelse)])

    visit_AsyncFor = visit_For

    def visit_While(self, node):
        self.visit(node.test)
        self.merge([self.bindings.copy(), self.branch(node.body)])
        self.merge([self.bindings.copy(), self.branch(node.orelse)])

    def visit_Try(self, node):
        normal = self.branch(node.body + node.orelse)
        self.merge([self.bindings.copy(), normal])
        self.merge([normal, *(self.branch(h.body) for h in node.handlers)])
        for statement in node.finalbody:
            self.visit(statement)

    visit_TryStar = visit_Try
