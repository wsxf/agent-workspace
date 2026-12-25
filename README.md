# Agent Workspace

用于沉淀和发布 WorkBuddy 能力的 agent workspace。这里维护技能（Skill）、专家 / 专家团（Expert / Expert Team）、Buddy 应用配置、连接器（MCP）的源码与规范，提供统一的包结构校验和 zip 打包脚本，产物可直接上传到 [WorkBuddy 开放平台](https://open.workbuddy.cn)。

## 目录

| 目录 | 用途 |
|---|---|
| `skills/` | WorkBuddy 技能包，每个技能位于 `skills/<name>/`，含 `SKILL.md` |
| `experts/` | WorkBuddy 专家与专家团包，含 `.codebuddy-plugin/plugin.json`、`agents/`、`avatars/`、可选 `skills/` |
| `buddy-apps/` | Buddy 应用配置导出与素材 |
| `plugins/` | 第三方 / DSH 插件源码与改造工程 |
| `mcps/` | 连接器 / MCP 配置源 |
| `agents/` | 本机编码 Agent 的 subagent 定义 |
| `docs/` | WorkBuddy 概念、包规范、发布流程等长期知识 |
| `artifacts/` | 按 WorkItem 组织的设计、决策与收尾记录 |
| `repos/` | 外部仓库路由与本机源码入口 |
| `tools/` | 校验与打包脚本 |
| `tests/` | workspace 自检 |

## 快速开始

```sh
# 1. 建立各平台入口桥接（Node.js 18+）
bash install.sh --dry-run
bash install.sh

# 2. 校验所有技能与专家包
python3 -m pytest tests

# 3. 打包上传产物到 dist/
python3 tools/package.py --all
```

打包产物输出到 `dist/`（已 gitignore），在 WorkBuddy 开放平台对应入口提交 zip 即可。

## 当前能力

- `experts/civil-ontology/`：民事法律关系本体专家（首个从 DSH 插件改造的 WorkBuddy 专家包），支持合同审查、法律咨询、类案检索。
- `skills/workbuddy-publish/`：校验并打包 WorkBuddy 技能 / 专家包的技能。

## 核心概念

详见 [WorkBuddy 平台概念](docs/product-spec/workbuddy-concepts.md)、[包结构与字段](docs/development/package-formats.md)、[发布流程](docs/development/publishing-workflow.md)。

- **技能 Skill**：`SKILL.md` + `references/` / `scripts/` / `templates/`，上传 zip 后可在对话中调用。
- **专家 Expert**：`.codebuddy-plugin/plugin.json` + `agents/*.md` + `avatars/`，用户在专家市场召唤。
- **专家团 Expert Team**：在专家基础上增加 `teamInfo`、`members`、`settings.json`，由主理人调度成员协作。
- **Buddy 应用**：在开放平台配置的行业 AI Harness（工作模式、场景胶囊、模型配置、能力市场等），可导出配置 JSON。
- **连接器 / MCP**：通过 `dependencies` 或 `.mcp.json` 声明，召唤专家时引导用户连接。

## 安全

不提交任何 token、密码、Cookie、AK/SK、私钥或真实凭据；包内只写占位符和配置语义。
