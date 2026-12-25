# workspace 结构与构建链路

## 目录职责

```text
agent-workspace/
├── skills/             WorkBuddy 技能源码
├── experts/            WorkBuddy 专家 / 专家团源码
├── buddy-apps/         Buddy 应用配置导出
├── plugins/            第三方 / DSH 插件改造工程
├── mcps/               连接器 / MCP 配置源
├── agents/             本机编码 Agent 的 subagent
├── docs/               长期知识
├── artifacts/          按 Work Item 的过程材料
├── repos/              外部仓库路由与源码入口
├── tools/package.py    校验与打包脚本
├── tests/              workspace 自检
└── install.sh          平台入口桥接与 MCP / 插件安装
```

## 桥接与运行时

`install.sh` 只做四件事：建立 `agents/`、`skills/` 到 `.claude/`、`.codex/`、`.comate/`、`.agents/` 的目录软链；合并 `mcps/<platform>/` 到运行时 MCP 配置；为 Comate 注册 `plugins/comate/<name>`；调用 Claude / Codex 插件市场命令（可用 `--no-runtime` 跳过）。平台目录是运行时入口，不是业务源文件。

## 构建与校验链路

```text
源码目录 (skills/ experts/)
   │
   ├─ tests/  ──────► pytest 结构校验（字段、数量、素材规格）
   │
   └─ tools/package.py ──► dist/<name>.zip ──► WorkBuddy 开放平台
```

`tools/package.py` 复用同一套校验逻辑：`--check` 只校验，`--all` 校验并打包；校验不通过时不产出 zip。

## 外部插件改造

第三方插件（如 DSH 插件）保存在 `plugins/<name>/` 或独立仓库，经 `repos/` 登记。改造为 WorkBuddy 产物时：

1. 梳理插件原有能力与工具入口；
2. 映射为 WorkBuddy 的 Skill（操作指引 + 脚本）与 Expert（Agent 人设 + 系统提示词）；
3. 需保留的只读数据放 `references/`，脚本以 CLI 形式通过 Bash 调用；
4. 在 `docs/features/<name>.md` 记录能力、差异与验收。
