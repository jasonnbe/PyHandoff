import sys
from pathlib import Path
from collections import Counter

from .rules.platform import PLATFORM_RULES
from .rules.delivery import DELIVERY, VERIFY, inspect_delivery
from .check_status import check_results

from .rules.dependencies import (
    find_dependency_files,
    load_dependencies,
    compare_dependencies,
    dependency_usage,
    dependency_scope,
)


# ============================================================
# Rule descriptions
# ============================================================

RULE_NAMES = {
    **DELIVERY, **VERIFY,
    "PARSE": "Source parsing",
    "PH001": "Absolute paths",
    "PH003": "Working directory",
    "PH004": "Missing resources",
    "PH005": "Home directory dependency",
    "PH006": "Missing input directory",
    "PH008": "Resources outside project",
    "PH009": "Filename case mismatch",
    "PH101": "Undeclared dependencies",
    "PH103": "Missing dependency file",
    "PH109": "Standard library name collision",
    "PH201": "Undocumented environment variables",
    "PH202": "Missing environment template",
    "PH204": "Secrets in environment template",
    "PH205": "Tracked environment files",
    "PH301": "Git untracked resources",
    "PH302": "Git ignored resources",
    "PH311": "Source files missing from delivery",
    "PH312": "Resources missing from commit",
    **PLATFORM_RULES,
    "PH501": "External programs",
    "PH502": "Hardcoded network endpoints",
    "PH503": "Database or service dependencies",
    "PH504": "System font dependencies",
    "PH505": "GPU or hardware dependencies",
    "PH506": "Locale or timezone dependencies",
    "PH507": "Absolute program paths",
}


# ============================================================
# Create a standard issue
# ============================================================

def create_issue(
    rule,
    file,
    line,
    detail,
    severity="warning",
    references=None,
    origins=(),
    platforms=None,
    confidence=None,
    cell=None,
    cell_line=None,
):

    return {
        "rule": rule,
        "file": file,
        "line": line,
        "detail": detail,
        "severity": severity,
        "references": references or [],
        "origins": origins,
        **({"cell": cell, "cell_line": cell_line} if cell else {}),
        **({"platforms": platforms, "confidence": confidence} if platforms else {}),
    }


# ============================================================
# Collect dependency inspection results
# ============================================================

def collect_dependencies(
    project_path,
    dependencies,
    project_imports,
    path_imports=None,
    roles=None,
):

    third_party = dependencies["third_party"]
    files = find_dependency_files(project_path)
    usage = dependency_usage(third_party, project_imports, path_imports, roles)
    core = {name for name, refs in usage.items() if not refs or refs[0]["scope"] == "core"}
    diagnostics = []
    issues = []
    results = {}
    complete = True
    constraints = {}
    evidence = dict(runtime={}, sources=[])
    declared = set()
    if files:
        declared, complete = load_dependencies(files, diagnostics, constraints, evidence)
    if files and third_party:
        results = compare_dependencies(third_party, declared, complete)
        for module in sorted(core):
            if results[module] == "UNDECLARED":
                refs = usage[module]
                issues.append(create_issue("PH101", refs[0]["file"] if refs else None,
                                           None, module, references=refs))
    elif core:
        issues.append(create_issue("PH103", None, None, ", ".join(sorted(core))))

    auxiliary = [
        {"module": name, "status": results.get(name, "NO_FILE"), "references": usage[name]}
        for name in sorted(third_party - core) if results.get(name) != "DECLARED"
    ]
    return {
        "files": files, "results": results, "issues": issues, "complete": complete,
        "evidence": evidence, "declared": declared, "constraints": constraints, "diagnostics": diagnostics, "usage": usage, "core": core, "auxiliary": auxiliary,
    }


# ============================================================
# Build unified inspection report
# ============================================================

