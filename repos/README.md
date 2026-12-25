# Repos

外部仓库路由与说明。

- `repos/.repo-list`：仓库清单（每行 `name<TAB>url<TAB>local-path`）。
- `repos/<name>/`：仓库专属说明（overview / setup / test）。
- `repos/.source/<name>`：本机源码入口（软链或 checkout，目录内容不进 git）。

## 当前登记

| 仓库 | 地址 | 说明 |
|---|---|---|
| agent-workspace | https://github.com/wsxf/agent-workspace | 本 workspace 仓库 |
| civil-ontology-plugin-dsh | https://github.com/liuranfeng/civil-ontology-plugin-dsh | 上游 DSH 插件，已改造为 `experts/civil-ontology/` |
| LawTaskBench-CN | https://github.com/wsxf/LawTaskBench-CN | wsxf 账号下的 fork（liuranfeng/LawTaskBench-CN），中文法律实务评测基准 |

新增仓库后在 `.repo-list` 登记，并补充 `repos/<name>/overview.md` 等说明。
