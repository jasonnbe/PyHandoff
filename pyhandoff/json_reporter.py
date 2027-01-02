"""Stable, locale-independent JSON output for automated consumers."""

import json
from pathlib import PurePath

from .config import VERSION


def _encode(value):
    if isinstance(value, PurePath):
        return value.as_posix()
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(type(value).__name__)


def json_report(report, elapsed):
    data = {
        "schema_version": 1,
        "version": VERSION,
        "target": report["target"],
        "project": report["project_name"],
        "duration_seconds": round(elapsed, 6),
        "files": [path.relative_to(report["project_path"]) for path in report["python_files"]],
        "dependencies": report["dependencies"],
        "dependency_files": sorted(report["dependency_report"]["files"]),
        "dependency_usage": report["dependency_report"]["usage"],
        "core_dependencies": report["dependency_report"]["core"],
        "auxiliary_dependencies": report["dependency_report"]["auxiliary"],
        "dependency_status": report["dependency_report"]["results"],
        "diagnostics": report["dependency_report"]["diagnostics"],
        "git_error": report["git"]["error"],
        "resources": report["resources"],
        "dynamic": report["dynamic"],
        "checks": report["checks"],
        "issues": report["issues"],
        "counts": report["counts"],
        "summary": report["summary"],
    }
    return json.dumps(data, default=_encode, indent=2) + "\n"
