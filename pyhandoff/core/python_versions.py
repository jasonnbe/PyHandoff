"""Static Python version evidence. No import or execution of the target project."""

import ast
import configparser
import re
import tokenize

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version
from ..scanner import is_link

from .declarations import tomllib


# Only syntax that requires a particular parser. Type syntax like X | Y may
# parse on older versions, so it cannot provide a reliable grammar floor.
FEATURES = {
    ast.AsyncFunctionDef: (5, "async def"), ast.Await: (5, "await"),
    ast.JoinedStr: (6, "f-string"),
    ast.AnnAssign: (6, "variable annotation"), ast.NamedExpr: (8, ":="),
    ast.Match: (10, "match"),
}
for kind, minor, label in (("TryStar", 11, "except*"), ("TypeAlias", 12, "type alias"),
                           ("TemplateStr", 14, "t-string")):
    if hasattr(ast, kind):
        FEATURES[getattr(ast, kind)] = (minor, label)


def metadata(name, path):
    if name == "setup.py":
        with tokenize.open(path) as stream:
            tree = ast.parse(stream.read())
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                if getattr(call.func, "id", getattr(call.func, "attr", "")) == "setup":
                    for kw in call.keywords:
                        if kw.arg == "python_requires":
                            return getattr(kw.value, "value", None), "python_requires"
    elif name == "setup.cfg":
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_string(path.read_text(encoding="utf-8-sig"))
        if cfg.has_option("options", "python_requires"):
            return cfg.get("options", "python_requires"), "python_requires"
    else:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        if name == "Pipfile":
            req = data.get("requires", {})
            return req.get("python_full_version") or req.get("python_version"), "target"
        project = data.get("project", {})
        if "requires-python" in project:
            return project["requires-python"], "requires-python"
        poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
        if "python" in poetry:
            return poetry["python"], "poetry"
    return None, None


def normalize(raw, field):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError
    text = raw.strip()
    if field == "poetry":
        if text == "*":
            return ""
        m = re.fullmatch(r"([\^~]?)(\d+)(?:\.(\d+))?(?:\.(\d+))?", text)
        if m:
            op, major, minor, patch = m.groups()
            if not op:
                return "==" + text
            upper = str(int(major) + 1) if op == "^" or not minor else f"{major}.{int(minor) + 1}"
            return f">={text[1:]},<{upper}"
        text = re.sub(r"(?<=\d)\s+(?=[<>=!])", ",", text)
    return text


def bounds(specs, syntax):
    """Stable Python releases only. Keep exclusive upper bounds and exclusions."""
    floor = (3, syntax, 0) if syntax else None
    ceilings = []
    exclusions = []
    for spec in specs:
        token = spec.version
        if not re.fullmatch(r"\d+(?:\.\d+){0,2}(?:\.\*)?", token):
            raise ValueError
        parts = tuple(map(int, token.removesuffix(".*").split(".")))
        version = parts + (0,) * (3 - len(parts))
        op = spec.operator
        if op == "===":
            raise ValueError
        if op in {">=", ">", "~=", "=="}:
            low = (*version[:2], version[2] + 1) if op == ">" else version
            floor = max(floor, low) if floor else low
        if op in {"<", "<="} or (op == "==" and not token.endswith(".*")):
            ceilings.append((version, op != "<", token))
        if token.endswith(".*") or op == "~=":
            prefix = parts[:-1] if op == "~=" else parts
            if not prefix:
                raise ValueError
            next_prefix = (*prefix[:-1], prefix[-1] + 1)
            end = next_prefix + (0,) * (3 - len(prefix))
            if op != "!=":
                ceilings.append((end, False, ".".join(map(str, next_prefix))))
        if op == "!=":
            exclusions.append((version, end if token.endswith(".*") else (*version[:2], version[2] + 1)))
    for start, stop in sorted(exclusions):
        if floor and start <= floor < stop:
            floor = stop
    upper = None
    if ceilings:
        high, inclusive, label = min(ceilings)
        upper = ("<=" if inclusive else "<") + label
        if floor and (floor > high or (not inclusive and floor == high)):
            return None, upper, True
    minimum = ".".join(map(str, floor if floor[2] else floor[:2])) if floor else None
    return minimum, upper, False


