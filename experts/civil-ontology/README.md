# 民事法律关系本体（WorkBuddy 专家包）

基于 [civil-ontology-plugin-dsh](https://github.com/liuranfeng/civil-ontology-plugin-dsh) 改造的 WorkBuddy 专家包，提供合同审查、法律咨询与类案检索能力。

## 结构

```
civil-ontology/
├── .codebuddy-plugin/plugin.json     # 专家配置
├── avatars/civil-ontology.png        # 512×512 头像
├── agents/civil-ontology.md          # Agent 系统提示词
├── skills/civil-review/
│   ├── SKILL.md
│   ├── scripts/
│   │   ├── civil-cli.mjs             # CLI：查询 + 审查引擎 + Word 导出/修订
│   │   └── lib/                      # 从上游移植的审查引擎
│   │       ├── analysis.mjs / case-process.mjs / question-model.mjs
│   │       ├── counsel-view.mjs / report-view.mjs / review-narrative.mjs
│   │       ├── method-accountability.mjs / approved-methods.mjs
│   │       ├── company-policy.mjs / company-thresholds.mjs
│   │       ├── trade-review.mjs / standard-terms.mjs
│   │       ├── agent-record.mjs / case-intake.mjs / word-tools.mjs
│   │       └── word/{NOTICE.md, vendor/*.mjs, vendor/APP-AGPL-3.0.txt}
│   └── references/ontology/*.json    # 只读数据（来自上游 civil/）
└── skills/word-review/SKILL.md       # 签约意见与修订指引
```

## 可用命令（在专家包根目录执行）

```sh
node skills/civil-review/scripts/civil-cli.mjs ontology [term]
node skills/civil-review/scripts/civil-cli.mjs statute <query>
node skills/civil-review/scripts/civil-cli.mjs methods [--kind <类型>] [--domain <领域>]
node skills/civil-review/scripts/civil-cli.mjs method <title>
node skills/civil-review/scripts/civil-cli.mjs company search <query> [--section <范围>]
node skills/civil-review/scripts/civil-cli.mjs company card <id>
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
| `apply(ctx)` 注册 `civil_*` 工具 | Bash 调用 `civil-cli.mjs`（查询 / 审查 / Word 命令） |
| 合同审查引擎（分析、报告、Word 导出/修订） | 已移植到 `scripts/lib/`，通过 `fields`/`analyze`/`counsel`/`report`/`word`/`revise` 调用 |
| DSH 画布与命令（`/civil`、关系图、周报） | 暂不迁移；对话内输出 Markdown 结论 |
| 会话内案件状态与跨案经验存储 | 未迁移；每次调用由 packet/review/changes JSON 显式传入 |
| `skills/*/SKILL.md` DSH 格式 | 改为 WorkBuddy 技能格式（补齐展示字段与示例） |

只读数据（本体、民法典条文、已确认审查方法、企业审查参考）原样随包分发。上游 `word/vendor` 的授权见 `scripts/lib/word/NOTICE.md` 与 `APP-AGPL-3.0.txt`。

## 校验与打包

```sh
/usr/bin/python3 -m pytest tests -q
/usr/bin/python3 tools/package.py --check experts/civil-ontology
/usr/bin/python3 tools/package.py experts/civil-ontology   # 输出 dist/civil-ontology.zip
```
