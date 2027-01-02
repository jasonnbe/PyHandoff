"""Read-only recipient checks. No project imports, process launches or remote requests."""

from collections import Counter
from importlib import metadata
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys

from packaging.markers import Marker
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from .config import PACKAGE_ALTERNATIVES, VERSION
from .core.python_versions import normalize
from .display import safe_text
from .explain import ADVICE
from .i18n import tr
from .rules.delivery import checksum, file_problem, local_path
from .theme import console


def environment(venv):
    """Read distribution metadata without running the selected interpreter or its .pth files."""
    if not venv:
        version = Version(".".join(map(str, sys.version_info[:3])))
        search = [p for p in sys.path if p and Path(p).is_absolute() and Path(p) != Path.cwd()]
        binaries = None
    else:
        root = venv.resolve(strict=True)
        text = (root / "pyvenv.cfg").read_text(encoding="utf-8-sig")
        cfg = {k.strip(): v.strip() for k, _, v in (line.partition("=") for line in text.splitlines())}
        raw = cfg.get("version") or cfg.get("version_info", "")
        # virtualenv can store all five sys.version_info fields.
        version = Version(raw.removesuffix(".final.0"))
        binaries = root / ("Scripts" if os.name == "nt" else "bin")
        if not (binaries / ("python.exe" if os.name == "nt" else "python")).is_file():
            raise ValueError("Invalid virtual environment")
        lib = root / "Lib" if os.name == "nt" else root / "lib" / f"python{version.major}.{version.minor}"
        site = lib / "site-packages"
        if not site.is_dir() or not site.resolve().is_relative_to(root):
            raise ValueError("Missing site-packages")
        search = [str(site)]
    installed = {}
    for dist in metadata.distributions(path=search):
        try:
            info = dist.metadata
            name = info.get("Name")
            if name:
                installed[canonicalize_name(name)] = (info.get("Version"), info.get("Requires-Python"))
        except (OSError, ValueError, KeyError):
            continue
    return version, installed, binaries


def active_specs(requirements, python):
    result = []
    markers = dict(python_version=f"{python.major}.{python.minor}", python_full_version=str(python),
                   implementation_version=str(python), extra="")
    for text in requirements or [""]:
        spec, _, marker = text.partition(";")
        if marker and not Marker(marker.strip()).evaluate(markers):
            continue
        result.append(SpecifierSet(spec.strip()))
    return result


def packages(project, python, installed, include_aux, add, selected):
    runtime = dict(project.get("runtime_requirements", {}))
    extras = project.get("extras", {})
    optional = {name for group in extras.values() for name in group}
    for label in sorted(selected):
        for name, constraints in extras.get(label, {}).items():
            runtime[name] = runtime.get(name, []) + constraints
    requested = {name: (specs, True) for name, specs in runtime.items()}
    for item in project["packages"]:
        scopes = item["scopes"]
        if "core" not in scopes and not include_aux:
            continue
        if item["status"] == "EXTERNAL_PATH" or scopes == ["external_path"]:
            add("PH602", "WARN", item["module"], "External module needs manual review")
            continue
        name = item["distribution"]
        options = [name, *sorted(PACKAGE_ALTERNATIVES.get(item["module"], ()))]
        name = next((n for n in options if n in runtime), None) or next(
            (n for n in options if n in installed), name)
        if name not in requested:
            if not include_aux and any(n in optional for n in options):
                continue
            required = item["status"] == "DECLARED" and "runtime_requirements" not in project
            requested[name] = (item.get("constraints", []), required)
    for name, (requirements, required) in sorted(requested.items()):
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", name) or not isinstance(requirements, list):
            raise ValueError("Invalid distribution")
        try:
            specs = active_specs(requirements, python)
        except (ValueError, KeyError, TypeError):
            add("PH603", "WARN", name, "Unsupported constraint")
            specs = [SpecifierSet()]
        if not specs:
            add("PH602", "SKIP", name, "Marker does not apply")
            continue
        version, requires = installed.get(canonicalize_name(name), (None, None))
        if not version:
            add("PH602", "ERROR" if required else "WARN", name, "Missing distribution")
            continue
        add("PH602", "PASS", name, "Installed", actual=version)
        if requires:
            try:
                matches = SpecifierSet(requires).contains(python, prereleases=True)
                add("PH606", "PASS" if matches else ("ERROR" if required else "WARN"), name,
                    "Version matches" if matches else "Version mismatch", actual=str(python), expected=requires)
            except ValueError:
                add("PH606", "WARN", name, "Unsupported constraint")
        if any(specs):
            try:
                ok = all(s.contains(Version(version), prereleases=True) for s in specs)
            except ValueError:
                ok = False
            add("PH603", "PASS" if ok else ("ERROR" if required else "WARN"), name,
                "Version matches" if ok else "Version mismatch", actual=version,
                expected=" & ".join(str(s) for s in specs if s))


