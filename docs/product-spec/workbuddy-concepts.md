---
title: WorkBuddy 开放平台文档 - 专家
source: https://open.workbuddy.cn/docs/expert
last_verified: 2026-12-25
---

# WorkBuddy 平台概念

## Contents
- 五类可发布能力：技能、专家、专家团、Buddy 应用、连接器
- 各自的展示位置、包结构与核心字段
- 发布与审核流程

## Key Information

### 1. 技能（Skill）
- **展示位置**：WorkBuddy 客户端左侧【专家·技能·连接器】→【技能】→技能市场；安装后在对话中调用。
- **创建入口**：技能市场右上角【添加技能】→【创建技能】，或开放平台提交 zip。
- **包结构**：`{skill-name}/SKILL.md`（必须）+ 可选 `references/`、`scripts/`、`templates/`。
- **`SKILL.md`**：YAML frontmatter + Markdown 正文。必填字段：`name`、`display_name`、`display_name_en`、`description`、`description_zh`、`description_en`、`version`、`author`；可选：`allowed-tools`、`examples_zh`、`examples_en`。

### 2. 专家（Expert）
- **展示位置**：左侧【专家·技能·连接器】→【专家】→专家市场；点击【召唤专家】进入对话。
- **创建入口**：【我的专家】→【创建专家】，或开放平台提交 zip。
- **包结构**：
  ```
  my-expert/
  ├── .codebuddy-plugin/plugin.json   # 核心配置（必须）
  ├── avatars/expert.png              # 512×512 PNG/JPG，≤500KB
  ├── agents/my-expert.md             # Agent 定义（必须）
  ├── skills/                         # 可选，技能目录
  ├── .mcp.json                       # 可选，内置 MCP / 连接器依赖
  └── README.md
  ```
- **`plugin.json` 必填**：`name`、`version`、`description`（英文）、`author{name,email}`、`agents[]`、`expertType`（`"agent"`）、`agentName`、`displayName{en,zh}`、`profession{en,zh}`、`displayDescription{en,zh}`（中文 40–50 字）、`avatar`、`categoryId`、`defaultInitPrompt{en,zh}`（必须与 `quickPrompts[0]` 一致）、`plugin`（与 `name` 一致）、`tags`（固定 3 个）、`quickPrompts`（固定 3 个）。可选：`skills`、`homepage`、`license`、`keywords`、`dependencies`。
- **Agent 定义文件**（`agents/<agentName>.md`）：YAML frontmatter 必填 `name`（与文件名一致）、`description`、`displayName{en,zh}`、`profession{en,zh}`；可选 `maxTurns`（默认 50）、`skills`。正文为系统提示词。**不可自行添加 tools**，工具权限由系统分配（Read/Write/Grep/Glob/Bash/WebSearch/WebFetch/AgentTool/SendMessage）。

### 3. 专家团（Expert Team）
- 在专家结构基础上：`expertType: "team"`、`teamInfo{leadAgent, memberAgents}`、`members[]`（含主理人与成员，每个成员含 `id`、`name{en,zh}`、`profession{en,zh}`、`avatar`、`role`）、`settings.json`（必须，声明主理人）。
- 主理人 Agent 文件名需带专家团前缀（不可用通用 `team-lead`）。
- `profession` 需与 `displayName` 保持一致；`tags` 固定 3 个，`quickPrompts` 固定 3 个。
- 主理人通过 AgentTool 调度成员，所有跨成员信息流经主理人中转；主理人不得代写成员产出。

### 4. Buddy 应用（Buddy App）
- 垂直行业的 AI Harness：伙伴不造产品，造配置；在 WorkBuddy 基础上封装行业 know-how。
- 六大自定义维度：工作模式（System Prompt + 内置工具）、场景胶囊（推荐提示词与绑定能力）、模型配置、垂直行业市场（Skill/专家/连接器/灵感案例）、内嵌已有功能（MCP Apps）。
- 配置模块（开放平台左侧导航 5 个）：创建应用 → 首页配置 → 市场配置 → 其他配置（占位符/模型）→ 预览调试。
- 发布流程：创建应用 → 填写基础信息 → 创建审核通过 → 分模块配置 → 预览调试 → 提交审核 → 发布上线。
- 支持导出/导入配置 JSON；企业单管理可授权给企业使用。

### 5. 连接器 / MCP 依赖
- 专家可声明运行时依赖的 MCP 或 WorkBuddy 已有连接器，召唤前弹出引导卡片。
- 声明方式：`plugin.json` 的 `dependencies.mcpServers` / `dependencies.connectors`，或插件根目录 `.mcp.json`（兜底）。
- `.mcp.json` 中每个 server 可附 `x-workbuddy`（`displayName`、`description`、`icon`、`auth.type`、`auth.tokenSchema`）。
- Token 用 `${VAR}` 占位，由用户本地保存；严禁硬编码真实 Token。

## Reading Guidance
- 字段细节与示例见 [包结构与字段](../development/package-formats.md)。
- 发布步骤见 [打包与发布流程](../development/publishing-workflow.md)。

## Retrieval
- Tool: WebFetch
- Procedure: 打开 https://open.workbuddy.cn/docs/expert 、/docs/skill 、/docs/expert-team 、/docs/buddy-app 获取最新字段定义。