def build_report(
    project_path,
    python_files,
    project_imports,
    dependencies,
    path_issues,
    resources,
    git_report,
    errors,
    environment_report,
    platform_issues=(),
    target="all",
    dynamic=(),
    metrics=None,
    ignored=(),
    path_imports=None,
    roles=None,
    dependency_report=None,
    delivery=False,
    version=None,
):

    issues = []

    # ========================================================
    # Dependency inspection
    # ========================================================

    dependency_report = dependency_report or collect_dependencies(
        project_path,
        dependencies,
        project_imports,
        path_imports, roles,
    )

    issues.extend(dependency_report["issues"])
    roles = roles or {p.relative_to(project_path).as_posix(): dependency_scope(p.relative_to(project_path))
             for p in python_files}
    for name in roles:
        path = Path(name)
        if path.suffix.lower() not in {".py", ".pyw"}:
            continue
        parts = path.parts[1:] if path.parts[0] == "src" else path.parts
        module = path.stem if len(parts) == 1 else parts[0] if len(parts) == 2 and path.stem == "__init__" else None
        if module in sys.stdlib_module_names:
            issues.append(create_issue("PH109", path, None, module))
    for name in git_report.get("env_files", ()):
        issues.append(create_issue("PH205", Path(name), None, name))
    for source in git_report.get("sources", ()):
        issues.append(create_issue("PH311", Path(source["file"]), None, source["file"]))


    # ========================================================
    # PH001 - Hardcoded absolute paths
    # ========================================================

    for item in path_issues:

        issues.append(
            create_issue(
                rule=item["rule"],
                file=item["file"],
                line=item["line"],
                detail=item["path"],
                origins=item.get("origins", ()),
                cell=item.get("cell"), cell_line=item.get("cell_line"),
            )
        )

    # ========================================================
    # PH003 / PH004 - Resources
    # ========================================================

    for item in resources:

        if item["rule"] is None:
            continue

        issues.append(
            create_issue(
                rule=item["rule"],
                file=item["file"],
                line=item["line"],
                detail=(item["resource"] + " → " + item["local_path"]
                        if item["rule"] == "PH009" else item["resource"]),
                origins=item.get("origins", ()),
                cell=item.get("cell"), cell_line=item.get("cell_line"),
            )
        )

    # ========================================================
    # PH201 / PH202 - Environment variables
    # ========================================================

    issues.extend(
        environment_report["issues"]
    )

    # ========================================================
    # PH301 / PH302 - Git inspection
    # ========================================================

    for item in git_report["resources"]:

        if item["rule"] is None:
            continue

        references = item.get(
            "references",
            []
        )

        first_reference = (
            references[0] if references else {}
        )

        issues.append(
            create_issue(
                rule=item["rule"],
                file=first_reference.get("file"),
                line=first_reference.get("line"),
                detail=item["resource"],
                references=references,
            )
        )

    # ========================================================
    # Platform compatibility
    # ========================================================

    programs = {}
    for item in platform_issues:
        if item["rule"] != "PH501":
            issues.append(create_issue(**item))
            continue
        program = item["detail"]
        if program not in programs:
            programs[program] = create_issue(**item)
        issue = programs[program]
        issue["platforms"] = sorted(set(issue["platforms"]).union(item["platforms"]))
        if item["confidence"] == "high":
            issue["confidence"] = "high"
        issue["references"].append({
            "file": item["file"], "line": item["line"], "platforms": item["platforms"],
        })
    issues.extend(programs.values())

    # ========================================================
    # Source analysis errors
    # ========================================================

    for file_path, message in errors:

        issues.append(
            create_issue(
                rule="PARSE",
                file=file_path,
                line=None,
                detail=message,
                severity="error",
            )
        )

    # ========================================================
    # Count issues
    # ========================================================

    if delivery:
        for rule, file, line, detail in inspect_delivery(
                project_path, roles, dependency_report, resources, dynamic, git_report, version):
            issues.append(create_issue(rule, file, line, detail))
    names = {k: v for k, v in RULE_NAMES.items() if k not in VERIFY and (delivery or k not in DELIVERY)}
    if not git_report.get("commit"):
        names.pop("PH312")
    for code in ignored:
        names.pop(code, None)
    issues = [issue for issue in issues if issue["rule"] not in ignored]
    counts = Counter(
        issue["rule"]
        for issue in issues
    )

    checks = check_results(names, issues, len(project_imports), errors, dynamic,
                           resources, git_report, dependency_report, environment_report, metrics)
    severities = Counter(issue["severity"] for issue in issues)
    warnings, error_count = severities["warning"], severities["error"]
    statuses = Counter(check["status"] for check in checks)
    passed, skipped = statuses["PASS"], statuses["SKIP"]
    partial = sum(check["coverage"] == "PARTIAL" for check in checks)
    runtime_calls = sum(item["reason"] == "RUNTIME_CODE" for item in dynamic)
    incomplete = bool(partial or skipped or runtime_calls or error_count)
    score = max(0, min(100, 100 - 25 * error_count - 5 * warnings - 2 * partial - 3 * skipped - (5 if runtime_calls else 0)))
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D" if score >= 40 else "F"

    # ========================================================
    # Final status
    # ========================================================

    if error_count:

        status = "ERRORS DETECTED"

    elif warnings:

        status = "REVIEW REQUIRED"

    elif skipped or incomplete:

        status = "INCOMPLETE"

    else:

        status = "CHECKS PASSED"

    # ========================================================
    # Final report
    # ========================================================

    return {
        "target": target,
        "project_path": project_path,
        "file_roles": roles,
        "ignored_rules": sorted(set(ignored)),
        "project_type": project_type(roles, dependency_report["core"]),
        "project_name": project_path.name or str(project_path),
        "python_files": python_files,
        "project_imports": project_imports,
        "dependencies": dependencies,
        "dependency_report": dependency_report,
        "path_issues": path_issues,
        "resources": resources,
        "dynamic": dynamic,
        "environment": environment_report,
        "git": git_report,
        "issues": issues,
        "counts": counts,
        "checks": checks,

        "summary": {
            "passed": passed,
            "partial": partial,
            "not_applicable": statuses["N/A"],
            "runtime_calls": runtime_calls,
            "auxiliary_dependencies": len(dependency_report["auxiliary"]),
            "warnings": warnings,
            "errors": error_count,
            "skipped": skipped,
            "incomplete": incomplete,
            "status": status,
            "score": score,
            "grade": grade,
        },
    }

def project_type(roles, imports):
    if imports & {"django", "fastapi", "flask", "starlette", "sanic"}:
        return "web"
    if imports & {"pygame", "arcade", "panda3d", "pyglet"}:
        return "game"
    if imports & {"torch", "tensorflow", "keras", "sklearn", "jax"}:
        return "machine_learning"
    if roles and all(name.endswith(".ipynb") for name in roles):
        return "notebook"
    if any(name.endswith("/__init__.py") and role == "core" for name, role in roles.items()):
        return "library"
    return "script"
