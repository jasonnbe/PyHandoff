"""Per-rule coverage. A finding and an analysis gap can coexist."""

from collections import Counter, defaultdict

from .core.readers import DIRECTORY_READERS
from .rules.dependencies import dependency_scope


def check_results(names, issues, files, errors, dynamic, resources, git, deps, env, metrics):
    metrics = metrics or Counter()
    gaps = defaultdict(Counter)
    targets = {}
    skipped = {}
    counts = defaultdict(Counter)
    for issue in issues:
        counts[issue["rule"]][issue["severity"]] += 1

    def gap(rules, reason, number=1):
        if number:
            for rule in rules:
                gaps[rule][reason] += number

    failed = len({path for path, _ in errors})
    runtime_paths = 0
    runtime_dirs = 0
    for item in dynamic:
        reason = item["reason"]
        if reason == "RUNTIME_CODE":
            # An opaque code block is a project diagnostic, not a failed file parse.
            continue
        if reason == "DYNAMIC_IMPORT":
            gap(("PH401", "PH402"), reason)
            if dependency_scope(item["file"]) == "core":
                gap(("PH101" if deps["files"] else "PH103",), reason)
        elif reason == "DYNAMIC_COMMAND":
            gap(("PH403", "PH405", "PH501", "PH507"), reason)
        else:
            runtime_paths += 1
            if item["function"] in DIRECTORY_READERS or item["function"] == "Path.iterdir":
                runtime_dirs += 1
                gap(("PH003", "PH006", "PH406"), reason)
            else:
                gap(("PH003", "PH004", "PH301", "PH302", "PH406"), reason)

    targets["PH001"] = ("expressions", metrics.get("expressions", sum(counts["PH001"].values())))
    gap(("PH001",), "UNKNOWN_EXPRESSION", metrics.get("unknown_expressions", 0))
    for item in resources:
        if item["status"] == "UNVERIFIED":
            rules = ("PH003", "PH006") if item.get("kind") == "directory" else ("PH003", "PH004", "PH301", "PH302")
            gap(rules, item["reason"] or "UNVERIFIED")
    for rule in ("PH008", "PH009"):
        gap((rule,), "DYNAMIC_PATH", runtime_paths)
        for item in resources:
            if item["status"] == "UNVERIFIED" and item["reason"] != "OUTSIDE_PROJECT":
                gap((rule,), item["reason"] or "UNVERIFIED")
    for rule in ("PH003", "PH008", "PH009"):
        targets[rule] = ("resources", len(resources) + runtime_paths)
    directories = sum(r.get("kind") == "directory" for r in resources) + runtime_dirs
    targets["PH006"] = ("directories", directories)
    targets["PH004"] = ("resources", len(resources) + runtime_paths - directories)
    for rule in ("PH301", "PH302"):
        targets[rule] = ("resources", len(git["resources"]))
        if git["error"] and targets["PH004"][1]:
            skipped[rule] = git["error"]
        else:
            gap((rule,), "GIT_UNVERIFIED", sum(r["status"] == "UNVERIFIED" for r in git["resources"]))

    targets["PH205"] = ("files", git["tracked_count"] if not git["error"] else 0)
    targets["PH311"] = ("files", git.get("source_count", files) if not git["error"] else 0)
    if git["error"] and git["error"] not in {"REPOSITORY_UNAVAILABLE", "GIT_NOT_INSTALLED"}:
        skipped["PH205"] = skipped["PH311"] = git["error"]
    if "PH312" in names:
        targets["PH312"] = targets["PH301"]
        gaps["PH312"].update(gaps["PH301"])
        if git["error"]:
            skipped["PH312"] = git["error"]

    core = deps["core"]
    targets["PH101"] = ("modules", len(core) if deps["files"] else 0)
    targets["PH103"] = ("modules", len(core))
    if not deps["complete"]:
        gap(("PH101",), "DEPENDENCY_DECLARATION", sum(
            deps["results"].get(name) == "UNVERIFIED" for name in core
        ))

    required = {name for name, item in env["variables"].items() if item["requirement"] != "OPTIONAL"}
    targets["PH201"] = ("variables", len(required) if env["templates"] else 0)
    targets["PH202"] = ("variables", len(required))
    targets["PH204"] = ("templates", len(env["templates"]))
    gap(("PH204",), "ENV_TEMPLATE", env.get("unreadable_templates", 0))
    if not env["complete"]:
        gap(("PH201",), "ENV_TEMPLATE", len(required - env["declared"]))
    gap(("PH201" if env["templates"] else "PH202",), "UNKNOWN_KEY", metrics.get("unknown_keys", 0))

    for rule in ("PH403", "PH501", "PH507"):
        targets[rule] = ("commands", metrics.get("commands", 0))

    if "audit" in git:
        snapshot = git["audit"]
        for rule in ("PH303", "PH305", "PH306", "PH307"):
            if git["error"]:
                skipped[rule] = git["error"]
            elif rule == "PH306" and "ahead" not in snapshot:
                skipped[rule] = "NO_UPSTREAM"
            elif rule in {"PH305", "PH307"} and snapshot["error"]:
                skipped[rule] = snapshot["error"]
            targets[rule] = ("projects", 1)
        for rule in ("PH010", "PH011", "PH014"):
            targets[rule] = ("resources", len(resources))
        for rule in ("PH104", "PH107", "PH108"):
            targets[rule] = ("files", len(deps["files"]))
            if not deps["complete"]:
                gap((rule,), "DEPENDENCY_DECLARATION")
        targets["PH106"] = ("projects", 1)
        targets["PH207"] = ("projects", 1)
        targets["PH007"] = ("resources", runtime_paths)
    checks = []
    for rule, title in names.items():
        severity = "ERROR" if counts[rule]["error"] else "WARN" if counts[rule]["warning"] else None
        count = sum(counts[rule].values())
        unit, inspected = targets.get(rule, ("files", files))
        reasons = gaps[rule]
        if failed and rule not in skipped and rule not in {"PH109", "PH205", "PH311"}:
            # A file that could not be read may contain relevant inputs for any source rule.
            reasons["SOURCE_ERROR"] = failed
        if rule in skipped:
            coverage = "SKIP"
            reasons = Counter({skipped[rule]: 1})
        elif reasons:
            coverage = "PARTIAL"
        elif not inspected and not count:
            coverage = "N/A"
        else:
            coverage = "COMPLETE"
        # Percentages only make sense when gaps and inspections use the same unit.
        rate = None
        if coverage == "COMPLETE":
            rate = 100.0
        elif (coverage == "PARTIAL" and inspected and not failed
              and rule in {"PH001", "PH003", "PH004", "PH006", "PH008", "PH009"}):
            rate = round(100 * (inspected - sum(reasons.values())) / inspected, 2)
        checks.append({
            "coverage_percent": rate,
            "rule": rule, "title": title, "count": count,
            "status": severity or ("PASS" if coverage == "COMPLETE" else coverage),
            "severity": severity, "coverage": coverage,
            "incomplete": coverage in {"PARTIAL", "SKIP"},
            "unit": unit, "inspected": inspected, "analyzed_files": files if coverage != "SKIP" else 0,
            "unresolved": 0 if coverage == "SKIP" else sum(reasons.values()),
            "reasons": dict(reasons),
        })
    return checks
