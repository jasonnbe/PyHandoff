"""Recipient-facing handoff inventory. Do not copy config values or run project code."""

import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat

from .json_reporter import _encode
from .rules.dependencies import resolve_package_name
from .rules.delivery import DELIVERY, checksum, file_problem, local_path
from .rules.git import delivery_snapshot
from .scanner import is_link


def external_state(root, name):
    # Local metadata only. Avoid UNC shares, Windows devices and foreign path syntax.
    windows = PureWindowsPath(name)
    reserved = os.path.isreserved(name) if hasattr(os.path, "isreserved") else getattr(windows, "is_reserved", lambda: False)()
    if (name.startswith(("//", "\\\\")) or reserved
            or (os.name != "nt" and (windows.drive or "\\" in name))
            or (os.name == "nt" and (windows.root and not windows.drive or ":" in str(windows)[2:]))):
        return "UNVERIFIED"
    try:
        path = root / name
        mode = path.stat().st_mode
        return "FILE" if stat.S_ISREG(mode) else "DIRECTORY" if stat.S_ISDIR(mode) else "OTHER"
    except (FileNotFoundError, NotADirectoryError):
        return "MISSING"
    except (ValueError, OSError, RuntimeError):
        return "UNVERIFIED"


def inventory(report, verify=False):
    root = report["project_path"]
    deps = report["dependency_report"]
    env = report["environment"]
    roles = report["file_roles"]
    def role(path):
        return roles.get(Path(path).as_posix(), "core")

    packages = []
    for module, refs in sorted(deps["usage"].items()):
        distribution = resolve_package_name(module)
        packages.append(dict(module=module, distribution=distribution,
                             constraints=deps["constraints"].get(distribution, []),
                             scopes=sorted({r["scope"] for r in refs}),
                             status=("EXTERNAL_PATH" if all(r["scope"] == "external_path" for r in refs)
                                     else deps["results"].get(module, "NO_FILE"))))
    other = {name: deps["constraints"].get(name, [])
             for name in sorted(deps["declared"] - {p["distribution"] for p in packages})}
    variables = {scope: {key: record["requirement"] for key, record in sorted(env[group].items())}
                 for scope, group in (("core", "variables"), ("auxiliary", "auxiliary"))}
    templates = sorted(p.name for p in env["templates"])
    files = sorted(deps["files"])
    locks = [name for name in ("uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock", "environment.yml")
             if not is_link(root / name) and (root / name).is_file()]
    inputs = set(roles).union(templates, files, locks)
    assets = set()
    external = {r["path"] for r in report["path_issues"]}
    for item in report["resources"]:
        path = item.get("local_path", item["resource"])
        if item["reason"] == "OUTSIDE_PROJECT":
            external.add(item["resource"])
        elif item.get("kind") != "directory" and item["status"] in {"FOUND", "CWD_RISK", "CASE_MISMATCH"}:
            inputs.add(path)
        assets.add(("core" if item.get("function") == "--asset" else role(item["file"]), path, item.get("kind", "file"), item["status"]))
    programs = [dict(name=i["detail"], platforms=i["platforms"], confidence=i["confidence"],
                     scopes=sorted({role(r["file"]) for r in i["references"]}))
                for i in report["issues"] if i["rule"] == "PH501"]
    pending = []
    for item in report["dynamic"]:
        choices = [next((c[k] for k in ("module", "resource", "program") if k in c), "")
                   for c in item["candidates"]]
        pending.append(dict(file=item["file"], line=item["line"], function=item["function"],
                            reason=item["reason"], candidates=choices))
    runtime_rules = {"PH005", "PH204", "PH502", "PH503", "PH504", "PH505", "PH506"}
    runtime_risks = [dict(rule=i["rule"], scope=role(i["file"]) if i["file"] else "core", file=i["file"], line=i["line"], detail=i["detail"])
                     for i in report["issues"] if i["rule"] in runtime_rules]
    return dict(project=report["project_name"], root=report["project_root"], marker=report["root_marker"],
                type=report["project_type"], target=report["target"], sources=len(roles),
                entries=report["entry_points"], python=report["python_version"], declarations=files,
                extras=deps["evidence"].get("extras", {}),
                runtime_requirements=deps["evidence"]["runtime"],
                source_files=sorted(k for k, v in roles.items() if v == "core"),
                auxiliary_sources=sorted(k for k, v in roles.items() if v != "core"),
                declaration_errors=bool(deps["diagnostics"]),
                lock_and_environment_files=locks, packages=packages, other_declarations=other,
                templates=templates, environment=variables,
                programs=programs, resources=[dict(scope=s, path=p, kind=k, status=t) for s,p,k,t in sorted(assets)],
                external_paths={path: external_state(root, path) if verify else "UNVERIFIED" for path in sorted(external)},
                git=report["git"].get("audit") or delivery_snapshot(root, report["git"], inputs), unresolved=pending, counts=report["counts"],
                ignored=report["ignored_rules"], incomplete=[c["rule"] for c in report["checks"] if c["incomplete"]],
                platform_risks=[dict(rule=i["rule"], scope=role(i["file"]) if i["file"] else "core", file=i["file"], line=i["line"], platforms=i["platforms"])
                                for i in report["issues"] if i["rule"].startswith("PH4") and "platforms" in i],
                delivery_findings=[i for i in report["issues"] if i["rule"] in DELIVERY],
                runtime_risks=runtime_risks)


