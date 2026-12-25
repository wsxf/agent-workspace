# agent-workspace

本 workspace 仓库：`https://github.com/wsxf/agent-workspace`，本地 checkout 位于 `/Users/shenjunyu/Desktop/workbuddy-work`。

- 用途：开发 WorkBuddy 技能 / 专家 / 专家团 / Buddy 应用与连接器的源码、规范与校验打包工具。
- 结构：`skills/`、`experts/`、`buddy-apps/`、`plugins/`、`mcps/`、`docs/`、`artifacts/`、`tools/`、`tests/`。
- 校验：`/usr/bin/python3 -m pytest tests -q`；打包：`/usr/bin/python3 tools/package.py --all`。
- 当前包：`experts/civil-ontology/`（专家）、`skills/workbuddy-publish/`（技能）。
