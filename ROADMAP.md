# PyHandoff roadmap

每个版本围绕一个交付问题迭代。以下顺序可根据用户反馈调整。

| 版本 | 主题 | 主要目标 | 状态 |
| --- | --- | --- | --- |
| v0.1.0 | Foundation | 基础静态交付检查、终端及 JSON 报告 | 已发布 |
| v0.2.0 | CrossBridge | 目标系统、平台保护分支、外部程序依赖 | 已发布 |
| v0.3.0 | DeepScan | 跨文件变量追踪、笔记本、Smart Tree 交互搜索和依赖声明 | 已发布 |
| v0.3.1 | DeepScan | 独立规则状态、检查完整度与辅助依赖分类 | 已发布 |
| v0.4.0 | Global | 工程根目录识别、Python 版本范围、离线交付模拟与增量扫描 | 已发布 |
| v0.5.0 | Project Delivery | 交付清单、运行入口、版本证据与 Git 提交核对 | 已发布 |
| v0.5.1 | Runtime Checks | 运行条件、规则目录、SARIF 导出 | 已发布 |
| v0.6.0 | Verify | 交付审查、可选依赖组、关键文件校验和接收方环境验证 | 已发布 |
| v0.7.0 | Connect | 插件系统、HandoffMind 接入 | 计划 |
| v0.8.0 | Automation | 提供面向用户仓库的 GitHub Action、CI/CD 集成 | 计划 |
| v0.9.0 | Experience | 终端视觉、主题与交互 | 计划 |
| v1.0.0 | Stable | 稳定性、性能与兼容性验证 | 计划 |

## CrossBridge

Know what breaks before switching platforms.

- P0 覆盖 Windows、Linux、macOS 和全部平台四种目标。确认匹配的平台保护分支不会触发不相容警告，错误保护仍有提示。
- P0 检查常见 subprocess、os.system、os.popen 调用，按外部程序汇总引用。未知条件降低置信度。
- P1 检查文本编码、Windows 文件名、可执行文件和外部程序绝对路径，在 JSON 中标明目标和风险平台。
- 发布验证包括三系统回归测试及发行包安装检查。

## Verify

- 发送方检查 Git 交付状态、依赖约束、配置文件与关键资源。
- 接收方核对实际 Python 环境、依赖、环境变量、外部程序和文件完整性。
- 将 v0.5.1 的服务、网络、字体和硬件风险列入人工复核，不主动连接服务。
- 发布前在 Windows、Linux、macOS 分别验证，并检查安装包中的命令入口。
