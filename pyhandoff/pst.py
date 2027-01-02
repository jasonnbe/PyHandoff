"""Optional PST1-Sol integration using the user's separately installed model."""

from collections import Counter
import json
import os
from pathlib import Path
import subprocess

from .ai import Review, review_report
from .display import safe_text
from .i18n import tr


# Expected labels in the alpha training protocol. Suppress mismatched recommendations.
RULES = {
    "PARSE": ("python_syntax_error", "fix_python_syntax"),
    "PH001": ("absolute_path", "convert_to_project_relative_path"),
    "PH003": ("working_directory_dependency", "anchor_working_directory"),
    "PH004": ("missing_resource", "include_missing_resource"),
    "PH101": ("undeclared_dependency", "declare_dependency"),
    "PH103": ("missing_dependency_manifest", "add_dependency_manifest"),
    "PH201": ("undocumented_environment_variable", "document_environment_variable"),
    "PH202": ("missing_environment_template", "add_environment_template"),
    "PH301": ("untracked_resource", "track_resource_in_git"),
    "PH302": ("ignored_resource", "adjust_gitignore_for_resource"),
    "PH401": ("windows_only_module", "guard_windows_module"),
    "PH402": ("unix_only_module", "guard_unix_module"),
    "PH403": ("platform_specific_command", "replace_platform_command"),
    "PH404": ("implicit_text_encoding", "specify_text_encoding"),
    "PH405": ("platform_specific_executable", "replace_platform_executable"),
    "PH406": ("reserved_filename", "rename_reserved_filename"),
    "PH407": ("platform_specific_system_call", "guard_platform_system_call"),
    "PH501": ("external_program_dependency", "verify_external_program"),
    "PH507": ("absolute_program_path", "replace_absolute_program_path"),
}
PROFILE = Path.home() / ".config" / "pyhandoff" / "pst.json"
DEFAULT_BUNDLE = "checkpoints/PST1-Sol-v0.1.0-alpha-gpu/best.npz"
FIELDS = ("rule", "file", "line", "detail", "severity", "confidence", "cell", "cell_line", "platforms")


class PSTReviewer:
    def __init__(self, root, bundle=DEFAULT_BUNDLE):
        self.root = Path(root).expanduser()
        if not self.root.is_absolute():
            raise ValueError("PST root must be absolute")
        self.python = self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.bundle = self.root / bundle
        if not all(p.is_file() for p in (self.python, self.bundle, self.root / "sol/handoff.py",
                                         self.root / "sol/diagnose.py")):
            raise ValueError("PST installation or checkpoint missing")

    @classmethod
    def configured(cls):
        root = os.environ.get("PYHANDOFF_PST_ROOT", "")
        if root:
            return cls(root, os.environ.get("PYHANDOFF_PST_BUNDLE", DEFAULT_BUNDLE))
        config = json.loads(PROFILE.read_text(encoding="utf-8-sig"))
        return cls(config["root"], config.get("bundle", DEFAULT_BUNDLE))

    def review(self, report_json, *, language):
        report = json.loads(report_json)
        issues = [{k: issue[k] for k in FIELDS if k in issue} for issue in report["issues"]]
        request = dict(rules=list(RULES), report=dict(schema_version=1, target=report["target"], issues=issues))
        if issues:
            result = subprocess.run(
                [str(self.python), "-I", "-B", "-X", "utf8", str(Path(__file__).with_name("_pst_worker.py")),
                 str(self.root), str(self.bundle)], cwd=self.root,
                input=json.dumps(request), capture_output=True, text=True, encoding="utf8",
                env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1"),
                timeout=120, check=True,
            )
            data = json.loads(result.stdout)
        else:
            data = dict(findings=[], statuses={})
        if [r["issue_index"] for r in data["findings"]] != list(range(len(issues))):
            raise ValueError("PST result does not match report")
        for issue, row in zip(issues, data["findings"]):
            if row["status"] == "predicted":
                advice = row["advisory"]
                actual = (advice["root_cause"], advice["repair_template"])
                if actual != RULES.get(issue["rule"]) or advice["priority"] not in ("high", "medium", "low"):
                    row.pop("advisory")
                    row["status"] = "mismatch"
        data["statuses"] = dict(Counter(row["status"] for row in data["findings"]))
        data["model"] = self.bundle.parent.name
        predicted = data["statuses"].get("predicted", 0)
        summary = (f"PST1-Sol 诊断建议 {predicted}/{len(issues)}" if language == "zh"
                   else f"PST1-Sol advisory {predicted}/{len(issues)}")
        suggestions = tuple(row["advisory"]["repair_template"] for row in data["findings"]
                            if row["status"] == "predicted")
        return Review(summary, suggestions, data)


def attach_review(report, elapsed, language):
    try:
        review = review_report(PSTReviewer.configured(), report, elapsed=elapsed, language=language)
        report["pst"] = review.advisory
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        report["pst"] = {"error": type(exc).__name__}


def advisory_lines(report):
    data = report.get("pst")
    if not data:
        return
    if "error" in data:
        yield "PST1-Sol · " + tr("Local review unavailable") + f' ({data["error"]})'
        return
    counts = data["statuses"]
    total = len(data["findings"])
    yield f'PST1-Sol · {tr("Experimental advice")}  {counts.get("predicted", 0)}/{total}'
    for row in data["findings"]:
        issue = report["issues"][row["issue_index"]]
        place = safe_text(issue.get("file") or tr("Project"))
        if issue.get("line"):
            place += f':{issue["line"]}'
        prefix = f'{issue["rule"]}  {place}'
        if row["status"] != "predicted":
            yield safe_text(f'{prefix}  {tr(row["status"])}')
            continue
        advice = row["advisory"]
        priority = tr(advice["priority"])
        template = advice["repair_template"]
        message = tr(template)
        if message == template:
            message = template.replace("_", " ")
        yield safe_text(f"{prefix}  [{priority}]  {message}")
