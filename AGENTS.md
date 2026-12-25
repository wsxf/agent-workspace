# AGENTS.md

## 项目

这是一个由使用者维护的 Agent workspace，用来开发和沉淀要上传到 WorkBuddy 开放平台的能力：技能（Skill）、专家（Expert）、专家团（Expert Team）、Buddy 应用（Buddy App）以及连接器（MCP）。

workspace 是开发协作层：它保存 WorkBuddy 包的源码、规范、验证脚本、发布流程和项目知识。WorkBuddy 的权威格式以开放平台文档为准，平台侧实时文档优先于本 workspace 的摘要。

## 项目结构

- `skills/`：WorkBuddy 技能源码。每个技能直接位于 `skills/<name>/`，`SKILL.md` 使用 WorkBuddy 技能字段（`display_name`、`description_zh`、`version`、`author` 等）。
- `experts/`：WorkBuddy 专家与专家团包源码。每个包是一个可独立打包上传的目录，含 `.codebuddy-plugin/plugin.json`、`agents/`、`avatars/`，可选 `skills/`、`.mcp.json`。
- `buddy-apps/`：Buddy 应用的配置导出、素材与说明（应用本身在开放平台表单配置）。
- `plugins/`：第三方 / DSH 插件源码与改造工程；改造后的 WorkBuddy 产物落到 `experts/` 或 `skills/`。
- `mcps/`：各平台项目级 MCP 配置源与 WorkBuddy 连接器依赖说明。
- `agents/`：本机编码 Agent 使用的 subagent 定义。
- `docs/`：长期知识，按 Knowledge Object 分类。
- `artifacts/`：按 Work Item 组织的执行过程、决策与收尾记录。
- `repos/`：外部仓库路由和本机源码入口（`repos/.source/<repo>`）。
- `tools/`：workspace 自身的打包与校验脚本。
- `tests/`：workspace 自身的检查，运行 `python3 -m pytest tests`。
- `.claude/`、`.codex/`、`.comate/`、`.agents/`：平台入口和运行时生成内容，不作为业务源文件。

## 文档路由

- `docs/product-spec/`：WorkBuddy 平台概念（技能、专家、专家团、Buddy 应用、连接器）与字段定义。
- `docs/development/`：包结构规范、打包与发布流程、工程约定。
- `docs/architecture/`：workspace 自身结构、校验与打包链路。
- `docs/testing/`：包校验规则与质量门禁。
- `docs/environment/`：账号、仓库地址、开放平台入口（不记录密钥）。
- `docs/features/`：每个已沉淀能力（如民事法律关系本体）的说明与验收。
- `docs/ui-design/`：头像、icon、精选场景背景图等素材规范。
- `artifacts/<work-item>/`：执行过程、设计决策、证据与 `OUTCOME.md`。

新增、移动或删除长期知识时，同步更新对应分类的 `index.md`。

## 开始工作

开工先确认 workspace 与目标仓库是否最新：`git fetch origin` 检查远端；有本地改动先说明，不擅自 reset 或覆盖。

每项非平凡工作至少明确 Goal、Inputs and sources、Output、Boundaries、Acceptance、Pending decisions。诊断、实现、提交、推送、上传发布是独立授权边界。

## 工作流原则

### WorkBuddy 包开发

- 先读对应开放平台文档或 `docs/product-spec/`，确认字段必填项与约束，再改包。
- 技能与专家字段以平台实际解析规则为准：中英文展示字段、固定数量的 `tags` / `quickPrompts`、`displayDescription` 中文 40–50 字、`defaultInitPrompt` 必须等于 `quickPrompts[0]`。
- 不硬编码任何 Token / 密钥；依赖连接器或 MCP 时通过 `dependencies` 或 `.mcp.json` 声明。
- 包内资源使用相对路径；头像 512×512 PNG/JPG 且单张 ≤ 500KB。
- 修改 Skill / Expert 后运行 `python3 -m pytest tests`，并用 `python3 tools/package.py` 生成上传 zip。

### 实现

- 保持最小变更，紧贴用户目标；不顺手重构无关内容。
- 脚本优先使用 Node.js 或 Python 标准库，避免引入不必要的第三方依赖。
- 保留已有错误处理，失败路径要可诊断，不静默吞错。
- 对外部输入、文件路径、配置值做与风险匹配的校验。

### 协作与 Subagent

- 主 Agent 持有全局目标和最终验收；边界清晰的调研、实现、评审可委派 `agents/` 中的角色。
- 委派说明包含目标、范围、已确定契约、禁止修改内容、验收标准与需要返回的未知事项。

## 验证与完成

- 低风险：文档或小范围字段修改，跑结构自检与人工复核。
- 常规风险：新增/修改技能或专家包，跑 `python3 -m pytest tests`，确认 `tools/package.py --check` 通过。
- 涉及改造第三方插件时，同时跑原仓库测试（如 `node --test`）并保留真实输出。
- 不得隐藏失败或未执行检查；最终结果区分已实现、已验证（PASS/FAIL/UNRUN）、待确认事项。

## Environment 和 Git

- 主分支为 `main`，对应 `https://github.com/wsxf/agent-workspace`。
- 业务改造如单独建仓库，遵守该仓库自身约定；workspace 只记录路由与说明。
- 提交范围由本次任务界定，逐路径暂存；不提交构建产物、`dist/`、缓存、真实凭据。
- 不使用 force push 或破坏性 reset 处理冲突。
- 未经明确要求，不执行 commit、push、上传或外部系统写操作。

## 安全

- 不提交 token、密码、Cookie、AK/SK、私钥或其他真实凭据。
- 删除、覆盖或迁移内容前先确认目标与影响范围。
