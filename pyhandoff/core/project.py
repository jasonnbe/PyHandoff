"""Resolve project-local modules using only the selected source files."""

import ast
from dataclasses import replace
from .resolver import Alternatives, Resolver, Value


def module_name(path):
    parts = list(path.with_suffix("").parts)
    if parts and parts[0] == "src" and len(parts) > 1:
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_module(node, source):
    if not node.level:
        return node.module or ""
    package = module_name(source).split(".")
    if source.stem != "__init__":
        package = package[:-1]
    if node.level > len(package):
        return ""
    parts = package[:len(package) + 1 - node.level]
    if node.module:
        parts.append(node.module)
    return ".".join(parts)


class ProjectIndex:
    """Cache immutable exports. Ambiguous names and import cycles stay unknown."""

    def __init__(self, trees, target, loader=None):
        self.loader = loader
        self.consumer = None
        self.dependencies = {}
        self.target = target
        self.modules = {}
        self.exports = {}
        self.active = set()
        self.scopes = {}
        for path, tree in trees.items():
            if path.suffix.lower() not in {".py", ".pyw"}:
                continue
            name = module_name(path)
            if name:
                self.modules[name] = None if name in self.modules else (path, tree)

    def member(self, name):
        module, _, symbol = name.rpartition(".")
        if not self.modules.get(module):
            return None
        path, tree = self.modules[module]
        previous = self.consumer
        if previous and previous != path:
            self.dependencies.setdefault(previous.as_posix(), set()).add(path.as_posix())
        if module in self.active or len(self.active) >= 16:
            return None
        if module not in self.exports:
            if tree is None:
                tree = self.loader(path)
            self.active.add(module)
            if previous:
                self.consumer = path
            try:
                # Index helper signatures and bodies without traversing uncalled functions.
                body = [n for n in tree.body if not isinstance(
                    n, (ast.AsyncFunctionDef, ast.ClassDef)
                )]
                resolver = Resolver(ast.Module(body=body, type_ignores=[]), path, self.target, self, indexing=True)
                self.scopes[module] = resolver
                self.exports[module] = {
                    key: value for key, value in resolver.bindings.items()
                    if isinstance(value, (Value, Alternatives)) and key != "__file__"
                }
            finally:
                self.consumer = previous
                self.active.remove(module)
        return module, symbol, self.scopes[module]

    def exported_member(self, name):
        # Follow package re-exports, including aliases in __init__.py.
        seen = set()
        while name not in seen and len(seen) < 16:
            seen.add(name)
            member = self.member(name)
            if not member:
                break
            _, symbol, scope = member
            alias = scope.bindings.get(symbol)
            if not isinstance(alias, str):
                return member
            name = alias
        return None

    def helper(self, name):
        member = self.exported_member(name)
        if member:
            _, symbol, scope = member
            helper = scope.bindings.get(symbol)
            if isinstance(helper, ast.FunctionDef):
                return helper, scope
        return None

    def lookup(self, name):
        member = self.exported_member(name)
        if not member:
            return None
        module, symbol, _ = member
        value = self.exports[module].get(symbol)
        if value:
            path, _ = self.modules[module]
            def traced(item):
                origins = tuple((key if ":" in key else f"{path.as_posix()}:{key}", line)
                                for key, line in item.origins)
                return replace(item, origins=origins)
            if isinstance(value, Alternatives):
                return Alternatives(tuple(map(traced, value.values)), value.reason)
            return traced(value)
        return None
