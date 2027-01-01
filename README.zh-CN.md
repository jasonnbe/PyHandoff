# PyHandoff

**交付 Python 项目前，先查出换台电脑后可能出错的地方。**

[English](README.md) · Python 3.10 及以上 · [下载 v0.2.1](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.2.1)

项目在 Windows 上运行正常，部署到 Linux 服务器还缺什么？在项目目录里运行下面的命令，无需执行项目代码。

```shell
pyhandoff check . --target linux --lang zh
```

### 检查结果示例

```text
app.py
├── L1     PH401   winreg [linux]
├── L4     PH004   assets/logo.png
└── L5     PH501   ffmpeg [linux]
```

这个项目在第 1 行导入了 Windows 专属模块，第 4 行引用的图片找不到，第 5 行调用了 FFmpeg。部署前，给导入加上平台判断，补齐图片，再确认服务器上装有 FFmpeg。

## 快速开始

在虚拟环境中安装发行版，然后检查当前项目。

```shell
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.2.1/pyhandoff-0.2.1-py3-none-any.whl
pyhandoff check . -v --lang zh
```

从本地源码安装时，在 PyHandoff 源码目录运行 `python -m pip install .`。直接运行 `pyhandoff` 可交互输入路径。Git 检查会调用本机的 Git。

## 选择目标系统

在切换运行平台之前，提前发现潜在问题。

```shell
python -m pyhandoff check . --target windows
python -m pyhandoff check . --target linux --lang zh
python -m pyhandoff check . --target macos --json
python -m pyhandoff check . --target all
```

省略 `--target` 等同于 `all`。例如，在 `if sys.platform == "win32":` 内导入 winreg 不会触发 PH401。无条件导入时，Linux 和 macOS 会提示风险。工具也能识别 os.name、platform.system()、常见别名及简单 ImportError 回退。

JSON 的 target 表示所选系统。平台规则的 platforms 表示可能受影响的系统，外部程序规则的 platforms 表示可能执行调用的系统。confidence 为 low 时请人工核实，例如目标机器可能安装了同名命令。文件和 Git 状态仍在当前电脑检查。

## 生成报告

在 CI 中使用 `pyhandoff check . --strict` 可让警告触发非零退出码。分析错误仍返回 2，仅跳过检查不会触发失败。简单的 os.chdir 调用会改变后续相对路径的基准。目录未知或位于项目外时，JSON 资源记录包含 UNVERIFIED、原因 reason 和目录变化行 chdir_line。暂不跨函数传播工作目录变化。使用 -v 查看每处 PH404。

```shell
pyhandoff check . -q --lang zh
pyhandoff check . --json
pyhandoff check . --output handoff.json --lang zh
```

`-q` 摘要、`-v` 详情和 `--json` 纯 JSON 输出三选一。可附加 `--output 路径` 将报告写入新的 UTF-8 JSON 文件。已有文件不会被覆盖。

JSON 格式第 1 版包含工具版本、项目名、文件、依赖、资源、检查结果、问题、计数、诊断和摘要。规则编号及状态码不随语言变化。分享报告前请检查路径、环境变量名及诊断信息。

| 退出码 | 含义 |
| --- | --- |
| 0 | 扫描完成，仍需查看摘要中的警告和跳过项 |
| 1 | 未发现 Python 文件，或启用 `--strict` 后发现警告 |
| 2 | 参数、路径、输出或源码分析错误 |
| 130 | 用户取消 |

个别源码解析失败时仍会输出其他文件的结果。输入或输出失败时可能只向标准错误流写入诊断信息。

## 检查规则

| 规则 | 检查内容 |
| --- | --- |
| PH001 / PH003 / PH004 | 硬编码绝对路径、工作目录依赖、缺失资源 |
| PH101 / PH103 | requirements.txt 或 project.dependencies 中未声明的依赖、缺少依赖文件 |
| PH201 / PH202 | 未记录的环境变量、缺少 .env.example、.env.sample 或 .env.template 模板 |
| PH301 / PH302 | Git 未跟踪或忽略的资源 |
| PH401 / PH402 | Windows 或 Unix 专属模块 |
| PH403 / PH405 / PH407 | 平台特定命令、可执行文件和系统调用 |
| PH404 / PH406 / PH507 | 隐式文本编码、Windows 不兼容文件名、外部程序绝对路径 |
| PH501 | 按程序名汇总的外部依赖，如 ffmpeg 和 git |

解析器支持同一文件内的简单赋值、导入别名、字符串拼接、简单 f-string、os.path.join 和基于 `__file__` 的 pathlib 表达式。动态值可能被跳过，复杂平台判断仍可能触发警告。PH501 包含 shutil.which 等可用性探测，不验证软件是否已安装。未安装 Git 或项目不在 Git 工作区时会跳过 Git 检查。检查通过后仍应在接收方环境中试运行。

## 开发与验证

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
