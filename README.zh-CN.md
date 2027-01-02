# PyHandoff

**交付 Python 项目前，先查出换台电脑后可能出错的地方。**

[English](README.md) · Python 3.10 及以上 · [下载 v0.6.0](https://github.com/jasonnbe/PyHandoff/releases/tag/v0.6.0)

项目在 Windows 上运行正常，部署到 Linux 服务器还缺什么？在项目目录里运行下面的命令，无需执行项目代码。

```shell
pyhandoff check . --target linux --lang zh --manifest HANDOFF.md
```

**v0.6.0 · Verify** 支持[接收方环境验证](VERIFY.md)，可核对 Python 版本、已安装依赖和关键文件。

~~~shell
python -m pyhandoff check . --delivery --hash-resources --manifest handoff.json --lang zh
python -m pyhandoff verify handoff.json --venv .venv --lang zh
~~~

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
python -m pip install https://github.com/jasonnbe/PyHandoff/releases/download/v0.6.0/pyhandoff-0.6.0-py3-none-any.whl
pyhandoff check . -v --lang zh
```

从本地源码安装时，在 PyHandoff 源码目录运行 `python -m pip install .`。直接运行 `pyhandoff` 可交互输入路径。Git 检查会调用本机的 Git。

## 0.5.1 · 运行环境检查

感谢 [@XOX-zip](https://github.com/XOX-zip) 的 [PR #1](https://github.com/jasonnbe/PyHandoff/pull/1)，带来了 7 条新规则、规则目录、SARIF 导出和健康评分。

- 用 pyhandoff rules --lang zh 查看规则与建议。用 pyhandoff check . --sarif handoff.sarif 导出 SARIF 2.1.0。
- PH505 检查显式硬件使用。单独探测 CUDA 可用性不会触发告警。显式使用 GPU 时，请确认是否有 CPU 回退路径。
- 评分从 100 分起，每个错误扣 25 分、警告扣 5 分、部分检查扣 2 分、跳过检查扣 3 分。存在动态执行代码再扣 5 分，最低 0 分。分数用于安排复核顺序，不能保证项目能够运行。
- PH204 只显示疑似敏感配置的变量名。公开报告前仍需检查路径、主机名和其他诊断信息。

## 项目交付清单 · 0.5.0

把生成的 HANDOFF.md 连同项目一起交给接收者。

~~~shell
python -m pyhandoff check . --manifest HANDOFF.md --lang zh
python -m pyhandoff check . --manifest handoff.json --incremental
~~~

清单按工程列出工作目录、Python 版本依据、候选入口、依赖声明和版本限制、配置变量名、外部程序、资源及待确认输入。Markdown 面向接收者，JSON 的 projects 数组便于自动处理。可同时使用 --output 另存完整扫描报告。为保护现有文件，请为每次导出选择新文件名。

- 先核对入口和参数。命令行入口来自 pyproject.toml 的 project.scripts，其他入口根据 __main__.py、主程序判断和常见文件名推测。pytest 的 testpaths 参与文件角色分类。声明可能来自可选组或开发组，请按项目实际用途选择。
- Git 默认对照 HEAD，也可用 --virtual-clone REV 指定本地提交。清单区分已识别输入在提交中的缺失、暂存区差异和工作区修改。无可读提交时标明无法验证。未覆盖未引用资源、目录内容、LFS 对象和远端推送状态。
- 默认保留绝对路径及工程外路径供复核。只对可信项目加 --verify-external，使用发送方文件系统元数据核对本机路径，跳过显式 UNC 路径。即使本机存在，交付风险仍会保留。
- 不导出环境变量的值。文件名、路径和模块名可能包含内部信息，分享前请检查。不会执行目标代码、安装依赖或验证启动成功。

## Global · 0.4.0

自动识别嵌套工程，估计 Python 版本范围，检查指定 Git 提交中遗漏的源码和资源。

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
pyhandoff check . --sarif handoff.sarif --lang zh
pyhandoff rules --json --lang zh
```

`-q` 摘要、`-v` 详情和 `--json` 纯 JSON 输出三选一。可附加 `--output 路径` 将报告写入新的 UTF-8 JSON 文件，或用 `--sarif 路径` 新建 SARIF 2.1.0 报告以接入代码扫描平台。已有文件不会被覆盖。`pyhandoff rules` 无需扫描即可列出全部规则和建议。JSON 摘要新增 `score` 与 `grade` 健康评分，便于快速判断交付质量。

JSON 格式第 1 版包含工具版本、项目名、文件、依赖、资源、检查结果、问题、计数、诊断和摘要。规则编号及状态码不随语言变化。分享报告前请检查路径、环境变量名及诊断信息。

| 退出码 | 含义 |
| --- | --- |
| 0 | 扫描完成，仍需查看摘要中的警告和跳过项 |
| 1 | 未发现 Python 文件，或启用 `--strict` 后发现警告 |
| 2 | 参数、路径、输出或源码分析错误 |
| 130 | 用户取消 |

个别源码解析失败时仍会输出其他文件的结果。输入或输出失败时可能只向标准错误流写入诊断信息。

### 0.4.0 · 自动识别工程根目录

扫描存放多个版本的目录时，PyHandoff 会在所选范围内寻找 `pyproject.toml`、`requirements.txt`、`Pipfile`、`setup.cfg`、`setup.py` 等依赖声明。所选目录已有声明时，优先保留该目录，同时识别有独立打包配置和源码布局的子工程。没有声明时，扫描器还会识别 `src/包名/__init__.py`、脚本与包并列等常见布局。无明确证据时保留原目录，单文件扫描不变。

例如扫描 `workspace` 时，若工程位于 `workspace/1/sol`，本地导入、资源和依赖检查均以 `1/sol` 为基准。不同版本分开检查，外层散落的源码单独保留。容器和子工程的忽略规则都生效。用 `--no-auto-root` 固定原目录。

单工程 JSON 增加 `project_root`（相对扫描入口）和 `root_marker`（识别依据）。多工程返回 `workspace`、`projects` 和汇总 `summary`，每个项目的文件名相对自身根目录。脚本若依赖原有单工程结构，可使用 `--no-auto-root`。

### 可选 AI 扩展

PyHandoff 可独立完成扫描和清单导出。PST1-Sol 运行环境和模型权重由独立项目提供。详见 [AI 接入、配置与故障排查](AI.md)。

### Python 版本范围

普通扫描和交互视图会显示 Python 最低版本估计、上限及语法依据。用 `python -m pyhandoff check . -v --lang zh` 查看本地依赖的版本要求。例如 `>=3.9,!=3.11.*,<3.13` 排除 3.11 系列及 3.13 以上版本。未设上限不能证明未来版本兼容。

按优先顺序读取 pyproject.toml（含常见 Poetry 写法）、setup.cfg、setup.py 字面量。Pipfile 目标单独显示。项目版本估计优先使用核心源码语法和项目声明。辅助文件语法单列。若没有核心文件，则使用所选文件。工程 .venv 中直接核心依赖的 Requires-Python 单独显示，不改变项目版本估计。不会激活环境或导入依赖。

JSON 的 `python_version.minimum` 和 `upper_bound` 表示声明与源码合并后的边界，`environment` 进一步计入已识别的本地依赖。版本要求冲突时请查看 `conflict`。扫描器只估计常规正式版范围，不验证每个标准库 API、间接依赖、动态代码或各 Python 版本上的实际运行效果。

### 0.4.0 · 离线交付模拟与增量扫描

```shell
python -m pyhandoff check . --virtual-clone HEAD --lang zh
python -m pyhandoff check . --impact Assets/player.png --lang zh
python -m pyhandoff check . --incremental --json
python -m pyhandoff --explain PH311 --lang zh
python -m pyhandoff check . --ignore-rule PH404
```

默认检查 Git 索引。用 `--virtual-clone HEAD` 或本地提交号，对照该提交的文件清单检查**当前工作区**所选源码及其本地引用资源。已暂存但尚未提交的文件仍可能遗漏。此模式不联网、不切换分支，不比较文件内容，也不模拟 LFS、子模块、归档过滤或安装过程。找不到提交会返回 2。

| 规则 | 检查对象 |
| --- | --- |
| PH008 | 相对路径或符号链接指向工程外的资源。绝对路径由 PH001 提示 |
| PH009 | 引用和实际磁盘文件的大小写不一致，包括目录名 |
| PH109 | 顶层模块或包与扫描器所用 Python 版本的标准库重名 |
| PH205 | 索引或指定提交中的 .env 及其变体，排除常见模板。只检查文件名 |
| PH311 | 缺少扫描到的源码，包括被 Git 忽略的文件 |
| PH312 | 指定提交中缺少本地引用资源。同一资源合并引用位置 |

`--impact` 接受相对识别到的工程根目录的路径；问号标出不确定引用。任意运行时路径可能无法定位。用 `--ignore-rule` 可重复排除规则，PARSE 错误始终保留。`project_type` 根据核心导入和布局推测项目类型，`file_roles` 区分源码与辅助文件。JSON 第 1 版增加 `delivery`、可选的 `impact` 和 `incremental`，规则的 `coverage_percent` 在无法可靠计算时为 null。参见 [报告结构](report.schema.json)。

`--incremental` 是可选原型。每次计算源码内容摘要，复用未变文件的静态结果，重新检查资源读取、依赖声明和 Git 状态。变更已索引的跨模块定义会沿引用关系使受影响文件失效。变更文件集合或目标平台可能导致全部重算。JSON 缓存可能含路径及诊断信息，位于用户缓存目录的 PyHandoff 子目录（Windows 为 %LOCALAPPDATA%），关闭选项即可跳过缓存。

### 0.4.0 的检查状态

每条规则单独报告。原先的 PH101/103 和 PH201/202 各自拆开，PARSE 显示源码解析结果。JSON 中 `severity` 表示 WARN、ERROR 或空值，`coverage` 表示 COMPLETE、PARTIAL、SKIP 或 N/A。发现问题时 `status` 优先显示严重程度。一条规则可同时有警告且仅部分完成，因此摘要中的警告条数与部分完成的规则数不能直接相加。

`-v` 显示已检查对象及未确定数量。JSON 中 `inspected` 的单位见 `unit`，`analyzed_files` 记录已分析的文件数，`unresolved` 和 `reasons` 记录未确定项及原因。SKIP 表示条件不足，N/A 表示没有适用对象。运行时生成的代码单独提示，无法读取的源码仍可能影响多条规则。

按扫描根目录下的相对路径区分依赖。仅在示例、工具、测试、文档和基准测试中出现的未声明依赖列入 `auxiliary_dependencies`，不单独触发严格模式失败。核心代码也使用时仍检查 PH101/PH103。目录命名只能辅助判断，使用非标准布局时请核对 `dependency_usage` 中的引用文件。

### 大项目扫描与目录浏览

终端原地显示解析和分析两个阶段的进度。PyCharm Run 用回车符更新同一行，并保留完成进度。`--json` 和 `-q` 不显示进度。

在 Windows Terminal 或 PyCharm 的 **Terminal** 中运行 `python -m pyhandoff check . --browse --lang zh` 使用鼠标和方向键。启动后手动输入项目路径时，任意规模的项目都会进入交互视图。普通 `check` 不等待输入。

PyCharm 的普通 **Run** 窗口不支持鼠标控制时，直接运行 `main.py`，输入路径，看到 `PyHandoff >` 后输入命令并回车。输入文件名或 `PH404` 搜索，输入列表序号打开目录或查看文件问题。`..` 返回，`ls` 显示当前目录，`n` 和 `p` 翻页，`checks`、`issues`、`data`、`notes` 分别显示检查、问题、依赖与资源、诊断，`q` 退出当前工程。

Smart Tree 为每个目录汇总子目录中的错误和警告。同一条问题有多个引用时，每个相关目录只计一次。项目级问题计入根目录。目录和文件分组排列，各组按错误数、警告数降序排列。进入交互视图时，默认展开有问题的分支，定位到问题总数最多的目录。左右键收起或展开，再按一次可前往父目录或第一个子项。上下键移动选中项。

交互界面左侧显示目录和选中文件的详情，右侧可点击「检查」「问题」「依赖与资源」「诊断」查看整个项目的报告。两侧可独立滚动。按 `F` 在分栏和全宽报告之间切换。

点击 ▼ 收起、▶ 展开，滚轮滚动，点击文件查看行号和问题详情。也可用方向键和回车，`a` 全部展开，`c` 全部收起，`r` 聚焦问题，`Q` 在本次原始报告与交互视图间切换，`Ctrl+Q` 退出。Textual 在原位更新目录，不重复扫描。普通 Run 窗口可能不支持鼠标输入，强制彩色输出无法启用鼠标。非交互输出可用 `--tree issues` 或 `--tree all` 控制展开范围，`-v` 默认显示完整目录树。

按 `/` 或 `Ctrl+F`，输入文件名、部分相对路径或规则编号（如 `PH404`、`404`），回车定位。`F3`、`Shift+F3` 切换下一处和上一处，Esc 清除搜索。项目级问题定位到根目录。可以用 `--reference previous.txt` 加载一份 UTF-8 文本，在 `Q` 打开的「参考报告」页查看。搜索索引只基于本次扫描，退出后不会自动保存。

## 检查规则

| 规则 | 检查内容 |
| --- | --- |
| PH001 / PH003 / PH004 | 硬编码绝对路径、工作目录依赖、缺失资源 |
| PH005 | 通过 Path.home、expanduser 或 ~ 路径依赖用户主目录 |
| PH006 | 缺失输入目录，或把普通文件当成目录读取 |
| PH101 / PH103 | requirements.txt 或 project.dependencies 中未声明的依赖、缺少依赖文件 |
| PH201 / PH202 / PH204 | 未记录的环境变量、缺少环境模板、模板中可能包含真实密钥 |
| PH301 / PH302 | Git 未跟踪或忽略的资源 |
| PH401 / PH402 | Windows 或 Unix 专属模块 |
| PH403 / PH405 / PH407 | 平台特定命令、可执行文件和系统调用 |
| PH404 / PH406 / PH507 | 隐式文本编码、Windows 不兼容文件名、外部程序绝对路径 |
| PH501 | 按程序名汇总的外部依赖，如 ffmpeg 和 git |
| PH502 / PH503 | 硬编码网络地址、数据库或本地服务依赖 |
| PH504 / PH505 / PH506 | 系统字体、GPU 或硬件访问、区域设置与时区假设 |

解析器支持简单赋值和跨文件常量、导入别名、字符串拼接、简单 f-string、os.path.join 和基于 `__file__` 的 pathlib 表达式。

PH006 检查 `os.listdir`、`os.scandir`、`Path.iterdir`、`shutil.copytree` 和部分 TensorFlow、Keras 数据集或模型目录。目录内容是否齐全仍需单独验证。JSON 的 `resources` 会保留受存在性判断或简单缺失回退保护的引用（`OPTIONAL`），以及紧接创建操作的读取（`GENERATED`）。可用 `--impact` 查找这些引用。

项目扫描会把示例、测试和工具脚本中的环境变量单列在 `auxiliary_environment`。直接扫描单个文件仍会检查它的环境配置。除常用模板外，也识别 `.env.dist`、`.env.defaults`、`example.env` 和 `sample.env`。

使用 `-v` 查看全部动态调用。JSON 的 `resources` 记录已确定的资源引用，`dynamic` 单独列出文件、行号、原因和候选值。分支、字面量循环、推导式、集合取值、环境变量默认值和简单读取封装都可产生候选路径。仅候选文件缺失不会触发 PH004。动态导入和命令也可列出候选模块或程序名。每个表达式最多保留 16 个不同候选值，函数追踪最多嵌套 8 层。运行时输入、复杂对象状态和生成的代码仍可能无法确定。扫描器不会执行被检查的代码，也不会读取本机环境变量的值来推断路径。复杂平台判断仍可能触发警告。PH501 包含 shutil.which 等可用性探测，不验证软件是否已安装。未安装 Git 或项目不在 Git 工作区时会跳过 Git 检查。检查通过后仍应在接收方环境中试运行。

## 开发与验证

```shell
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```
