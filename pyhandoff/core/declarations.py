"""Static dependency declarations. No setup scripts or package managers run."""

import ast
import configparser
import re
import tokenize
from pathlib import Path, PureWindowsPath

from packaging.requirements import Requirement, InvalidRequirement
from packaging.utils import canonicalize_name

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


DEPENDENCY_FILES = ("requirements.txt", "pyproject.toml", "Pipfile", "setup.cfg", "setup.py")


def find_dependency_files(root):
    paths = [root / name for name in DEPENDENCY_FILES]
    for pattern in ("requirements-*.txt", "requirements_*.txt", "requirements/*.txt",
                    "requirements/*.in", "requirements.in"):
        paths.extend(sorted(root.glob(pattern)))
    return {path.relative_to(root).as_posix(): path for path in paths
            if not path.is_symlink() and not path.parent.is_symlink() and path.is_file()}


class Declarations:
    def __init__(self, root):
        self.root = root.resolve()
        self.seen = set()
        self.packages = set()
        self.constraints = {}
        self.diagnostics = []

    def requirements(self, entries, location):
        if not isinstance(entries, (list, tuple)):
            self.diagnostics.append(f"{location}: expected a dependency list")
            return
        for entry in entries:
            try:
                if not isinstance(entry, str):
                    raise InvalidRequirement()
                req = Requirement(entry)
                name = canonicalize_name(req.name)
                self.packages.add(name)
                if req.specifier:
                    marker = f" ; {req.marker}" if req.marker else ""
                    self.constraints.setdefault(name, set()).add(str(req.specifier) + marker)
            except (InvalidRequirement, ValueError):
                self.diagnostics.append(f"{location}: invalid requirement")

    def pip(self, path, text, depth):
        for number, line in enumerate(re.sub(r"\\\r?\n", "", text).splitlines(), 1):
            line = re.split(r"\s+#", line.strip(), maxsplit=1)[0].strip()
            if not line or line.startswith("#"):
                continue
            location = f"{path.name}:{number}"
            include = re.fullmatch(r"(?:-r\s*|--requirement(?:=|\s+))(.+)", line)
            if include:
                ref = include.group(1).strip().strip("\"'")
                if "://" in ref or PureWindowsPath(ref).anchor or Path(ref).is_absolute():
                    self.diagnostics.append(f"{location}: external requirements include")
                else:
                    self.read(path.parent / ref, depth + 1, included=True)
            elif line.startswith(("--index-url", "--extra-index-url", "--trusted-host",
                                  "--find-links", "--no-index", "--require-hashes", "-c ", "--constraint")):
                continue
            elif line.startswith("-"):
                self.diagnostics.append(f"{location}: unsupported pip directive")
            else:
                self.requirements([re.split(r"\s+--hash[= ]", line)[0]], location)

    def toml(self, data, filename):
        def mapping(value):
            if not isinstance(value, dict):
                raise ValueError("expected a table")
            return value

        def names(table, poetry=False):
            for key in mapping(table):
                if not poetry or key.lower() != "python":
                    self.packages.add(canonicalize_name(key))

        if filename == "Pipfile":
            for group in ("packages", "dev-packages"):
                names(data.get(group, {}))
            return
        project = mapping(data.get("project", {}))
        tool = mapping(data.get("tool", {}))
        poetry = mapping(tool.get("poetry", {}))
        if "dependencies" in project:
            self.requirements(project["dependencies"], filename)
        if "dependencies" in project.get("dynamic", []):
            self.diagnostics.append(f"{filename}: dynamic dependencies")
        for group in mapping(project.get("optional-dependencies", {})).values():
            self.requirements(group, filename)
        for group in mapping(data.get("dependency-groups", {})).values():
            if not isinstance(group, list):
                raise ValueError("expected a list")
            self.requirements([entry for entry in group if not (
                isinstance(entry, dict) and "include-group" in entry
            )], filename)
        for key in ("dependencies", "dev-dependencies"):
            names(poetry.get(key, {}), poetry=True)
        for group in mapping(poetry.get("group", {})).values():
            names(mapping(group).get("dependencies", {}), poetry=True)
        for group in mapping(mapping(tool.get("pdm", {})).get("dev-dependencies", {})).values():
            self.requirements(group, filename)
        self.requirements(mapping(tool.get("uv", {})).get("dev-dependencies", []), filename)

    def cfg(self, text):
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_string(text)
        groups = [cfg.get("options", "install_requires", fallback="")]
        if cfg.has_section("options.extras_require"):
            groups.extend(cfg["options.extras_require"].values())
        for group in groups:
            self.requirements([v.strip() for v in group.splitlines() if v.strip()], "setup.cfg")

    def setup(self, path):
        with tokenize.open(path) as stream:
            tree = ast.parse(stream.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if getattr(node.func, "id", getattr(node.func, "attr", "")) != "setup":
                continue
            for kw in node.keywords:
                if kw.arg is None:
                    self.diagnostics.append("setup.py: dynamic keyword arguments")
                elif kw.arg in ("install_requires", "extras_require"):
                    groups = [kw.value]
                    if kw.arg == "extras_require" and isinstance(kw.value, ast.Dict):
                        groups = kw.value.values
                    for group in groups:
                        if isinstance(group, (ast.Tuple, ast.List)):
                            self.requirements([getattr(item, "value", None) for item in group.elts], "setup.py")
                        else:
                            self.diagnostics.append("setup.py: dynamic dependencies")

    def read(self, path, depth=0, included=False):
        try:
            if depth > 24 or path.is_symlink() or not path.resolve().is_relative_to(self.root):
                raise ValueError("unsafe or deeply nested include")
            path = path.resolve()
            if path in self.seen:
                return
            self.seen.add(path)
            if not path.is_file():
                raise ValueError("missing file")
            if path.name == "setup.py" and not included:
                self.setup(path)
                return
            text = path.read_text(encoding="utf-8-sig")
            if included or path.name not in DEPENDENCY_FILES:
                self.pip(path, text, depth)
            elif path.name in ("pyproject.toml", "Pipfile"):
                self.toml(tomllib.loads(text), path.name)
            elif path.name == "setup.cfg":
                self.cfg(text)
            else:
                self.pip(path, text, depth)
        except (OSError, SyntaxError, ValueError, TypeError, RuntimeError, configparser.Error):
            self.diagnostics.append(f"{path.name}: cannot fully parse dependency declarations")