def installed_requirements(root, packages):
    """Read only local wheel metadata for direct imports. Never activate the venv."""
    if not packages:
        return []
    env = root / ".venv"
    result = []
    try:
        if is_link(env) or not env.is_dir() or env.resolve() != env:
            return []
        lib = env / "lib"
        sites = [env / "Lib" / "site-packages"]
        if not is_link(lib) and lib.is_dir() and lib.resolve() == lib:
            sites.extend(p / "site-packages" for p in lib.glob("python*") if not is_link(p))
        for site in sites:
            if is_link(site.parent) or is_link(site) or not site.is_dir() or site.resolve() != site:
                continue
            for folder in sorted(site.glob("*.dist-info")):
                name = canonicalize_name(folder.name.split("-", 1)[0])
                if name not in packages or is_link(folder):
                    continue
                path = folder / "METADATA"
                try:
                    if is_link(path) or not path.is_file() or path.resolve() != path:
                        continue
                    with path.open("rb") as stream:
                        header = stream.read(131072).decode("utf8", "replace").splitlines()
                    fields = {}
                    for line in header:
                        if not line:
                            break
                        key, _, value = line.partition(":")
                        if key.lower() in {"name", "version", "requires-python"}:
                            fields[key.lower()] = value.strip()
                    if canonicalize_name(fields["name"]) != name:
                        continue
                    spec = fields["requires-python"]
                    if not spec or len(spec) > 256:
                        continue
                    SpecifierSet(spec)
                    result.append(dict(package=name, version=str(Version(fields["version"])), requires=spec))
                except (OSError, ValueError, KeyError, RuntimeError):
                    continue
    except (OSError, RuntimeError):
        return []
    return result


def python_versions(files, evidence, incomplete, root, packages):
    data = dict(declared=None, source=None, minimum=None, upper_bound=None, syntax_minimum=None,
                evidence=None, conflict=False, incomplete=bool(incomplete), target=None, invalid=[])
    syntax = 0
    for path, item in evidence.items():
        if item and item[0] > syntax:
            syntax, feature, line = item
            data.update(syntax_minimum=f"3.{syntax}", evidence=dict(file=path, line=line, feature=feature))
    specs = SpecifierSet()
    for name in ("pyproject.toml", "setup.cfg", "setup.py", "Pipfile"):
        if name not in files or (name != "Pipfile" and data["declared"] is not None):
            continue
        try:
            raw, field = metadata(name, files[name])
            if field == "target":
                if isinstance(raw, str) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?", raw):
                    data["target"] = raw
            elif field:
                specs = SpecifierSet(normalize(raw, field))
                data.update(declared=raw.strip(), source=name)
        except (OSError, ValueError, TypeError, AttributeError, SyntaxError, configparser.Error, RecursionError):
            data["invalid"].append(name)
    try:
        data["minimum"], data["upper_bound"], data["conflict"] = bounds(specs, syntax)
    except ValueError:
        data["invalid"].append(data["source"])
    data["specifier"] = str(specs)
    installed = installed_requirements(root, packages)
    data["installed"] = installed
    data["environment"] = None
    if installed:
        combined = SpecifierSet(",".join([str(specs), *(item["requires"] for item in installed)]))
        try:
            low, high, conflict = bounds(combined, syntax)
            data["environment"] = dict(minimum=low, upper_bound=high, conflict=conflict,
                                       constraints=str(combined), missing=sorted(
                                           packages - {item["package"] for item in installed}))
        except ValueError:
            data["invalid"].append(".venv")
    if data["invalid"]:
        data["incomplete"] = True
    return data
