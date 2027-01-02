"""Stable, locale-independent JSON output for automated consumers."""

import json
from pathlib import PurePath
from urllib.parse import quote

from .config import VERSION


def _encode(value):
    if isinstance(value, PurePath):
        return value.as_posix()
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(type(value).__name__)


def report_data(report, elapsed):
    return {
        "schema_version": 1,
        "version": VERSION,
        "target": report["target"],
        "project": report["project_name"],
        "project_root": report.get("project_root", "."),
        "root_marker": report.get("root_marker"),
        "duration_seconds": round(elapsed, 6),
        "files": [path.relative_to(report["project_path"]) for path in report["python_files"]],
        "dependencies": report["dependencies"],
        "dependency_files": sorted(report["dependency_report"]["files"]),
        "dependency_usage": report["dependency_report"]["usage"],
        "core_dependencies": report["dependency_report"]["core"],
        "auxiliary_dependencies": report["dependency_report"]["auxiliary"],
        "dependency_status": report["dependency_report"]["results"],
        "diagnostics": report["dependency_report"]["diagnostics"],
        **({"incremental": report["incremental"]} if "incremental" in report else {}),
        **({"pst": report["pst"]} if "pst" in report else {}),
        "ignored_rules": report["ignored_rules"],
        "project_type": report["project_type"],
        "entry_points": report.get("entry_points", []),
        "python_version": report["python_version"],
        "file_roles": report["file_roles"],
        "delivery": {k: report["git"].get(k) for k in ("commit", "sources", "env_files", "missing_resources")},
        **({"impact": report["impact"]} if "impact" in report else {}),
        "auxiliary_environment": report["environment"].get("auxiliary", {}),
        "git_error": report["git"]["error"],
        **({"delivery_audit": report["git"]["audit"]} if "audit" in report["git"] else {}),
        "resources": report["resources"],
        "dynamic": report["dynamic"],
        "checks": report["checks"],
        "issues": report["issues"],
        "counts": report["counts"],
        "summary": report["summary"],
    }


def json_report(report, elapsed):
    return json.dumps(report_data(report, elapsed), default=_encode, indent=2) + "\n"


def workspace_json(root, results, elapsed):
    """Keep declarations, module namespaces and file locations local to each project."""
    projects = [report_data(report, duration) for report, duration in results]
    data = {
        "schema_version": 1,
        "version": VERSION,
        "workspace": root.name,
        "duration_seconds": round(elapsed, 6),
        "projects": projects,
        "summary": {
            "projects": len(projects),
            "files": sum(len(p["files"]) for p in projects),
            "warnings": sum(p["summary"]["warnings"] for p in projects),
            "errors": sum(p["summary"]["errors"] for p in projects),
            "incomplete": any(p["summary"]["incomplete"] for p in projects),
            "score": round(sum(p["summary"].get("score", 100) for p in projects) / len(projects)) if projects else 100,
        },
    }
    return json.dumps(data, default=_encode, indent=2) + "\n"


def sarif_report(results, workspace):
    from .report import RULE_NAMES
    rules = [{"id": rule, "name": title, "shortDescription": {"text": title}} for rule, title in RULE_NAMES.items()]
    findings = []
    for report, _ in results:
        prefix = report.get("project_root", ".")
        for issue in report["issues"]:
            uri = None
            if issue.get("file"):
                path = PurePath(issue["file"]).as_posix()
                uri = path if prefix in ("", ".") else f"{prefix.rstrip('/')}/{path}"
            finding = {
                "ruleId": issue["rule"],
                "level": "error" if issue["severity"] == "error" else "warning",
                "message": {"text": issue["detail"]},
                "properties": {
                    "severity": issue["severity"],
                    "project_root": prefix,
                    **({"platforms": issue["platforms"]} if issue.get("platforms") else {}),
                },
            }
            if uri:
                finding["locations"] = [{
                    "physicalLocation": {
                        "artifactLocation": {"uri": quote(uri, safe="/")},
                        "region": {"startLine": max(1, issue.get("line") or 1)},
                    }
                }]
            findings.append(finding)
    data = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "PyHandoff", "version": VERSION, "rules": rules}},
            "results": findings,
            "properties": {
                "workspace": PurePath(workspace).name,
                "projects": len(results),
                "score": round(sum(r["summary"].get("score", 100) for r, _ in results) / len(results)) if results else 100,
            },
        }],
    }
    return json.dumps(data, indent=2) + "\n"
