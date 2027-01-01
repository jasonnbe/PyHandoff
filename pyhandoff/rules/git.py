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

def run_git(project_path, arguments):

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
            capture_output=True,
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

def is_git_ignored(project_path, relative_path):

    result = run_git(
        project_path,
        [
            "check-ignore",
            "--quiet",
            "--",
            relative_path,
        ]
    )

    if result is None:
        return None

    if result.returncode == 0:
        return True

    if result.returncode == 1:
        return False

    return None


# ============================================================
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

        # Missing and unverified files are not checked here
        if status not in {"FOUND", "CWD_RISK"}:
            continue

        resource_path = resource["resource"]

        # Resource only found relative to the source directory
        if status == "CWD_RISK":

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
# Inspect individual resource Git status
# ============================================================

def inspect_git_resource(
    project_path,
    resource_path,
    tracked_files
):

    # Git tracked resource
    if resource_path in tracked_files:

        return {
            "rule": None,
            "status": "TRACKED",
            "severity": "info",
        }

    ignored = is_git_ignored(
        project_path,
        resource_path
    )

    # PH302 - Ignored resource
    if ignored is True:

        return {
            "rule": "PH302",
            "status": "IGNORED",
            "severity": "warning",
        }

    # PH301 - Untracked resource
    if ignored is False:

        return {
            "rule": "PH301",
            "status": "UNTRACKED",
            "severity": "warning",
        }

    # Git status could not be verified
    return {
        "rule": None,
        "status": "UNVERIFIED",
        "severity": "info",
    }


# ============================================================
# Main Git inspection
# ============================================================

def inspect_git(project_path, resources):

    report = {
        "git_installed": False,
        "is_repository": False,
        "tracked_count": 0,
        "resources": [],
        "error": None,
    }

    # Check Git availability
    if not is_git_installed():

        report["error"] = "GIT_NOT_INSTALLED"

        return report

    report["git_installed"] = True

    # Check Git repository
    if not is_git_repository(project_path):

        report["error"] = "REPOSITORY_UNAVAILABLE"

        return report

    report["is_repository"] = True

    # Get tracked files
    tracked_files = get_tracked_files(
        project_path
    )

    if tracked_files is None:

        report["error"] = "GIT_COMMAND_FAILED"

        return report

    report["tracked_count"] = len(tracked_files)

    # Collect local resources
    grouped_resources = collect_git_resources(
        project_path,
        resources
    )

    # Inspect individual resources
    for resource_path in sorted(
        grouped_resources,
        key=str.lower
    ):

        result = inspect_git_resource(
            project_path,
            resource_path,
            tracked_files
        )

        result["resource"] = resource_path

        result["references"] = grouped_resources[
            resource_path
        ]

        report["resources"].append(result)

    return report