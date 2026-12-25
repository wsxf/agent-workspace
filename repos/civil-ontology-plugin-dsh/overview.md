# civil-ontology-plugin-dsh（上游）

- 上游地址：`https://github.com/liuranfeng/civil-ontology-plugin-dsh`
- 性质：DSH 插件（`apply(ctx)` 注册 `civil_*` 工具，含合同审查引擎、画布、周报与 Word 导出/修订）。
- 本地源码副本：`/tmp/civil-ontology-plugin-dsh`（临时克隆）。
- 改造产物：`experts/civil-ontology/`（WorkBuddy 专家包）。
  - 查询能力 → CLI 子命令（`ontology` / `statute` / `methods` / `method` / `company`）。
  - 审查引擎 → `skills/civil-review/scripts/lib/` 移植模块 + CLI 命令（`analyze` / `counsel` / `report` / `word` / `revise`）。
  - DSH 画布 / 周报 / 会话状态暂未迁移。
- 验证：上游 `node --test` 73 项通过；本 workspace 14 项通过。
- 备注：`wsxf/civil-ontology-plugin-dsh` fork 在 GitHub 公开 API 返回 404（可能未创建或为私有）。
