# 包结构与字段规范

本文是可操作的 WorkBuddy 包速查；权威来源是 WorkBuddy 开放平台文档，冲突时以平台为准。

## 技能包

```
{skill-name}/
├── SKILL.md          # 必须
├── references/       # 可选：@references/xxx.md 引用
├── scripts/          # 可选：Bash 调用
└── templates/        # 可选
```

`SKILL.md` frontmatter：

```yaml
---
name: your-skill-name
display_name: 中文展示名
display_name_en: English Display Name
description: 一句话说明用途和触发词
description_zh: 简短中文介绍
description_en: Brief English introduction
examples_zh:
  - "案例 1"
examples_en:
  - "example 1"
version: 1.0.0
author: "wsxf"
allowed-tools: Read, Bash   # 可选
---
# 技能指令正文
```

约束：`name` 小写字母与连字符；`version` 语义化版本；`author` 必填。

## 专家包

```
my-expert/
├── .codebuddy-plugin/plugin.json
├── avatars/<name>.png        # 512×512, PNG/JPG, ≤500KB
├── agents/<agentName>.md
├── skills/<skill>/SKILL.md   # 可选，字段同上
├── .mcp.json                 # 可选
└── README.md
```

`plugin.json` 关键约束：

| 字段 | 约束 |
|---|---|
| `name` / `plugin` | 小写字母 + 连字符；两者必须一致 |
| `expertType` | 专家 `"agent"`，专家团 `"team"` |
| `agentName` | 对应 `agents/<agentName>.md`，不含 `.md` |
| `displayDescription.zh` | 40–50 个中文字符 |
| `defaultInitPrompt` | 必须与 `quickPrompts[0]` 完全一致 |
| `tags` | 固定 3 个，`{en, zh}` 对象 |
| `quickPrompts` | 固定 3 个，`{en, zh}` 对象 |
| `categoryId` | 取自平台 15 个行业分类 |
| `avatar` | 相对包根路径，如 `avatars/expert.png` |

行业分类（`categoryId`）：`01-ProductDesign`、`02-Engineering`、`03-GameSpatial`、`04-DataAI`、`05-MarketingGrowth`、`06-ContentCreative`、`07-SalesCommerce`、`08-FinanceInvestment`、`09-OperationsHR`、`10-ProjectQuality`、`11-SecurityCompliance`、`12-IndustryConsultant`、`13-TencentZone`、`14-WorldWise`、`15-Education`。

## 专家团包

```
my-team/
├── .codebuddy-plugin/plugin.json
├── settings.json               # 必须，声明主理人
├── avatars/{team,lead,member}.png
├── agents/{team-prefix}-team-lead.md + 成员 md
├── skills/
├── .mcp.json
├── bin/
└── README.md
```

`plugin.json` 在专家基础上增加 `teamInfo`、`members`；主理人 Agent 文件名需带专家团前缀。

## Agent 定义文件

```markdown
---
name: my-expert
description: English description used by AI to decide activation
displayName:
  en: "Name"
  zh: "名称"
profession:
  en: "Profession"
  zh: "职业头衔"
maxTurns: 100
---
# 系统提示词
```

不可声明 `tools`。可用内置工具：Read、Write、Grep、Glob、Bash、WebSearch、WebFetch、AgentTool（主理人）、SendMessage（主理人）。

## 头像 / 素材

- 专家头像：PNG（推荐）或 JPG，512×512 px，≤500KB。
- Buddy 应用 icon：16×16 设计格，线宽 1.2px，圆角平滑。
- 专家页精选场景背景图：792×240 px，日间/夜间各一套。