def inputs(project, root, include_aux, add):
    names = set(project.get("source_files", []))
    if include_aux:
        names.update(project.get("auxiliary_sources", []))
    names.update(e["file"] for e in project.get("entries", []) if e.get("file"))
    checks = {(name, False) for name in names}
    for item in project["resources"]:
        if item["scope"] != "core" and not include_aux:
            continue
        if item["status"] in {"OPTIONAL", "GENERATED"}:
            continue
        if item["status"] == "UNVERIFIED":
            add("PH609", "WARN", item["path"], "Unverified resource")
            continue
        checks.add((item["path"], item.get("kind") == "directory"))
    passed = 0
    for name, directory in sorted(checks):
        try:
            path = local_path(root, name)
            info = path.stat()
            if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
                raise FileNotFoundError
            if not os.access(path, os.R_OK | (os.X_OK if directory else 0)):
                raise PermissionError
            if not directory:
                rule = file_problem(path, info.st_size)
                if rule == "PH010":
                    add(rule, "ERROR", name, "Download the LFS object")
                    continue
                if rule == "PH011" and name not in names:
                    add(rule, "WARN", name, "Empty input file")
                digest = project.get("sha256", {}).get(name)
                if digest:
                    ok = checksum(path) == digest
                    add("PH611", "PASS" if ok else "ERROR", name,
                        "Checksum matches" if ok else "Checksum mismatch")
            passed += 1
        except (FileNotFoundError, NotADirectoryError):
            add("PH006" if directory else "PH004", "ERROR", name, "Missing or wrong type")
        except (PermissionError, OSError):
            add("PH609", "ERROR", name, "Cannot read input")
        except ValueError:
            add("PH609", "WARN", name, "Outside root or linked path")
    if passed:
        add("PH609", "PASS", str(passed), "Readable inputs")


def validate_project(project):
    def strings(items):
        if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
            raise ValueError("Expected string array")

    for field in ("project", "root", "target"):
        if not isinstance(project[field], str) or not project[field].strip():
            raise ValueError("Invalid project field")
    for key in ("source_files", "auxiliary_sources"):
        strings(project.get(key, []))
    for key in ("packages", "resources", "programs", "platform_risks", "entries"):
        if not isinstance(project[key], list) or not all(isinstance(i, dict) for i in project[key]):
            raise ValueError("Invalid inventory")
    for item in project["packages"] + project["programs"]:
        strings(item["scopes"])
    for item in project["programs"] + project["platform_risks"]:
        strings(item["platforms"])
    for item in project["resources"]:
        if (not all(isinstance(item[k], str) and item[k] for k in ("path", "scope", "status", "kind"))
                or item["kind"] not in {"file", "directory"}):
            raise ValueError("Invalid resource")
    for group in [project.get("runtime_requirements", {}), *project.get("extras", {}).values()]:
        for specs in group.values():
            strings(specs)
    for key in ("core", "auxiliary"):
        for name, req in project["environment"][key].items():
            if not name or req not in {"REQUIRED", "OPTIONAL", "UNKNOWN"}:
                raise ValueError("Invalid environment requirement")
    files = {i["path"] for i in project["resources"] if i["kind"] == "file"}
    for name, digest in project.get("sha256", {}).items():
        if name not in files or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid checksum")


