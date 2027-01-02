"""Per-rule coverage. A finding and an analysis gap can coexist."""

from collections import Counter, defaultdict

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
            gap(("PH003", "PH004", "PH301", "PH302", "PH406"), reason)

    targets["PH001"] = ("expressions", metrics.get("expressions", sum(counts["PH001"].values())))
    gap(("PH001",), "UNKNOWN_EXPRESSION", metrics.get("unknown_expressions", 0))
    for item in resources:
        if item["status"] == "UNVERIFIED":
            gap(("PH003", "PH004", "PH301", "PH302"), item["reason"] or "UNVERIFIED")
    for rule in ("PH003", "PH004"):
        targets[rule] = ("resources", len(resources) + runtime_paths)
    for rule in ("PH301", "PH302"):
        targets[rule] = ("resources", len(git["resources"]))
        if git["error"] and (resources or runtime_paths):
            skipped[rule] = git["error"]
        else:
            gap((rule,), "GIT_UNVERIFIED", sum(r["status"] == "UNVERIFIED" for r in git["resources"]))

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
    if not env["complete"]:
        gap(("PH201",), "ENV_TEMPLATE", len(required - env["declared"]))
    gap(("PH201" if env["templates"] else "PH202",), "UNKNOWN_KEY", metrics.get("unknown_keys", 0))

    for rule in ("PH403", "PH501", "PH507"):
        targets[rule] = ("commands", metrics.get("commands", 0))

    checks = []
    for rule, title in names.items():
        severity = "ERROR" if counts[rule]["error"] else "WARN" if counts[rule]["warning"] else None
        count = sum(counts[rule].values())
        unit, inspected = targets.get(rule, ("files", files))
        reasons = gaps[rule]
        if failed and rule not in skipped:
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
        checks.append({
            "rule": rule, "title": title, "count": count,
            "status": severity or ("PASS" if coverage == "COMPLETE" else coverage),
            "severity": severity, "coverage": coverage,
            "incomplete": coverage in {"PARTIAL", "SKIP"},
            "unit": unit, "inspected": inspected, "analyzed_files": files if coverage != "SKIP" else 0,
            "unresolved": 0 if coverage == "SKIP" else sum(reasons.values()),
            "reasons": dict(reasons),
        })
    return checks
