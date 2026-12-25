---
name: civil-review
display_name: 民事法律关系审查
display_name_en: Civil Legal Ontology Review
description: 用民事法律关系本体办理合同审查、法律咨询及类案检索
description_zh: 基于民事法律关系本体，按合同审查、法律咨询、类案检索三类委托输出可追溯的审查意见。
description_en: Handle contract review, legal consultation, and case research with a civil legal ontology.
version: 1.0.0
author: "wsxf"
examples_zh:
  - "帮我审查这份采购合同的风险条款"
  - "对方逾期付款，我可以主张哪些权利？"
  - "找几个类似的逾期付款裁判案例"
examples_en:
  - "Review the risk clauses in this procurement contract"
  - "What claims do I have if the counterparty pays late?"
  - "Find similar court cases on late payment"
---

# 民事法律关系审查

用本专家包内的本体、法条与审查引擎办理合同审查、法律咨询及类案检索。脚本位于本技能目录 `scripts/civil-cli.mjs`，在专家包根目录执行：

```sh
node skills/civil-review/scripts/civil-cli.mjs <command> [args]
```

## 步骤

1. **判断委托类型**。从委托人希望解决的决定判断场景：
   - 希望调整文件或决定是否签署 → 合同审查 `contract`
   - 希望知道当下有哪些权利、应怎么行动 → 法律咨询 `consult`
   - 希望找到并比较法院裁判 → 类案检索 `research`
   合同、邮件或判决书都可能是三种委托的材料。兼有多个明确交付时分别办理；目的不明且会影响成果时，先确认希望解决的那个问题。

2. **查询本体**。概念解释与关系核对调用：

   ```sh
   node skills/civil-review/scripts/civil-cli.mjs ontology [术语]
   ```

   按主体、法律关系、请求权基础、要件、抗辩、法律效果组织分析。

3. **查阅法条**。按条号或用语查本地收录的《民法典》条文：

   ```sh
   node skills/civil-review/scripts/civil-cli.mjs statute <条号或用语>
   ```

   引用时使用条名与原文；本地未收录时说明需查权威法规库，不得编造。

4. **检索审查方法**（合同审查场景）。

   ```sh
   node skills/civil-review/scripts/civil-cli.mjs methods [--kind <材料归纳|会话提炼|法律依据|贸易术语>] [--domain <领域>]
   node skills/civil-review/scripts/civil-cli.mjs method <完整标题>
   ```

   逐项说明适用前提、需要核对的材料、区别与例外。

5. **查询企业审查事项**（可选）。

   ```sh
   node skills/civil-review/scripts/civil-cli.mjs company search <关键词> [--section <范围>]
   node skills/civil-review/scripts/civil-cli.mjs company card <id>
   ```

   企业制度只作审查参考；具体审批级别与权限须由本案现行制度原文支持，缺失时说明向谁核实。

6. **运行审查引擎**（可选，需要结构化案卷时）。先按 `fields` 查看 packet 格式，把本案材料写入一个 JSON 文件：

   ```sh
   node skills/civil-review/scripts/civil-cli.mjs fields
   node skills/civil-review/scripts/civil-cli.mjs analyze <packet.json>
   node skills/civil-review/scripts/civil-cli.mjs counsel <packet.json> [--out <dir>]
   node skills/civil-review/scripts/civil-cli.mjs report <packet.json> [--out <dir>]
   ```

   - `fields`：输出 packet 字段说明与 JSON Schema（必填 `id`、`scene`、`stance`、`stage`、`sources`；可选 `taskMode`、`businessKind` 等）。
   - `analyze`：按规则分析 packet，输出 JSON（包含 `installments`、`findings`、`process`、`actions` 等）。
   - `counsel`：生成《审查意见》Markdown；加 `--out <dir>` 同时写出 `.md` 与 `.html`。
   - `report`：生成完整 Case 审查报告（Markdown）；加 `--out <dir>` 同时写出 `.md` 与 `.html`。
   - 每条 `sources[].text` 须为逐字摘录、带唯一 `id`、`kind`、`locator`，长度 ≤20000 字符。
   - packet 的 `scene`/`stance`/`stage` 若为 `采购业务` / `买方` / `签约前`，引擎会启用专项采购核验规则。

## 输出要求

- 从委托人的问题出发，说明主体、法律关系、请求权基础、构成要件与法律效果。
- 区分已证事实、当事人陈述、待核事项和能够改变结论的抗辩；形成权另行判断。
- 引用材料名称、条款和原句；面向读者使用法律语言。
- 使用与用户原始需求相同的语言。