def code(text):
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(text)).replace("`", "ˋ")
    return f"`{value}`"


def markdown(projects, zh):
    def t(en, cn):
        return cn if zh else en

    labels = {"core": "运行", "tools": "工具", "tests": "测试", "examples": "示例", "docs": "文档",
              "external_path": "外部路径", "auxiliary": "辅助", "REQUIRED": "必填", "OPTIONAL": "可选",
              "UNKNOWN": "需确认", "DECLARED": "已有声明", "UNDECLARED": "未声明", "NO_FILE": "缺少声明文件",
              "EXTERNAL_PATH": "由外部提供", "FOUND": "已找到", "MISSING": "缺失", "DIRECTORY": "目录存在",
              "UNVERIFIED": "未验证", "GENERATED": "运行时生成", "CWD_RISK": "依赖工作目录",
              "CASE_MISMATCH": "大小写不符",
              "REPOSITORY_UNAVAILABLE": "未找到 Git 工作区", "NO_READABLE_COMMIT": "无可读提交",
              "GIT_NOT_INSTALLED": "未安装 Git", "GIT_COMMAND_FAILED": "Git 命令失败",
              "machine_learning": "机器学习", "library": "Python 库", "script": "脚本", "game": "游戏",
              "web": "Web 应用", "cli": "命令行程序", "notebook": "笔记本", "notebooks": "笔记本"}

    def label(value):
        return code(labels.get(value, value) if zh else value)

    def resource_label(value):
        if zh and value == "OPTIONAL":
            return code("缺失已处理")
        return label(value)

    def scopes(row):
        return ", ".join(label(scope) for scope in row["scopes"])

    lines = ["# " + t("Project handoff", "项目交付清单"), "",
             t("Review these static estimates before running trusted code. No installation or launch was tested.",
               "以下为静态推断。请先核对来源和运行条件，安装与启动尚未实测。")]
    def section(en, cn, items):
        lines.extend(["", "### " + t(en, cn), ""])
        lines.extend(["- " + line for line in items] or [t("None detected.", "未检测到相关项。")])

    for p in projects:
        v = p["python"]
        git = p["git"]
        unknown = t("unknown", "未知")
        lines.extend(["", "## " + code(p["project"]), "",
                      t("Working directory", "工作目录") + " " + code(p["root"]) + " · " + label(p["type"])
                      + " · " + str(p["sources"]) + t(" source files", " 个源文件")
                      + " · " + t("OS target", "检查平台") + " " + code(p["target"])])
        versions = [t("Project declaration", "项目声明") + " " + code(v["declared"] or unknown)
                    + (" · " + code(v["source"]) if v["source"] else ""),
                    t("Syntax minimum", "源码语法下限") + " " + code(v["syntax_minimum"] or unknown)
                    + (f' · {code(v["evidence"]["file"])} L{v["evidence"]["line"]}' if v["evidence"] else ""),
                    t("Estimated minimum / upper bound", "估计最低版本 / 上界") + " "
                    + code(v["minimum"] or unknown) + " / " + code(v["upper_bound"] or unknown)]
        if v["conflict"] or v["incomplete"]:
            versions.append(t("Conflicting or incomplete evidence. Check declarations manually.", "证据冲突或不完整，请人工核对版本声明。"))
        if v["target"]:
            versions.append("Pipfile · " + code(v["target"]))
        if v.get("auxiliary_syntax"):
            aux = v["auxiliary_syntax"]
            versions.append(t("Auxiliary syntax minimum", "辅助代码语法下限") + " " + code(aux["minimum"]) + " · " + code(aux["file"]))
        for dep in v["installed"]:
            versions.append(t("Local evidence only", "仅供参考，本机依赖") + " · "
                            + code(dep["package"] + "==" + dep["version"]) + " · Python " + code(dep["requires"]))
        section("Python compatibility", "Python 版本依据", versions)
        steps = [t("Create an isolated environment with a compatible interpreter. Select one installation source.",
                   "使用符合版本要求的解释器创建虚拟环境，并选择一种安装来源。") + " " + code("python -m venv .venv")]
        if "requirements.txt" in p["declarations"]:
            steps.append(t("After activation", "激活后安装依赖") + " " + code("python -m pip install -r requirements.txt"))
        if ("setup.py" in p["declarations"] or ("pyproject.toml" in p["declarations"] and p["type"] == "library")
                or any(e["kind"] == "console" for e in p["entries"])):
            steps.append(t("For an installable package", "如果项目可安装") + " " + code("python -m pip install ."))
        steps.extend(code(name) for name in p["declarations"] + p["lock_and_environment_files"])
        section("Environment preparation", "运行环境准备", steps)
        section("Candidate entry points · check arguments", "候选入口 · 请核对启动参数",
                [code({"script":"python ", "module":"python -m ", "console":""}[e["kind"]] + e["name"])
                 + (" → " + code(e["target"]) if "target" in e else "") for e in p["entries"]])
        for core in (True, False):
            section("Core imports" if core else "Auxiliary imports and supplied modules",
                    "运行依赖候选" if core else "辅助依赖与外部提供的模块",
                    [code(d["module"]) + (" → " + code(d["distribution"]) if "external_path" not in d["scopes"] else "")
                     + "".join(" " + code(spec) for spec in d["constraints"])
                     + " · " + label(d["status"]) + " · " + scopes(d)
                     for d in p["packages"] if ("core" in d["scopes"]) == core])
        if p["extras"]:
            section("Optional groups", "可选功能组",
                    [code(name) + " · " + code(", ".join(group)) for name, group in p["extras"].items()])
        if p["other_declarations"]:
            section("Other declarations · may include extras and development tools", "其他声明 · 可能包含可选包和开发工具",
                    [code(name) + "".join(" " + code(v) for v in specs)
                     for name, specs in p["other_declarations"].items()])
        section("Configuration · names only", "配置模板与变量名",
                [code(f) for f in p["templates"]] + [code(key) + " · " + label(scope) + " · " + label(req)
                 for scope, group in p["environment"].items() for key, req in group.items()])
        section("External tools to verify", "需核实的外部程序",
                [code(d["name"]) + " · " + scopes(d) + " · " + code(", ".join(d["platforms"]))
                 for d in p["programs"]])
        section("Runtime assumptions to review", "运行前复核的环境假设",
                [code(f'{d["file"]}:{d["line"]}') + " · " + code(d["rule"]) + " · " + code(d["detail"])
                 for d in p["runtime_risks"]])
        section("Files and directories", "文件与目录",
                [code(d["path"]) + " · " + resource_label(d["status"]) + " · " + label(d["scope"]) for d in p["resources"]])
        section("Absolute or external paths · sender only", "绝对路径或项目外路径 · 仅代表发送方",
                [code(path) + " · " + label(state) for path, state in p["external_paths"].items()])
        if p["delivery_findings"]:
            section("Delivery findings", "交付检查发现",
                    [code(d["rule"]) + " · " + code(d["detail"]) for d in p["delivery_findings"]])
        delivery = [code(git["commit"] or unknown)]
        if git["error"]:
            delivery.append(label(git["error"]))
        for key, title in (("missing", t("Absent from commit", "提交中缺失")),
                           ("staged", t("Index differs from commit", "暂存区与提交不同")),
                           ("modified", t("Worktree differs from index", "工作区与暂存区不同")),
                           ("tracked_env", t("Check for secrets", "检查敏感配置"))):
            delivery.extend(title + " · " + code(name) for name in git[key] or [])
        section("Git delivery · selected inputs", "Git 交付核对 · 已识别的输入文件", delivery)
        section("Review before launch", "运行前复核",
                [code(k) + " × " + str(n) for k,n in sorted(p["counts"].items())]
                + [t("Incomplete", "未完整验证") + " · " + code(k) for k in p["incomplete"]]
                + [t("Ignored", "已忽略") + " · " + code(k) for k in p["ignored"]]
                + [code(f'{d["file"]}:{d["line"]}') + " · " + code(d["rule"]) + " · " + code(", ".join(d["platforms"]))
                   for d in p["platform_risks"]])
        section("Runtime inputs to confirm", "需运行时确认的输入",
                [code(f'{d["file"]}:{d["line"]}') + " · " + code(d["function"]) + " · " + code(d["reason"])
                 + "".join(" · " + code(c) for c in d["candidates"]) for d in p["unresolved"]])
    return "\n".join(lines) + "\n"


def write_manifest(path, results, language, verify, hash_resources=False):
    projects = [inventory(report, verify) for report, _ in results]
    if hash_resources:
        for project, (report, _) in zip(projects, results):
            hashes = project["sha256"] = {}
            for item in project["resources"]:
                name = item["path"]
                if name not in hashes and item["kind"] == "file" and item["status"] == "FOUND":
                    source = local_path(report["project_path"], name)
                    if source.is_file() and file_problem(source, source.stat().st_size) != "PH010":
                        hashes[name] = checksum(source)
    if path.suffix.lower() == ".json":
        text = json.dumps(dict(schema_version=1, projects=projects), default=_encode, indent=2) + "\n"
    else:
        text = markdown(projects, language == "zh")
    with path.open("x", encoding="utf8") as stream:
        stream.write(text)
