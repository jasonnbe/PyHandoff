"""Resolve imported names without loading the referenced modules."""

import ast


def import_bindings(node):
    for alias in node.names:
        if isinstance(node, ast.Import):
            root = alias.name.partition(".")[0]
            yield alias.asname or root, alias.name if alias.asname else root
        else:
            name = alias.asname or alias.name
            yield name, None if node.level else f"{node.module}.{alias.name}"


def qualified_name(node, bindings):
    """A bound non-import shadows the spelling, including builtins like open."""
    if isinstance(node, ast.Name):
        binding = bindings.get(node.id, node.id)
        return binding if isinstance(binding, str) else ""
    if isinstance(node, ast.Attribute):
        parent = qualified_name(node.value, bindings)
        if parent:
            return f"{parent}.{node.attr}"
    return ""
