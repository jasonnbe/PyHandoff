"""Terminal translations. Rule IDs and machine-readable statuses stay stable."""

ZH = {
    "Target OS": "目标系统",
    "Possible": "可能涉及",
    "Target operating system (default: all)": "目标操作系统（默认 all）",
    "Implicit file encoding": "未指定文本编码",
    "Incompatible filenames": "文件名不兼容",
    "Absolute program paths": "外部程序绝对路径",
    "Python Project Portability Inspector": "Python 项目交付与可移植性检查工具",
    "Show help and exit": "显示帮助并退出",
    "Terminal language": "终端语言",
    "Write a new JSON file": "将报告写入新的 JSON 文件",
    "Show version and exit": "显示版本并退出",
    "Inspect a Python project": "检查 Python 项目",
    "Project directory": "项目目录",
    "Print JSON only": "仅输出 JSON 报告",
    "Display detailed inspection results": "显示详细检查结果",
    "Display summary only": "仅显示摘要",
    "Path does not exist.": "路径不存在。",
    "The path is not a directory.": "指定路径不是目录。",
    "No Python files found.": "未找到 Python 文件。",
    "Cancelled.": "已取消。",
    "Scanning Python files...": "正在扫描 Python 文件…",
    "Analyzing Python source code...": "正在分析 Python 源码…",
    "Classifying dependencies...": "正在分类依赖…",
    "Inspecting Git repository...": "正在检查 Git 仓库…",
    "Generating inspection report...": "正在生成检查报告…",
    "Author": "作者",
    "Structure": "结构", "Warning": "警告", "Error": "错误",
    "Details": "详情", "Inspection": "检查", "Rule ID": "规则编号", "Summary": "摘要",
    "    [>] Enter project path: ": "    [>] 请输入项目路径：",
    "Project Overview": "项目概览",
    "    └── Use --verbose to display all files.": "    └── 使用 --verbose 展开文件列表。",
    "Python files": "Python 文件", "Dependencies": "第三方依赖",
    "Resource refs": "资源引用", "Git repository": "Git 仓库",
    "Yes": "是", "Unavailable": "不可用", "Inspection Results": "检查结果",
    "Absolute paths": "硬编码绝对路径", "Working directory": "工作目录依赖",
    "Missing resources": "资源缺失", "Dependency declarations": "依赖声明",
    "Environment configuration": "环境变量配置", "Git untracked resources": "Git 未跟踪资源",
    "Git ignored resources": "Git 忽略资源", "Windows-only modules": "Windows 专属模块",
    "Unix-only modules": "Unix 专属模块", "Platform-specific commands": "平台特定命令",
    "Platform-specific executables": "平台特定可执行文件",
    "Platform-specific system calls": "平台特定系统调用", "External programs": "外部程序依赖",
    " (incomplete)": "（检查不完整）",
    "    [+] No issues detected by completed checks.": "    [+] 已完成的检查未发现问题。",
    "    [!] Issues": "    [!] 问题详情", "Project": "项目", "Source": "来源",
    "ref": "处引用", "refs": "处引用",
    "Dependency Details": "依赖详情", "Standard Library": "标准库",
    "Third-party Candidates": "第三方依赖候选", "Local Modules": "本地模块",
    "Dependency Declaration Details": "依赖声明详情", "Resource Details": "资源详情",
    "Git Details": "Git 详情", "Tracked files": "已跟踪文件",
    "Git is unavailable.": "Git 不可用。", "No accessible Git working tree.": "未找到可访问的 Git 工作区。",
    "Git command failed.": "Git 命令执行失败。",
    "Some checks could not be fully verified.": "部分检查无法完整验证。",
    "Passed checks": "通过的检查", "Warnings": "警告", "Errors": "错误", "Skipped checks": "跳过的检查",
    "Status": "状态", "Duration": "耗时", "Note": "备注",
    "Some checks are incomplete.": "部分检查未完成。",
    " Inspection Summary ": " 检查摘要 ", "Results may be incomplete.": "结果可能不完整。",
    "CHECKS PASSED": "检查通过", "REVIEW REQUIRED": "需要复核",
    "ERRORS DETECTED": "发现错误", "INCOMPLETE": "检查不完整",
    "{warnings} warnings, {errors} errors, {skipped} skipped checks.": "{warnings} 条警告，{errors} 个错误，跳过 {skipped} 项检查。",
    "Missing environment template ({count} variables)": "缺少环境变量模板（{count} 个变量）",
}

_language = "en"


def set_language(language):
    global _language
    _language = language


def tr(text):
    return ZH.get(text, text) if _language == "zh" else text
