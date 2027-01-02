# PyHandoff

**交付 Python 项目前，先查出换台电脑后可能出错的地方。**

[English](README.md) · Python 3.10 及以上 · [下载 v0.3.1](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.3.1)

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
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.3.1/pyhandoff-0.3.1-py3-none-any.whl
pyhandoff check . -v --lang zh
```

从本地源码安装时，在 PyHandoff 源码目录运行 `python -m pip install .`。直接运行 `pyhandoff` 可交互输入路径。Git 检查会调用本机的 Git。

## DeepScan · 0.3.1

现在可以单独检查脚本、笔记本，也可以扫描整个项目。在终端使用 `--browse`，按文件名或规则编号定位问题。

```shell
python -m pyhandoff check . --browse --lang zh
python -m pyhandoff check train.py --verbose --lang zh
python -m pyhandoff check analysis.ipynb --json
python -m pyhandoff check . --stubs --exclude "generated/*" --exclude "vendor"
python -m pyhandoff check . --no-notebooks --target linux
```

- 目录扫描默认包含 .py、.pyw 和 .ipynb。使用 --stubs 加入 .pyi。项目根目录的 .pyhandoffignore 每行填写一个名称或通配符路径，用正斜杠分隔目录，# 开头的行是注释。暂不支持反向匹配或逐层读取忽略文件。
- 按文档顺序分析 Python 笔记本，JSON 中的 cell 和 cell_line 表示单元格及格内行号。跳过魔法命令行、魔法命令单元格、Shell 命令和输出，不推断这些命令产生的状态。
- 支持跨模块常量、相对导入、src 布局、字典和序列静态取值、简单字符串格式化及包含局部赋值、默认参数和末尾 return 的短函数。支持包内转导出和跨文件嵌套调用。单文件模式以父目录为根目录，不跟踪其他模块。
- 识别数据分析、机器学习、图像、音频、文档和压缩文件等常见库的静态文件读取。详见[读取接口清单](pyhandoff/core/readers.py)。
- 合并本地 requirements 引用、PEP 621 可选依赖、依赖组、Poetry、PDM、uv、Pipfile、setup.cfg 和 setup.py 中的字面量列表。开发依赖也计入声明，不安装包、不判断版本或环境标记是否满足。
- 语法支持取决于运行 PyHandoff 的解释器。请使用能解析项目源码的 Python 版本。动态导入需能静态确定模块名。运行时依赖检查会排除有 ImportError 保护的可选导入及仅用于类型检查的分支。

### PyCharm 运行窗口颜色

在运行配置的环境变量中填写 `PYTHONUNBUFFERED=1;PYHANDOFF_FORCE_COLOR=1`，重新运行即可强制输出 ANSI 真彩色。未设置或设为 `0` 时使用 Rich 自动检测。显式强制颜色会覆盖 `NO_COLOR`，不会影响 JSON 输出。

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

### 0.3.1 的检查状态

每条规则单独报告。原先的 PH101/103 和 PH201/202 各自拆开，PARSE 显示源码解析结果。JSON 中 `severity` 表示 WARN、ERROR 或空值，`coverage` 表示 COMPLETE、PARTIAL、SKIP 或 N/A。发现问题时 `status` 优先显示严重程度。一条规则可同时有警告且仅部分完成，因此摘要中的警告条数与部分完成的规则数不能直接相加。

`-v` 显示已检查对象及未确定数量。JSON 中 `inspected` 的单位见 `unit`，`analyzed_files` 记录已分析的文件数，`unresolved` 和 `reasons` 记录未确定项及原因。SKIP 表示条件不足，N/A 表示没有适用对象。运行时生成的代码单独提示，无法读取的源码仍可能影响多条规则。

按扫描根目录下的相对路径区分依赖。仅在示例、工具、测试、文档和基准测试中出现的未声明依赖列入 `auxiliary_dependencies`，不单独触发严格模式失败。核心代码也使用时仍检查 PH101/PH103。目录命名只能辅助判断，使用非标准布局时请核对 `dependency_usage` 中的引用文件。

### 大项目扫描与目录浏览

终端原地显示解析和分析两个阶段的进度。PyCharm Run 用回车符更新同一行，并保留完成进度。`--json` 和 `-q` 不显示进度。

在 Windows Terminal 或 PyCharm 的 **Terminal** 中运行 `python -m pyhandoff check . --browse --lang zh`。超过 30 个文件时，默认展开有警告或错误的分支。启动后手动输入项目路径时，大项目会自动进入交互视图。普通 `check` 不等待输入。

Smart Tree 为每个目录汇总子目录中的错误和警告。同一条问题有多个引用时，每个相关目录只计一次。项目级问题计入根目录。目录和文件分组排列，各组按错误数、警告数降序排列。进入交互视图时，默认展开有问题的分支，定位到问题总数最多的目录。左右键收起或展开，再按一次可前往父目录或第一个子项。上下键移动选中项。

交互界面左侧显示目录和选中文件的详情，右侧可点击「检查」「问题」「依赖与资源」「诊断」查看整个项目的报告。两侧可独立滚动。按 `F` 在分栏和全宽报告之间切换。

点击 ▼ 收起、▶ 展开，滚轮滚动，点击文件查看行号和问题详情。也可用方向键和回车，`a` 全部展开，`c` 全部收起，`r` 聚焦问题，`Q` 在本次原始报告与交互视图间切换，`Ctrl+Q` 退出。Textual 在原位更新目录，不重复扫描。普通 Run 窗口可能不支持鼠标输入，强制彩色输出无法启用鼠标。非交互输出可用 `--tree issues` 或 `--tree all` 控制展开范围，`-v` 默认显示完整目录树。

按 `/` 或 `Ctrl+F`，输入文件名、部分相对路径或规则编号（如 `PH404`、`404`），回车定位。`F3`、`Shift+F3` 切换下一处和上一处，Esc 清除搜索。项目级问题定位到根目录。可以用 `--reference previous.txt` 加载一份 UTF-8 文本，在 `Q` 打开的「参考报告」页查看。搜索索引只基于本次扫描，退出后不会自动保存。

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

解析器支持简单赋值和跨文件常量、导入别名、字符串拼接、简单 f-string、os.path.join 和基于 `__file__` 的 pathlib 表达式。

使用 `-v` 查看全部动态调用。JSON 的 `resources` 记录已确定的资源引用，`dynamic` 单独列出文件、行号、原因和候选值。分支、字面量循环、推导式、集合取值、环境变量默认值和简单读取封装都可产生候选路径。仅候选文件缺失不会触发 PH004。动态导入和命令也可列出候选模块或程序名。每个表达式最多保留 16 个不同候选值，函数追踪最多嵌套 8 层。运行时输入、复杂对象状态和生成的代码仍可能无法确定。扫描器不会执行被检查的代码，也不会读取本机环境变量的值来推断路径。复杂平台判断仍可能触发警告。PH501 包含 shutil.which 等可用性探测，不验证软件是否已安装。未安装 Git 或项目不在 Git 工作区时会跳过 Git 检查。检查通过后仍应在接收方环境中试运行。

## 开发与验证

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
