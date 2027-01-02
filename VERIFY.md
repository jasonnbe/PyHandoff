# Verify · 0.6.0

## 从交付到验收

在 PyHandoff 源码目录运行。以下 CMD 示例假设 PyHandoff 的依赖已安装在本项目的 .venv 中，待交付项目位于同级的 PST\1。生成的文件必须使用新名称，避免覆盖上一次的证据。

~~~bat
.venv\Scripts\python.exe -m pyhandoff check ..\PST\1 --delivery --asset sol/PST1-Sol-v0.1.0-alpha.npz --hash-resources --manifest pst-handoff.json --lang zh
.venv\Scripts\python.exe -m pyhandoff verify pst-handoff.json --root ..\PST\1 --venv ..\PST\1\.venv --output pst-verify.json --lang zh -v
~~~

1. 发送者先检查清单，随项目提供 JSON。清单可能包含本地文件路径、模块名和环境变量名，分享前请审阅。它不会打包文件。
2. 接收者取得同一版本的代码和权重。示例中的权重文件应放在代码根目录下的 `sol/PST1-Sol-v0.1.0-alpha.npz`。模型权重独立分发时，代码仓库可能会忽略它。
3. 在接收端运行第二行，把 `--root` 和 `--venv` 改为实际目录。省略根目录时使用清单所在目录，多工程使用扫描时对应的公共根。省略虚拟环境时检查当前解释器。
4. 遇到问题可用 `python -m pyhandoff --explain PH611 --lang zh` 查看建议。修改代码或清单要求后重新生成清单。

## 检查范围

| 参数 | 作用 |
| --- | --- |
| `check --delivery` | 检查动态资源候选、空文件、LFS 指针、失效链接、版本冲突、依赖来源、配置和 Git 状态。常规扫描默认关闭 |
| `--asset 路径` | 将不能静态推断的必需文件加入清单。可重复，仅限单工程根目录内的相对文件路径，不接受链接 |
| `--hash-resources` | 仅配合 JSON 清单使用。读取状态为 FOUND 的普通资源，跳过 LFS 指针。大文件会增加耗时。校验值只能核对内容一致性，需另行确认清单来源 |
| `verify --extra plot` | 核对 pyproject.toml 中指定的 project.optional-dependencies 组，可重复。多工程只在定义该组的项目生效 |
| `--include-aux` | 包含测试、示例、工具等辅助源码及其引用的依赖和资源 |
| `--json` / `--output FILE` | 分别将验证结果输出到标准输出或新 JSON 文件。verify 读取的是 --manifest 生成的 JSON，普通扫描报告或 Markdown 不能用于验收 |
| `-q` / `-v` | 仅摘要或显示跳过项与修复建议 |

**结果**  READY 表示本次清单核对通过。REVIEW REQUIRED 表示需要人工复核。NOT READY 表示发现明确不满足的条件。verify 默认在有错误时返回 1，加 `--strict` 后警告也返回 1。输入、参数或输出失败返回 2，其余返回 0。

**边界**  验证不运行目标源码、虚拟环境解释器或外部程序，不安装依赖，不加载 .env，不请求远程服务。指定虚拟环境时只读取 pyvenv.cfg 和对应 site-packages，不解析继承的系统包或 .pth。平台、PATH 和环境变量来自当前进程，程序搜索优先使用指定环境的 Scripts 或 bin。只报告环境变量名和检查状态。GPU、字体、服务和动态路径仍需人工确认。声明检查覆盖常见静态写法，不求解完整依赖树。Git 超前数量基于本地上游引用，可能滞后。配置解析限根目录常见 JSON/TOML 配置、Pipfile 及引用的 TOML 文件，单个文件上限为 2 MB。

## English quick start

Install PyHandoff 0.6.0 or use a checkout with its dependencies installed. The sender creates a new inventory and shares it alongside the project. The recipient supplies their own project directory and virtual environment.

~~~shell
python -m pyhandoff check ./app --delivery --asset models/network.bin --hash-resources --manifest handoff.json
python -m pyhandoff verify handoff.json --root ./app --venv ./app/.venv --output verification.json -v
~~~

Repeat `--asset` for additional regular files relative to one project root. Only FOUND resources receive checksums, excluding LFS pointers. Trust the manifest separately. Review paths and variable names before sharing. Add `--extra GROUP` for selected pyproject optional groups or `--include-aux` for auxiliary sources and their imports. Use `--json` for stdout. Existing output files are preserved.

Verification reads local metadata without launching the selected interpreter, installing packages or contacting services. It uses the current platform, PATH and environment variables, with the selected virtual environment's executable directory first. Inherited site packages and .pth entries are outside the explicit virtual environment check. Verify hardware, services and unresolved inputs manually. The Git comparison uses local references only.

The schema version remains 1. Handoff projects add runtime_requirements, extras, source_files, auxiliary_sources, delivery_findings and optional sha256. Older inventories trigger a review warning for missing evidence. Verification JSON has command, version, python, extras, include_aux, projects and summary. Each project contains checks with rule, status, subject, reason and optional actual/expected values. READY covers the checked inventory only. Exit codes are 0 for success or warnings, 1 for errors or strict warnings, and 2 for invalid input or output failures.
