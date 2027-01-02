# PyHandoff 与 PST1-Sol

[English](#english) · 适用于 PyHandoff 0.5.1

PyHandoff 本体可独立扫描、生成交付清单和执行 CI 检查。安装本体无需 NumPy、PyTorch、模型文件或 GPU。可选的 PST1-Sol 接口会对已有问题给出修复建议。

## 两个项目如何分工

| 项目 | 提供的内容 |
| --- | --- |
| PyHandoff | 静态检查、报告、交付清单、调用接口和结果校验 |
| PST1-Sol | 独立 Python 环境、推理代码、依赖、模型权重和安装说明 |

本体不会下载模型或自动寻找最新权重。请按照 PST1-Sol 项目的说明安装可信版本，并使用该项目给出的权重路径。权重无需放入 PyHandoff 仓库。

## 配置

当前接口需要扩展根目录下的 `.venv/Scripts/python.exe`（Windows）或 `.venv/bin/python`（Linux、macOS），以及 `sol/handoff.py` 和 `sol/diagnose.py`。移动安装目录后，可能需要按扩展说明重建虚拟环境。

在用户目录创建 `~/.config/pyhandoff/pst.json`。Windows 对应 `%USERPROFILE%\.config\pyhandoff\pst.json`。以下为示例，请替换两个路径。

```json
{
  "root": "D:/extensions/PST1-Sol",
  "bundle": "example/model.npz"
}
```

- `root` 填扩展根目录的绝对路径。
- `bundle` 填相对扩展根目录的权重路径或绝对路径。示例文件名不规定扩展的目录布局。
- 也可以同时设置 `PYHANDOFF_PST_ROOT` 和 `PYHANDOFF_PST_BUNDLE`。设置前者后会跳过配置文件。省略权重时会尝试旧版默认路径 `checkpoints/PST1-Sol-v0.1.0-alpha-gpu/best.npz`，建议显式指定。

## 调用与结果

```shell
pyhandoff check . --pst --browse --lang zh
pyhandoff check . --pst --json
pyhandoff check . --no-pst --manifest HANDOFF.md --lang zh
```

配置后，交互输入项目路径时会自动启用。普通 `check` 需要显式添加 `--pst`。在交互界面查看「问题 / Issues」底部，或读取 JSON 的 `pst.findings`。多项目报告在各自的 `projects` 项下查看。交付清单只使用静态检查结果。

`17/18` 表示 18 条问题中有 17 条建议通过接口校验。这个比例不能衡量模型准确率。`issue_index` 从 0 开始，对应同一工程的 `issues`。

| 状态 | 含义 |
| --- | --- |
| predicted | 原因、修复模板及优先级通过接口校验，建议仍需人工确认 |
| skipped | 当前模型或接口跳过该问题 |
| mismatch | 返回的原因、模板或优先级不符合接口预期，已隐藏建议 |
| pst.error | 配置、运行环境、模型文件或调用异常，静态报告仍可用 |

若提示不可用，依次核对根目录、解释器、权重路径和扩展版本。推理超时为 120 秒。建议不改变静态告警、严重程度或退出码。临时关闭用 `--no-pst`。永久停用时移除上述环境变量和用户配置，再移除独立扩展，无需修改 PyHandoff 源码。

## 数据与信任边界

启用后，PyHandoff 使用扩展自己的解释器运行本地进程。输入包括目标平台、规则号、文件位置、问题详情和置信度等字段，可能包含内部路径。进程继承本机环境和用户权限。仅使用可信扩展和权重，勿将私人配置或权重提交到本体仓库。

## English

PyHandoff works independently. This release includes an optional adapter. Obtain the runtime, dependencies and compatible weights from the separate PST1-Sol project. PyHandoff does not download or select the latest model.

1. Install a trusted extension with its own `.venv`, `sol/handoff.py` and `sol/diagnose.py`.
2. Set both `PYHANDOFF_PST_ROOT` (absolute extension directory) and `PYHANDOFF_PST_BUNDLE` (absolute or relative to that directory). Alternatively use the JSON example above in `~/.config/pyhandoff/pst.json`. An environment root overrides the file.
3. Run `pyhandoff check . --pst --browse` and scroll to the bottom of **Issues**. For automation, use `pyhandoff check . --pst --json` and inspect each project's `pst.findings`. The interactive path prompt enables configured review automatically. Use `--no-pst` to disable it.
4. The displayed fraction counts accepted suggestions. Accuracy requires independent evaluation. Unsupported or conflicting predictions are skipped or hidden. Review failures and the 120-second timeout leave static results and exit codes intact. Manifests contain static findings only.

The extension runs with your account permissions and inherits the environment. It receives issue metadata including paths, details and target platforms. To uninstall, clear the two variables and user configuration, then remove the independent extension.
