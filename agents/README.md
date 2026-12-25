# Workspace Agents

本目录存放本机编码 Agent（Claude / Codex / Comate）使用的 subagent 定义。`install.sh` 会把本目录软链到各平台入口。

| Agent | 用途 |
|---|---|
| [architect](architect.md) | 方案设计、边界定义与实现完成后的验收审核 |
| [senior-engineer](senior-engineer.md) | 按既定方案实现包结构、脚本与文档 |
| [qa-engineer](qa-engineer.md) | 设计校验用例、运行结构与 CLI 验证 |
| [devops-engineer](devops-engineer.md) | 校验打包脚本、发布流程与环境配置 |

格式说明：frontmatter 含 `name`、`description`，正文为职责与工作原则。WorkBuddy 专家包的 Agent 定义文件格式不同（见 `docs/development/package-formats.md`），不要混用。
