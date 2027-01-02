"""Project entry points and roles from packaging metadata and source evidence."""

import re
from pathlib import Path

from .declarations import tomllib
from .project import module_name
from ..rules.dependencies import dependency_scope
from ..scanner import is_link


def layout(root, files, guards):
    paths = [file.relative_to(root) for file in files]
    roles = {p.as_posix(): dependency_scope(p) for p in paths}
    entries = []
    config = root / "pyproject.toml"
    data = {}
    if not is_link(config) and config.is_file():
        try:
            data = tomllib.loads(config.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError, RecursionError):
            pass

    def table(*keys):
        current = data
        for key in keys:
            current = current.get(key)
            if not isinstance(current, dict):
                return {}
        return current

    tests = table("tool", "pytest", "ini_options").get("testpaths")
    if isinstance(tests, list):
        prefixes = tuple(t.strip("/") + "/" for t in tests if isinstance(t, str) and t)
        for path in roles:
            if path.startswith(prefixes):
                roles[path] = "tests"
    modules = {module_name(p): p.as_posix() for p in paths if p.suffix in {".py", ".pyw"}}
    for command, target in table("project", "scripts").items():
        if (isinstance(target, str) and re.fullmatch(r"[\w][\w.-]*", command)
                and re.fullmatch(r"[\w.]+:[\w.]+", target)):
            file = modules.get(target.partition(":")[0])
            if file:
                roles[file] = "core"
            entries.append(dict(kind="console", name=command, file=file, target=target))
    for path in paths:
        name = path.as_posix()
        if roles[name] != "core" or path.suffix not in {".py", ".pyw"}:
            continue
        if path.stem.startswith("_") and path.name != "__main__.py":
            continue
        package = path.parent != Path(".") and (path.parent / "__init__.py").as_posix() in roles
        if package and (path.name == "__main__.py" or name in guards):
            module = module_name(path).removesuffix(".__main__")
            if all(part.isidentifier() for part in module.split(".")):
                entries.append(dict(kind="module", name=module, file=name))
        elif name in {"main.py", "main.pyw", "__main__.py", "app.py", "manage.py"} or (
                name in guards and path.name != "setup.py"):
            entries.append(dict(kind="script", name=name, file=name))
    priority = {"console": 0, "module": 1, "script": 2}
    entries.sort(key=lambda e: (0 if e["kind"] == "console" or e["name"] == "main.py" else 1,
                                priority[e["kind"]], e["name"]))
    return roles, entries
