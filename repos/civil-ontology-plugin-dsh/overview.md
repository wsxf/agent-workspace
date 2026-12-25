# civil-ontology-plugin-dsh（上游）

- 上游地址：`https://github.com/liuranfeng/civil-ontology-plugin-dsh`
- 性质：DSH 插件（`apply(ctx)` 注册 `civil_*` 工具，含合同审查引擎、画布、周报与 Word 导出/修订）。
- 本地源码：`repos/.source/civil-ontology-plugin-dsh`（gitignore 内的克隆，上游 HEAD `92f4f9f`，包版本 1.0.3）。
- 改造产物：`experts/civil-ontology/`（WorkBuddy 专家包）。
  - 查询能力 → CLI 子命令（`ontology` / `statute` / `methods` / `method` / `company`）。
  - 审查引擎 → `skills/civil-review/scripts/lib/` 移植模块 + CLI 命令（`analyze` / `counsel` / `report` / `word` / `revise`）。
  - DSH 画布 / 周报 / 会话状态暂未迁移。
- 验证：上游 `node --test` 73 项通过；本 workspace 14 项通过。
- fork 核查：`wsxf/civil-ontology-plugin-dsh` 公开 API 返回 404，上游 `forks_count=0`；`wsxf` 13 个公开仓库中无该插件，账号下唯一 fork 是 `wsxf/LawTaskBench-CN`（fork 自 `liuranfeng/LawTaskBench-CN`，为法律实务评测基准，不是本插件）。
