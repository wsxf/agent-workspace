---
name: word-review
display_name: 合同签约意见与修订
display_name_en: Contract Signing Opinion and Revision
description: 合同审查场景的签约意见、四部分交付结构与 Word 导出/修订
description_zh: 按合同情况、业务背景、请求权基础、审查结果与签署意见四部分交付，并支持导出 Word 意见与修订合同。
description_en: Deliver contract review in four parts and export Word opinions or tracked-change revisions.
version: 1.0.0
author: "wsxf"
examples_zh:
  - "按签约意见格式审查这份合同并给出修改建议"
  - "把这份合同的风险点整理成给法务的签约意见"
  - "导出这份合同的 Word 审查意见"
examples_en:
  - "Review this contract and give signing advice in the standard format"
  - "Turn these contract risks into a legal signing opinion"
  - "Export the review opinion as a Word document"
---

# 合同签约意见与修订

在合同审查场景中，按以下四部分交付：

1. **合同情况**：合同名称、主体、标的、签署背景与审查范围。
2. **业务背景**：委托人的商业目的与需保护的利益。
3. **请求权基础**：逐项列明请求权人、相对人、请求内容、法律或合同依据、成立及到期条件、可能抗辩、已证与待证事实、可得救济。
4. **审查结果与签署意见**：按「须先处理 / 待确认 / 对我方有利」区分，给出明确的签署条件与处置建议。

## 工作方式

- 需要本体关系或法条依据时，调用同专家包的 `civil-review` 脚本：

  ```sh
  node skills/civil-review/scripts/civil-cli.mjs ontology [term]
  node skills/civil-review/scripts/civil-cli.mjs statute <query>
  node skills/civil-review/scripts/civil-cli.mjs methods [--kind <类型>] [--domain <领域>]
  node skills/civil-review/scripts/civil-cli.mjs method <title>
  ```

- 每项主要意见交代：依据哪一约定或条文、影响哪一方的权利、如何修改条款或控制履约风险。
- 依据企业现行制度填写审批级别前，先用 `company search` / `company card` 核对；制度缺失时说明向谁核实，不推测级别。
- 需要修改合同时，给出「原条款 → 建议条款 + 修改理由」的对照；若使用文档编辑工具，保留修订痕迹并说明改动范围。
- 正式交付面向法务的正文只保留决定签署条件的主要问题，完整取舍与依据放附录。
- 使用与用户原始需求相同的语言。

## Word 输出与修订（可选）

需要生成 Word 件时，通过 Bash 调用审查引擎（路径以专家包根目录为准）：

```sh
# 生成 Word 审查意见：先把 packet 与 review 写成 JSON 文件
node skills/civil-review/scripts/civil-cli.mjs word <packet.json> <review.json> <out.docx>

# 对 Word 合同原件生成带原生修订的副本
node skills/civil-review/scripts/civil-cli.mjs revise <source.docx> <packet.json> <changes.json> <out.docx>
```

`review.json` 主要字段：`title`、`stance`、`materialScope`、`decision`、`profile`（数组）、`risks`（每项含 `risk`、`refs[{sourceId,name,quote}]`、`status` 取「须先处理/待确认/对我方有利」、`action`）、`approval`（签署步骤数组）、`conclusion`。每项 `refs[].quote` 必须逐字出现在对应 `packet.sources[].text` 中。

`changes.json` 为数组，每项含 `before`（原件完整段落）、`ref`（`sourceId` 与逐字 `quote`）、`after`（拟修改条款）、`reason`（批注意见）。

- 引擎会校验引文与原件；校验失败时按报错修正输入，不绕过校验。
- 导出失败时如实报告错误信息，不声称已生成文件。
