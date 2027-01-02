"""Discover Python entry points without traversing virtualenvs or links."""

import fnmatch
import os
from pathlib import Path

from .config import IGNORE_DIRS

SOURCE_TYPES = {".py", ".pyw", ".ipynb", ".pyi"}
DEFAULT_TYPES = {".py", ".pyw", ".ipynb"}


def is_link(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def sibling_modules(root):
    """Recognize local imports in single-file mode without parsing other files."""
    names = set()
    for base in (root, root / "src"):
        if is_link(base) or not base.is_dir():
            continue
        for child in base.iterdir():
            if child.name in IGNORE_DIRS or is_link(child):
                continue
            if child.is_file() and child.suffix.lower() in {".py", ".pyw", ".pyi"}:
                names.add(child.stem)
            elif child.is_dir() and child.name.isidentifier():
                if any((child / name).is_file() for name in ("__init__.py", "__init__.pyi")):
                    names.add(child.name)
    return names


def scan_python_files(project_path, *, exclude=(), stubs=False, notebooks=True):
    if project_path.is_file():
        return [project_path] if project_path.suffix.lower() in SOURCE_TYPES else []
    extensions = DEFAULT_TYPES.copy()
    if stubs:
        extensions.add(".pyi")
    if not notebooks:
        extensions.discard(".ipynb")
    patterns = list(exclude)
    ignore = project_path / ".pyhandoffignore"
    if not is_link(ignore) and ignore.is_file():
        patterns.extend(ignore.read_text(encoding="utf-8-sig").splitlines())
    patterns = [p.strip().rstrip("/") for p in patterns if p.strip() and not p.strip().startswith("#")]

    def ignored(path):
        relative = path.relative_to(project_path).as_posix()
        return is_link(path) or any(
            fnmatch.fnmatchcase(relative if "/" in pat else path.name, pat.lstrip("/"))
            for pat in patterns
        )

    files = []
    for root, dirs, names in os.walk(project_path):
        base = Path(root)
        if "pyvenv.cfg" in names:
            dirs.clear()
            continue
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not ignored(base / d)]
        for name in names:
            path = base / name
            if path.suffix.lower() in extensions and not ignored(path) and path.is_file():
                files.append(path)
    return sorted(files)
