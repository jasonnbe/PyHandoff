"""Bounded, source-ordered interpretation of a small set of AST expressions."""

import ast
import ntpath
import posixpath
from dataclasses import dataclass, replace
from pathlib import PurePath, PurePosixPath

from .aliases import import_bindings, qualified_name
from .targets import SYSTEMS, evaluate


MAX_LENGTH = 8192
MAX_ORIGINS = 64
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


class Resolver(ast.NodeVisitor):
    """Index expressions once per file. Unknowns are never executed or guessed."""

    def __init__(self, tree, file_path, target="all"):
        self.target = target
        self.values = {}
        self.argument_heads = {}
        self.names = {}
        self.bindings = {
            "__file__": Value(PurePath(file_path).as_posix(), anchored=True,
                              origins=(("__file__", None),))
        }
        self.visit(tree)

    def resolve(self, node):
        return self.values.get(node)

    def function_name(self, node):
        return self.names.get(node, "")

    def visit(self, node):
        super().visit(node)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            binding = self.bindings.get(node.id)
            if isinstance(binding, (ast.List, ast.Tuple)):
                self.argument_heads[node] = binding.elts[0]
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
            self.names[node] = qualified_name(node, self.bindings)
        if isinstance(node, ast.expr):
            result = self.expression(node)
            if result is not None:
                self.values[node] = result

    def expression(self, node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and len(node.value) <= MAX_LENGTH:
                return Value(node.value)
            if type(node.value) is int and node.value.bit_length() <= 128:
                return Value(str(node.value), "number")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            value = self.bindings.get(node.id)
            if isinstance(value, Value):
                return value
        elif isinstance(node, ast.BinOp):
            a, b = self.resolve(node.left), self.resolve(node.right)
            if not a or not b:
                return None
            if isinstance(node.op, ast.Add) and a.kind == b.kind == "str":
                return combine(a.text + b.text, [a, b])
            if isinstance(node.op, ast.Div) and "path" in (a.kind, b.kind):
                return join([a, b], "path")
        elif isinstance(node, ast.FormattedValue):
            if node.format_spec is None and node.conversion in (-1, 115):
                return self.resolve(node.value)
        elif isinstance(node, ast.JoinedStr):
            parts = [self.resolve(p) for p in node.values]
            if all(parts) and sum(len(p.text) for p in parts) <= MAX_LENGTH:
                return combine("".join(p.text for p in parts), parts)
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

    def call(self, node):
        name = self.function_name(node)
        if node.keywords:
            return None
        parts = [self.resolve(arg) for arg in node.args]
        if not all(parts):
            return None
        if name in PATH_TYPES:
            return join(parts, "path")
        if name == "os.path.join":
            return join(parts, "str")
        if len(parts) == 1:
            base = parts[0]
            if name == "str":
                return replace(base, kind="str")
            if name == "os.path.dirname" and base.kind != "number":
                return replace(self.parent(base), kind="str")
            if name in {"os.path.abspath", "os.path.realpath"} and base.anchored:
                return replace(base, kind="str")
        if isinstance(node.func, ast.Attribute):
            base = self.resolve(node.func.value)
            if base and base.kind == "path":
                if node.func.attr == "joinpath":
                    return join([base, *parts], "path")
                if node.func.attr in {"resolve", "absolute"} and base.anchored and not parts:
                    return base
        return None

    def visit_Call(self, node):
        self.names[node] = qualified_name(node.func, self.bindings)
        self.generic_visit(node)
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            self.invalidate_list(node.func.value)

    def invalidate_list(self, name):
        if isinstance(self.bindings.get(name.id), ast.List):
            self.bindings[name.id] = None

    def visit_Subscript(self, node):
        if not isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Name):
            self.invalidate_list(node.value)
        self.generic_visit(node)

    def visit_Import(self, node):
        self.bindings.update(import_bindings(node))

    visit_ImportFrom = visit_Import

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.bindings[node.id] = None

    def assign(self, target, value):
        self.visit(target)
        if isinstance(target, ast.Name) and value:
            origin = (target.id, target.lineno)
            self.bindings[target.id] = replace(
                value, origins=(*value.origins, origin)[-MAX_ORIGINS:]
            )

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            self.assign(target, self.resolve(node.value))
            if isinstance(target, ast.Name) and isinstance(node.value, (ast.List, ast.Tuple)) and node.value.elts:
                self.bindings[target.id] = node.value

    def visit_AnnAssign(self, node):
        if node.value:
            self.visit(node.value)
            self.assign(node.target, self.resolve(node.value))

    def visit_FunctionDef(self, node):
        if not isinstance(node, ast.Lambda):
            for decorator in node.decorator_list:
                self.visit(decorator)
            self.bindings[node.name] = None
        self.visit(node.args)
        outer = self.bindings
        self.bindings = outer.copy()
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.bindings[arg.arg] = None
        if isinstance(node, ast.Lambda):
            self.visit(node.body)
        else:
            for statement in node.body:
                self.visit(statement)
        self.bindings = outer

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_ListComp(self, node):
        outer = self.bindings
        self.bindings = outer.copy()
        for generator in node.generators:
            self.visit(generator.iter)
            self.visit(generator.target)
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
        self.generic_visit(node)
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
            self.bindings[name] = value if all(
                b.get(name) == value for b in branches[1:]
            ) else None

    def visit_If(self, node):
        self.visit(node.test)
        state = evaluate(node.test, SYSTEMS[self.target], self) if self.target != "all" else None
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

    def visit_For(self, node):
        self.visit(node.iter)
        self.visit(node.target)
        self.merge([self.bindings.copy(), self.branch(node.body)])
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
