import os
import shutil
import subprocess

from pathlib import Path


# ============================================================
# PH301 - Untracked resources
# PH302 - Ignored resources
# ============================================================

GIT_TIMEOUT = 15


# ============================================================
# Check Git availability
# ============================================================

def is_git_installed():

    return shutil.which("git") is not None


# ============================================================
# Execute read-only Git commands
# ============================================================

def run_git(project_path, arguments, *, data=None):

    git_executable = shutil.which("git")

    if git_executable is None:
        return None

    try:

        result = subprocess.run(
            [
                git_executable,
                "--no-optional-locks",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.untrackedCache=false",
                "-C",
                str(project_path),
                *arguments,
            ],
            capture_output=True, input=data,
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0"),
            timeout=GIT_TIMEOUT,
            check=False,
            shell=False,
        )

        return result

    except (
        FileNotFoundError,
        PermissionError,
        subprocess.TimeoutExpired,
        OSError
    ):
        return None


# ============================================================
# Check whether the project is a Git working tree
# ============================================================

def is_git_repository(project_path):

    result = run_git(
        project_path,
        ["rev-parse", "--is-inside-work-tree"]
    )

    if result is None:
        return False

    if result.returncode != 0:
        return False

    return result.stdout.strip() == b"true"


# ============================================================
# Read NUL-separated Git file names
# ============================================================

def parse_git_files(output):

    files = set()

    for item in output.split(b"\0"):

        if not item:
            continue

        file_name = item.decode(
            "utf-8",
            errors="surrogateescape"
        )

        files.add(file_name)

    return files


# ============================================================
# Get Git tracked files
# ============================================================

def get_tracked_files(project_path):

    result = run_git(
        project_path,
        ["ls-files", "--cached", "-z", "--", "."]
    )

    if result is None or result.returncode != 0:
        return None

    return parse_git_files(result.stdout)


# ============================================================
# Check whether a resource is ignored
# ============================================================

def ignored_paths(project_path, paths):
    if not paths:
        return set()
    data = b"".join(("./" + path).encode("utf8", "surrogateescape") + b"\0" for path in sorted(paths))
    result = run_git(project_path, ["check-ignore", "-z", "--stdin"], data=data)
    if result is None or result.returncode not in (0, 1):
        return None
    return {name.removeprefix("./") for name in parse_git_files(result.stdout)}


def commit_files(root, revision):
    result = run_git(root, ["rev-parse", "--verify", "--end-of-options", revision + "^{commit}"])
    if not result or result.returncode:
        raise ValueError("Cannot resolve local Git commit")
    commit = result.stdout.strip().decode("ascii")
    result = run_git(root, ["ls-tree", "-rz", "--name-only", commit, "--", "."])
    if not result or result.returncode:
        raise ValueError("Cannot read local Git tree")
    return commit, parse_git_files(result.stdout)


def private_env(name):
    base = Path(name).name.casefold()
    return base == ".env" or (base.startswith(".env.") and not
        set(base.split(".")[2:]) & {"example", "sample", "template", "dist", "defaults", "exampleenv"})


# Normalize project resource paths
# ============================================================

def normalize_resource_path(project_path, resource):

    try:

        project_root = project_path.resolve()

        candidate = Path(
            os.path.normpath(
                project_root / resource
            )
        )

        # Keep paths inside the project directory
        if not candidate.is_relative_to(project_root):
            return None

        # Skip symlinks resolving outside the project
        resolved = candidate.resolve()

        if not resolved.is_relative_to(project_root):
            return None

        if not candidate.is_file():
            return None

        relative_path = candidate.relative_to(
            project_root
        )

        return relative_path.as_posix()

    except (
        OSError,
        ValueError,
        RuntimeError
    ):
        return None


# ============================================================
# Collect existing resource references
# ============================================================

def collect_git_resources(project_path, resources):

    grouped = {}

    for resource in resources:

        status = resource["status"]

        # Git tracks files. Even a directory with a cwd or spelling issue is not a file.
        if resource.get("kind") == "directory":
            continue
        if status not in {"FOUND", "CWD_RISK", "CASE_MISMATCH"}:
            continue

        resource_path = resource.get("local_path", resource["resource"])

        # Resource only found relative to the source directory
        if status == "CWD_RISK" and "local_path" not in resource:

            resource_path = (
                resource["file"].parent / resource_path
            )

        normalized_path = normalize_resource_path(
            project_path,
            resource_path
        )

        if normalized_path is None:
            continue

        reference = {
            "file": resource["file"],
            "line": resource["line"],
            "function": resource["function"],
        }

        grouped.setdefault(
            normalized_path,
            []
        ).append(reference)

    return grouped


# ============================================================
def inspect_git(project_path, resources, python_files=(), revision=None):
    report = dict(git_installed=is_git_installed(), is_repository=False, tracked_count=0,
                  resources=[], error=None, sources=[], env_files=[], commit=None,
                  missing_resources=[], source_count=len(python_files))
    if revision is not None:
        report["commit"], delivered = commit_files(project_path, revision)
    if not report["git_installed"]:
        report["error"] = "GIT_NOT_INSTALLED"
        return report
    if not is_git_repository(project_path):
        report["error"] = "REPOSITORY_UNAVAILABLE"
        return report
    report["is_repository"] = True
    tracked = get_tracked_files(project_path)
    if tracked is None:
        report["error"] = "GIT_COMMAND_FAILED"
        return report
    if revision is None:
        delivered = tracked
    report["tracked_count"] = len(tracked)
    report["env_files"] = sorted(path for path in delivered if private_env(path))
    sources = {p.relative_to(project_path).as_posix() for p in python_files}
    grouped = collect_git_resources(project_path, resources)
    ignored = ignored_paths(project_path, (sources | grouped.keys()) - tracked)

    def status(name):
        if name in tracked:
            return "TRACKED"
        if ignored is None:
            return "UNVERIFIED"
        return "IGNORED" if name in ignored else "UNTRACKED"

    report["sources"] = [dict(file=name, status=status(name)) for name in sorted(sources - delivered)]
    for name, refs in sorted(grouped.items()):
        state = status(name)
        rule = {"UNTRACKED": "PH301", "IGNORED": "PH302"}.get(state)
        if revision is not None and name not in delivered:
            report["missing_resources"].append(name)
            rule = "PH312"
        report["resources"].append(dict(resource=name, references=refs, status=state,
                                        severity="warning" if rule else "info", rule=rule))
    return report


def delivery_snapshot(root, report, inputs):
    """Compare selected inputs with a commit and the index, without checking out files."""
    result = dict(commit=report["commit"], error=report["error"], missing=None,
                  staged=None, modified=None, tracked_env=report["env_files"])
    if result["error"]:
        return result
    try:
        commit, files = commit_files(root, report["commit"] or "HEAD")
    except ValueError:
        result["error"] = "NO_READABLE_COMMIT"
        return result
    result.update(commit=commit, missing=sorted(inputs - files))
    for key, args in (
        ("staged", ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--relative",
                    "--name-only", "-z", "--no-renames", "HEAD", "--", "."]),
        ("modified", ["ls-files", "--modified", "-z", "--", "."]),
    ):
        query = run_git(root, args)
        if query is not None and query.returncode == 0:
            result[key] = sorted(inputs.intersection(parse_git_files(query.stdout)))
        else:
            result["error"] = "GIT_COMMAND_FAILED"
    return result
