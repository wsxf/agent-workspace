# 术语表

| 术语 | 含义 |
|---|---|
| 技能 / Skill | 面向单一能力的可复用指令包，`SKILL.md` + 可选资源目录，在 WorkBuddy 技能市场安装后于对话中调用 |
| 专家 / Expert | 带人设与系统提示词的 Agent 包，`plugin.json` + `agents/*.md` + `avatars/`，在专家市场召唤 |
| 专家团 / Expert Team | 多 Agent 协作包，主理人通过 AgentTool 调度成员，含 `teamInfo`、`members`、`settings.json` |
| Buddy 应用 | 面向垂直行业的 AI Harness，在开放平台按六大维度配置，开箱即用 |
| 连接器 / MCP | 外部服务接入，专家可通过 `dependencies` 或 `.mcp.json` 声明依赖 |
| `plugin.json` | 专家 / 专家团的核心配置文件，位于 `.codebuddy-plugin/` |
| Agent 定义文件 | `agents/<agentName>.md`，YAML frontmatter + 系统提示词，不可声明 tools |
| `categoryId` | 开放平台 15 个行业分类之一，用于市场归类 |
| `quickPrompts` | 专家卡片推荐提示词，固定 3 条；第一条须等于 `defaultInitPrompt` |
| 包（package） | `skills/<name>/` 或 `experts/<name>/` 下可独立打包上传的目录 |
