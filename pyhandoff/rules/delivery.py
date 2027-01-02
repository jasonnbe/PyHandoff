"""Offline checks for files, declarations and Git delivery evidence."""

import json
import re
import stat
from pathlib import Path, PureWindowsPath

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from ..core.declarations import tomllib
from .git import delivery_snapshot, run_git


DELIVERY = {
    "PH007": "Unresolved resource candidates",
    "PH010": "Git LFS pointer instead of content",
    "PH011": "Empty input file",
    "PH014": "Broken symbolic link",
    "PH104": "Conflicting dependency versions",
    "PH106": "Incompatible Python requirements",
    "PH107": "Local dependency source",
    "PH108": "Direct remote dependency",
    "PH207": "Invalid configuration file",
    "PH303": "Uninitialized Git submodule",
    "PH305": "Staged delivery changes",
    "PH306": "Commits ahead of local upstream reference",
    "PH307": "Unstaged delivery changes",
}

VERIFY = {
    "PH203": "Required environment variable",
    "PH601": "Python interpreter",
    "PH602": "Installed Python distributions",
    "PH603": "Installed package versions",
    "PH604": "External program on PATH",
    "PH605": "Operating system compatibility",
    "PH606": "Python required by installed packages",
    "PH607": "Manual runtime requirements",
    "PH609": "Readable project inputs",
    "PH611": "File checksum",
}


def local_path(root, name):
    """Reject foreign roots, device paths and links before reading local bytes."""
    if not isinstance(name, str) or not name or "\0" in name or ":" in name:
        raise ValueError("Invalid relative path")
    windows = PureWindowsPath(name)
    if windows.anchor or ".." in windows.parts:
        raise ValueError("Outside root")
    path = root
    for part in windows.parts:
        if part.endswith((" ", ".")) or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part):
            raise ValueError("Reserved path")
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("Linked path")
    return path


def add_assets(root, resources, assets):
    seen = set()
    for raw in assets:
        path = local_path(root, raw)
        name = path.relative_to(root).as_posix()
        if name in seen:
            continue
        seen.add(name)
        found = path.is_file()
        if not found and path.exists():
            raise ValueError("--asset requires a regular file")
        resources.append(dict(file=Path(name), line=1, function="--asset", resource=name,
                              anchored=True, origins=(), status="FOUND" if found else "MISSING",
                              reason=None, chdir_line=None, rule=None if found else "PH004",
                              severity="info" if found else "warning"))


def file_problem(path, size):
    if not size:
        return "PH011"
    if size <= 1024:
        data = path.read_bytes().replace(b"\r\n", b"\n")
        if (data.startswith(b"version https://git-lfs.github.com/spec/v1\n")
                and re.search(rb"(?m)^oid sha256:[0-9a-f]{64}$", data)
                and re.search(rb"(?m)^size [0-9]+$", data)):
            return "PH010"
    return None


def conflict(specs):
    """Only flag provably disjoint unconditional PEP 440 constraints."""
    try:
        spec = SpecifierSet(",".join(s for s in specs if s and ";" not in s))
        lower, upper = [], []
        pins = [Version(s.version) for s in spec if s.operator == "==" and not s.version.endswith(".*")]
        if pins:
            return not any(spec.contains(v, prereleases=True) for v in pins)
        for item in spec:
            op, value = item.operator, item.version
            if op in {">", ">="}:
                lower.append((Version(value), op == ">"))
            if op in {"<", "<="}:
                upper.append((Version(value), op == "<="))
        if lower and upper:
            lo, exclusive = max(lower)
            hi, inclusive = min(upper)
            return lo > hi or (lo == hi and (exclusive or not inclusive or not spec.contains(lo, prereleases=True)))
    except ValueError:
        pass
    return False


def inspect_delivery(root, roles, deps, resources, dynamic, git, version):
    findings = []
    seen = set()

    def add(rule, detail, file=None, line=None):
        if (rule, detail) not in seen:
            seen.add((rule, detail))
            findings.append((rule, Path(file) if file else None, line, detail))

    if version["conflict"]:
        add("PH106", version["declared"] or "Python", version["source"])
    for name, requirements in deps["evidence"]["runtime"].items():
        if conflict(requirements):
            add("PH104", name)
    for rule, source in deps["evidence"]["sources"]:
        file, sep, number = source.rpartition(":")
        if not sep or not number.isdigit():
            file, number = source, ""
        add(rule, source, file, int(number) if number else None)
    for item in dynamic:
        if any(c.get("status") == "MISSING" for c in item["candidates"]):
            add("PH007", f'{item["file"]}:{item["line"]} {item["function"]}', item["file"], item["line"])

    inputs = set(roles).union(deps["files"])
    inputs.update(n for n in ("uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock", "environment.yml",
                              ".env.example", ".env.template", ".env.sample") if (root / n).is_file())
    configs = {"pyproject.toml", "Pipfile", "config.json", "settings.json", "config.toml"}
    inspected = set()
    for item in resources:
        name = item.get("local_path", item["resource"])
        if (name, item["status"], item.get("kind")) in inspected:
            continue
        inspected.add((name, item["status"], item.get("kind")))
        if item["status"] == "MISSING":
            try:
                if local_path(root, str(Path(name).parent)).joinpath(Path(name).name).is_symlink():
                    add("PH014", name, item["file"], item["line"])
            except (ValueError, OSError):
                pass
        if item["status"] not in {"FOUND", "CASE_MISMATCH", "CWD_RISK"} or item.get("kind") == "directory":
            continue
        inputs.add(name)
        if name.lower().endswith(".toml"):
            configs.add(name)
        try:
            path = local_path(root, name)
            info = path.stat()
            if stat.S_ISREG(info.st_mode):
                problem = file_problem(path, info.st_size)
                if problem:
                    add(problem, name, item["file"], item["line"])
        except (OSError, ValueError):
            continue
    for name in sorted(configs):
        try:
            path = local_path(root, name)
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            inputs.add(name)
            try:
                text = path.read_text(encoding="utf-8-sig")
                (json.loads if name.endswith(".json") else tomllib.loads)(text)
            except (ValueError, RecursionError):
                add("PH207", name, name)
        except (OSError, ValueError):
            continue
    snapshot = delivery_snapshot(root, git, inputs)
    git["audit"] = snapshot
    for key, rule in (("staged", "PH305"), ("modified", "PH307")):
        for name in snapshot[key] or []:
            add(rule, name, name)
    if git["is_repository"]:
        ahead = run_git(root, ["rev-list", "--count", "@{upstream}..HEAD"])
        if ahead and not ahead.returncode and ahead.stdout.strip().isdigit():
            snapshot["ahead"] = int(ahead.stdout)
            if snapshot["ahead"]:
                add("PH306", str(snapshot["ahead"]))
        if (root / ".gitmodules").is_file():
            entries = run_git(root, ["ls-files", "--stage", "-z", "--", "."])
            if entries and not entries.returncode:
                for record in entries.stdout.split(b"\0"):
                    if record.startswith(b"160000 "):
                        name = record.partition(b"\t")[2].decode("utf8", "replace")
                        try:
                            if not (local_path(root, name) / ".git").exists():
                                add("PH303", name, name)
                        except (ValueError, OSError):
                            pass
    return findings


def checksum(path):
    from hashlib import sha256
    if not path.is_file():
        raise ValueError("Expected a regular file")
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
