from collections import Counter

from .rules.platform import PLATFORM_RULES

from .rules.dependencies import (
    find_dependency_files,
    load_dependencies,
    compare_dependencies,
    find_module_usage,
)


# ============================================================
# Rule descriptions
# ============================================================

RULE_NAMES = {
    "PH001": "Absolute paths",
    "PH003": "Working directory",
    "PH004": "Missing resources",
    "PH101": "Undeclared dependencies",
    "PH103": "Missing dependency file",
    "PH201": "Undocumented environment variables",
    "PH202": "Missing environment template",
    "PH301": "Git untracked resources",
    "PH302": "Git ignored resources",
    **PLATFORM_RULES,
    "PH501": "External programs",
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
):

    third_party = dependencies["third_party"]

    files = find_dependency_files(project_path)

    issues = []
    diagnostics = []
    results = {}

    complete = True

    # No third-party dependencies
    if not third_party:

        return {
            "files": files,
            "results": results,
            "issues": issues,
            "complete": True,
            "diagnostics": diagnostics,
        }

    # PH103 - Missing dependency declaration file
    if not files:

        issues.append(
            create_issue(
                rule="PH103",
                file=None,
                line=None,
                detail=", ".join(sorted(third_party)),
            )
        )

        return {
            "files": files,
            "results": results,
            "issues": issues,
            "complete": True,
            "diagnostics": diagnostics,
        }

    declared, complete = load_dependencies(files, diagnostics)

    # Compare dependencies
    results = compare_dependencies(
        third_party,
        declared,
        complete,
    )

    # PH101 - Undeclared dependencies
    for module, status in results.items():

        if status != "UNDECLARED":
            continue

        used_files = find_module_usage(
            module,
            project_imports,
        )

        issues.append(
            create_issue(
                rule="PH101",
                file=used_files[0] if used_files else None,
                line=None,
                detail=module,
                references=[
                    {
                        "file": file,
                        "line": None,
                    }
                    for file in used_files
                ],
            )
        )

    return {
        "files": files,
        "results": results,
        "issues": issues,
        "complete": complete,
        "diagnostics": diagnostics,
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
):

    issues = []

    # ========================================================
    # Dependency inspection
    # ========================================================

    dependency_report = collect_dependencies(
        project_path,
        dependencies,
        project_imports,
    )

    issues.extend(
        dependency_report["issues"]
    )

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
                detail=item["resource"],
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

    counts = Counter(
        issue["rule"]
        for issue in issues
    )

    source_incomplete = bool(errors)
    uncertain_rules = set()
    for item in dynamic:
        if item["reason"] == "RUNTIME_CODE":
            source_incomplete = True
        elif item["reason"] == "DYNAMIC_IMPORT":
            uncertain_rules.update(("PH101/103", "PH401", "PH402"))
        elif item["reason"] == "DYNAMIC_COMMAND":
            uncertain_rules.update(("PH403", "PH405", "PH501", "PH507"))
        else:
            uncertain_rules.update(("PH003", "PH004", "PH301", "PH302"))

    resource_unverified = any(
        item["status"] == "UNVERIFIED"
        for item in resources
    )

    git_unverified = any(
        item["status"] == "UNVERIFIED"
        for item in git_report["resources"]
    )

    git_skipped = git_report["error"] is not None

    environment_incomplete = (
        not environment_report["complete"]
    )

    # ========================================================
    # Inspection check registry
    # ========================================================

    checks = []

    def add_check(
        title,
        count,
        rule,
        skipped=False,
        incomplete=False,
    ):

        incomplete = incomplete or rule in uncertain_rules
        if skipped:
            status = "SKIP"

        elif count > 0:
            status = "WARN"

        elif incomplete:
            status = "SKIP"

        else:
            status = "PASS"

        # Only append once
        checks.append({
            "rule": rule,
            "title": title,
            "status": status,
            "count": count,
            "incomplete": incomplete,
        })

    # ========================================================
    # Register inspection groups
    # ========================================================

    # PH101 / PH103
    add_check(
        title="Dependency declarations",
        count=counts["PH101"] + counts["PH103"],
        rule="PH101/103",
        incomplete=(
            not dependency_report["complete"]
            or source_incomplete
        ),
    )

    # PH001
    add_check(
        title=RULE_NAMES["PH001"],
        count=counts["PH001"],
        rule="PH001",
        incomplete=source_incomplete,
    )

    # PH003
    add_check(
        title=RULE_NAMES["PH003"],
        count=counts["PH003"],
        rule="PH003",
        incomplete=(
            source_incomplete
            or resource_unverified
        ),
    )

    # PH004
    add_check(
        title=RULE_NAMES["PH004"],
        count=counts["PH004"],
        rule="PH004",
        incomplete=(
            source_incomplete
            or resource_unverified
        ),
    )

    # PH201 / PH202
    add_check(
        title="Environment configuration",
        count=counts["PH201"] + counts["PH202"],
        rule="PH201/202",
        incomplete=(
            source_incomplete
            or environment_incomplete
        ),
    )

    # PH301 / PH302
    for rule in ("PH301", "PH302"):

        add_check(
            title=RULE_NAMES[rule],
            count=counts[rule],
            rule=rule,
            skipped=git_skipped,
            incomplete=(
                source_incomplete
                or git_unverified
            ),
        )

    # PH401 / PH402 / PH403 / PH405 / PH407
    for rule, title in PLATFORM_RULES.items():
        add_check(title, counts[rule], rule, incomplete=source_incomplete)

    for rule in ("PH501", "PH507"):
        add_check(RULE_NAMES[rule], counts[rule], rule, incomplete=source_incomplete)

    # ========================================================
    # Summary statistics
    # ========================================================

    warnings = sum(
        issue["severity"] == "warning"
        for issue in issues
    )

    error_count = sum(
        issue["severity"] == "error"
        for issue in issues
    )

    passed = sum(
        check["status"] == "PASS"
        for check in checks
    )

    skipped = sum(
        check["status"] == "SKIP"
        for check in checks
    )

    incomplete = any(
        check["incomplete"]
        for check in checks
    )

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
            "warnings": warnings,
            "errors": error_count,
            "skipped": skipped,
            "incomplete": incomplete,
            "status": status,
        },
    }
