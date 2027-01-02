"""Notebook cells share bindings in document order. Outputs are never evaluated."""

import ast
import json


def parse_notebook(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        raise ValueError("Invalid notebook: expected a cells array")
    meta = data.get("metadata") or {}
    if not isinstance(meta, dict):
        raise ValueError("Invalid notebook metadata")
    kernel = meta.get("kernelspec") or {}
    language = kernel.get("language") if isinstance(kernel, dict) else None
    if language and not str(language).lower().startswith("python"):
        raise ValueError("Notebook kernel is not Python")
    module = ast.Module(body=[], type_ignores=[])
    module.cells = {}
    module.diagnostics = []
    offset = 0
    for number, cell in enumerate(data["cells"], 1):
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        source = cell.get("source", "")
        if isinstance(source, list) and all(isinstance(part, str) for part in source):
            source = "".join(source)
        if not isinstance(source, str):
            module.diagnostics.append(f"Cell {number}: invalid source")
            continue
        if source.lstrip().startswith("%%"):
            continue
        lines = source.splitlines()
        code = "\n".join("" if line.lstrip().startswith(("%", "!", "?")) else line for line in lines)
        try:
            tree = ast.parse(code, filename=path.name)
        except SyntaxError as exc:
            module.diagnostics.append(f"Cell {number}, line {exc.lineno}: {exc.msg}")
            continue
        ast.increment_lineno(tree, offset)
        module.body.extend(tree.body)
        for line in range(1, len(lines) + 1):
            module.cells[offset + line] = (number, line)
        offset += len(lines) + 1
    return module
