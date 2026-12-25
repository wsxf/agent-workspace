# civil-ontology 民事法律关系本体

首个从 DSH 插件改造的 WorkBuddy 专家包，来源：[liuranfeng/civil-ontology-plugin-dsh](https://github.com/liuranfeng/civil-ontology-plugin-dsh)。

## 能力

- 合同审查：按「合同情况 / 业务背景 / 请求权基础 / 审查结果与签署意见」四部分交付，支持条款修订建议。
- 法律咨询：围绕民事主体、法律关系、请求权基础、构成要件与法律效果分析。
- 类案检索：说明检索范围、对比要点与结论限制。
- 审查引擎：移植上游 `analysis` / `counsel-view` / `report-view` / `word-tools` 等模块，支持结构化案卷分析、审查意见、完整报告、Word 导出与带修订的合同副本。
- 内置只读数据：民事法律关系本体（`model.json`）、民法典条文（`code.json`）、已确认审查方法（`approved-methods.json` + 校验回执）、企业审查参考（`company.json`）。

## 使用方式

1. 在 WorkBuddy 专家市场召唤「民事法律关系本体」，或调用包内技能 `civil-review` / `word-review`。
2. 通过 Bash 调用 CLI（需 Node.js，路径相对专家包根目录）：

```sh
# 查询
node skills/civil-review/scripts/civil-cli.mjs ontology [term]
node skills/civil-review/scripts/civil-cli.mjs statute <query>
node skills/civil-review/scripts/civil-cli.mjs methods [--kind <类型>] [--domain <领域>]
node skills/civil-review/scripts/civil-cli.mjs method <title>
node skills/civil-review/scripts/civil-cli.mjs company search <query> [--section <范围>]
node skills/civil-review/scripts/civil-cli.mjs company card <id>

# 审查引擎（packet / review / changes 均为 JSON 文件）
node skills/civil-review/scripts/civil-cli.mjs fields
node skills/civil-review/scripts/civil-cli.mjs analyze <packet.json>
node skills/civil-review/scripts/civil-cli.mjs counsel <packet.json> [--out <dir>]
node skills/civil-review/scripts/civil-cli.mjs report <packet.json> [--out <dir>]
node skills/civil-review/scripts/civil-cli.mjs word <packet.json> <review.json> <out.docx>
node skills/civil-review/scripts/civil-cli.mjs revise <source.docx> <packet.json> <changes.json> <out.docx>
```

## 与上游 DSH 插件的差异

| 上游 DSH 插件 | 本 WorkBuddy 专家包 |
|---|---|
| `apply(ctx)` 注册 `civil_*` 工具 | Bash 调用 `civil-cli.mjs`（查询 + 审查引擎 + Word 命令） |
| 合同审查引擎（分析、报告、Word 导出/修订） | 已移植到 `scripts/lib/`，通过 CLI 调用 |
| DSH 画布与命令（`/civil`、关系图、周报） | 暂不迁移，对话内输出 Markdown 结论 |
| 会话内案件状态与跨案经验存储 | 未迁移，每次由 packet/review/changes JSON 显式传入 |
| `skills/*/SKILL.md` DSH 格式 | 改为 WorkBuddy 技能格式（展示字段、示例齐全） |

## 校验与打包

```sh
/usr/bin/python3 -m pytest tests -q
/usr/bin/python3 tools/package.py --check experts/civil-ontology
/usr/bin/python3 tools/package.py experts/civil-ontology   # 输出 dist/civil-ontology.zip
```

上游插件自带测试（在源码目录执行 `node --test`）73 项全部通过；移植后通过 CLI 冒烟测试验证分析、审查意见、报告与 Word 导出/修订链路。