def verify_project(project, base, env, include_aux=False, selected=()):
    rows = []

    def add(rule, status, subject, reason, **data):
        rows.append(dict(rule=rule, status=status, subject=subject, reason=reason, **data))

    validate_project(project)
    root = local_path(base, project["root"])
    if not root.is_dir():
        add("PH609", "ERROR", project["root"], "Project directory missing")
    python, installed, binaries = env
    info = project["python"]
    expected = info.get("specifier", info.get("declared")) or ""
    try:
        if "specifier" not in info and expected.startswith(("^", "~")) and not expected.startswith("~="):
            expected = normalize(expected, "poetry")
        limits = [expected]
        if info.get("minimum"):
            limits.append(">=" + info["minimum"])
        if info.get("upper_bound"):
            limits.append(info["upper_bound"])
        spec = SpecifierSet(",".join(x for x in limits if x))
        match = not info["conflict"] and spec.contains(python, prereleases=True)
        status = "ERROR" if not match else ("WARN" if info["incomplete"] or not spec else "PASS")
        add("PH601", status, str(python), {"ERROR": "Version mismatch", "PASS": "Version matches",
            "WARN": "Incomplete version evidence"}[status], expected=str(spec))
    except ValueError:
        add("PH601", "WARN", str(python), "Unsupported constraint")
    packages(project, python, installed, include_aux, add, selected)
    system = {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(sys.platform, sys.platform)
    target = project["target"]
    if target not in {"all", system} or system not in {"linux", "windows", "macos"}:
        add("PH605", "WARN", system, "Rescan for this platform")
    else:
        risks = [r for r in project["platform_risks"] if system in r["platforms"]
                 and r["rule"] != "PH404" and (include_aux or r.get("scope", "core") == "core")]
        add("PH605", "WARN" if risks else "PASS", system, "Review platform risks" if risks else "Platform checked",
            risks=risks)
    for item in project["programs"]:
        if ("core" not in item["scopes"] and not include_aux) or system not in item["platforms"]:
            continue
        name = item["name"]
        if not re.fullmatch(r"[\w.+-]+", name) or name in {".", ".."}:
            add("PH604", "WARN", name, "Check program manually")
            continue
        search = os.environ.get("PATH", "")
        if binaries:
            search = str(binaries) + os.pathsep + search
        found = shutil.which(name, path=search)
        status = "PASS" if found else ("ERROR" if item["confidence"] == "high" else "WARN")
        add("PH604", status, name, "On PATH" if found else "Program not found")
    variables = project["environment"]["core"].copy()
    if include_aux:
        for name, req in project["environment"]["auxiliary"].items():
            if req == "REQUIRED" or name not in variables:
                variables[name] = req
    for name, req in sorted(variables.items()):
        if req == "OPTIONAL":
            continue
        present = bool(os.environ.get(name))
        add("PH203", "PASS" if present else ("ERROR" if req == "REQUIRED" else "WARN"), name,
            "Variable set" if present else "Missing or empty variable")
    inputs(project, root, include_aux, add)
    risks = sorted({r["rule"] for r in project.get("runtime_risks", [])
                    if include_aux or r.get("scope", "core") == "core"})
    if risks:
        add("PH607", "WARN", ", ".join(risks), "Review runtime risks")
    if project.get("external_paths"):
        add("PH607", "WARN", str(len(project["external_paths"])), "Review external paths")
    pending = sorted({i["rule"] for i in project.get("delivery_findings", [])
                      if i["rule"] in {"PH007", "PH014", "PH104", "PH107", "PH108", "PH207", "PH303"}})
    if pending:
        add("PH607", "WARN", ", ".join(pending), "Review delivery findings")
    if project.get("declaration_errors"):
        add("PH602", "WARN", project["project"], "Incomplete dependency declarations")
    if (project.get("unresolved") or project.get("ignored") or project.get("counts", {}).get("PARSE")
            or "source_files" not in project or "runtime_requirements" not in project):
        add("PH609", "WARN", project["project"], "Unresolved or excluded checks")
    counts = Counter(row["status"] for row in rows)
    return dict(project=project["project"], root=project["root"], checks=rows, counts=counts)


def run_verify(args):
    try:
        path = Path(args.path).resolve(strict=True)
        if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError("Invalid manifest")
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        if (manifest["schema_version"] != 1 or not isinstance(manifest["projects"], list)
                or not manifest["projects"]):
            raise ValueError("Unsupported manifest")
        root = (args.root or path.parent).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Expected directory")
        env = environment(args.venv)
        selected = {canonicalize_name(name) for name in args.extra}
        available = {k for p in manifest["projects"] for k in p.get("extras", {})}
        if selected - available:
            print(tr("Unknown extra. Available groups") + " " + safe_text(", ".join(sorted(available))),
                  file=sys.stderr)
            return 2
        projects = [verify_project(p, root, env, args.include_aux, selected) for p in manifest["projects"]]
        counts = Counter(row["status"] for p in projects for row in p["checks"])
        status = "NOT READY" if counts["ERROR"] else "REVIEW REQUIRED" if counts["WARN"] else "READY"
        summary = dict(status=status, passed=counts["PASS"], warnings=counts["WARN"],
                       errors=counts["ERROR"], skipped=counts["SKIP"])
        result = dict(schema_version=1, version=VERSION, command="verify", python=str(env[0]),
                      extras=sorted(selected), include_aux=args.include_aux, projects=projects, summary=summary)
        payload = json.dumps(result, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf8") as stream:
                stream.write(payload)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError, OverflowError, RuntimeError):
        print(tr("Cannot verify. Check the manifest, project root, environment and output path."), file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(payload)
    else:
        if not args.quiet:
            for project in projects:
                console.print(safe_text(project["project"]) + " · " + safe_text(project["root"]), style="bold", markup=False)
                for row in project["checks"]:
                    if row["status"] == "SKIP" and not args.verbose:
                        continue
                    detail = " ".join(safe_text(row.get(k, "")) for k in ("subject", "actual", "expected")).strip()
                    style = {"PASS": "green", "WARN": "yellow", "ERROR": "red"}.get(row["status"], "dim")
                    console.print(f'{row["rule"]}  {tr(row["status"])}  {detail}  {tr(row["reason"])}',
                                  markup=False, style=style)
                    if args.verbose and row["status"] in {"WARN", "ERROR"}:
                        console.print("  " + ADVICE[row["rule"]][int(args.lang == "zh")], markup=False)
        console.print(tr(status) + " · " + "  ".join(f"{tr(k)} {counts[k]}" for k in ("PASS", "WARN", "ERROR", "SKIP")))
    return int(bool(counts["ERROR"] or args.strict and counts["WARN"]))
