"""Discover Python entry points without traversing virtualenvs or links."""

import fnmatch
import os
from pathlib import Path

from .config import IGNORE_DIRS
from .core.declarations import DEPENDENCY_FILES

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


def exclusion_filter(project_path, exclude):
    patterns = list(exclude)
    ignore = project_path / ".pyhandoffignore"
    if not is_link(ignore) and ignore.is_file():
        try:
            patterns.extend(ignore.read_text(encoding="utf-8-sig").splitlines())
        except (OSError, UnicodeError):
            pass
    patterns = [p.strip().rstrip("/") for p in patterns if p.strip() and not p.strip().startswith("#")]

    def ignored(path):
        relative = path.relative_to(project_path).as_posix()
        return is_link(path) or any(
            fnmatch.fnmatchcase(relative if "/" in pat else path.name, pat.lstrip("/"))
            for pat in patterns
        )

    return ignored


def record_marker(markers, base, names, root):
    """Use the same declaration layouts as the dependency checker."""
    for name in (*DEPENDENCY_FILES, "requirements.in"):
        if name in names and not is_link(base / name) and (base / name).is_file():
            markers[base] = name
            return
    for name in sorted(names):
        if base != root and base.name == "requirements" and name.endswith((".txt", ".in")):
            owner = base.parent
        elif name.startswith(("requirements-", "requirements_")) and name.endswith(".txt"):
            owner = base
        else:
            continue
        if not is_link(base / name) and (base / name).is_file():
            markers.setdefault(owner, (base / name).relative_to(owner).as_posix())
            return


def scan_python_files(project_path, *, exclude=(), stubs=False, notebooks=True, markers=None):
    if project_path.is_file():
        return [project_path] if project_path.suffix.lower() in SOURCE_TYPES else []
    extensions = DEFAULT_TYPES.copy()
    if stubs:
        extensions.add(".pyi")
    if not notebooks:
        extensions.discard(".ipynb")
    ignored = exclusion_filter(project_path, exclude)
    files = []
    for root, dirs, names in os.walk(project_path):
        base = Path(root)
        if "pyvenv.cfg" in names:
            dirs.clear()
            continue
        if markers is not None:
            record_marker(markers, base, names, project_path)
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not ignored(base / d)]
        for name in names:
            path = base / name
            if path.suffix.lower() in extensions and not ignored(path) and path.is_file():
                files.append(path)
    return sorted(files)


def detect_projects(root, files, markers, exclude=()):
    """Partition a container into independent projects using the selected sources only."""

    # Look for a package beside entry scripts, or a src/package layout.
    # A lone arbitrary subdirectory isn't enough evidence to change the root.
    scripts = {p.parent for p in files if p.suffix in {".py", ".pyw"} and p.stem != "__init__"}
    packages = {p.parent for p in files if p.name == "__init__.py"}
    candidates = markers.copy()
    for package in packages:
        if package == root or package.parent in packages:
            continue
        parent = package.parent
        if parent.name == "src" and parent != root:
            candidates.setdefault(parent.parent, "src layout")
        elif parent in scripts or parent.name == package.name:
            candidates.setdefault(parent, "package layout")

    # Prefer the outermost established project over nested examples and fixtures.
    if root in candidates:
        # Preserve the parent for fixtures and loose requirements files. Split only
        # independent, packaged children with their own build metadata.
        independent = {base: marker for base, marker in markers.items()
                       if base != root and marker in {"pyproject.toml", "setup.py", "setup.cfg"}
                       and not any(
                           part.lower() in {"tests", "test", "fixtures", "example", "examples", "docs", "doc", "tools", "benchmark", "benchmarks", "samples", "demos"}
                           for part in base.relative_to(root).parts)
                       and (base in scripts or any(p.parent in {base, base / "src"} for p in packages))}
        if not independent:
            return [(root, files, candidates[root])]
        candidates = {root: candidates[root], **independent}
    if not candidates:
        return [(root, files, candidates.get(root))] if files else []

    owners = {root: root}
    groups = {}
    for file in files:
        base = root
        for part in file.relative_to(root).parts[:-1]:
            child = base / part
            if child not in owners:
                owner = owners[base]
                if owner == root and child in candidates:
                    owner = child
                owners[child] = owner
            base = child
        groups.setdefault(owners[base], []).append(file)

    projects = []
    for base, members in sorted(groups.items()):
        if base != root and (exclude or (base / ".pyhandoffignore").is_file()):
            # Apply project-local ignores without reintroducing container exclusions.
            ignored = exclusion_filter(base, exclude)
            members = [p for p in members if not ignored(p) and not any(
                ignored(parent) for parent in p.parents[:len(p.relative_to(base).parts) - 1]
            )]
        if members:
            projects.append((base, members, candidates.get(base)))
    return projects
