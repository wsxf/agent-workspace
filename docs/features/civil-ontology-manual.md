# civil-ontology 使用手册

面向使用者的操作说明。专家名：**民事法律关系本体**；源码目录 `experts/civil-ontology/`；上传包 `dist/civil-ontology.zip`。

## 1. 它是什么

这是一个 WorkBuddy **专家（Expert）**，不是单独的技能包。包内自带两个技能：

- `civil-review`：合同审查、法律咨询、类案检索与审查引擎（本体 / 法条 / 方法 / 企业参考查询）。
- `word-review`：合同签约意见四部分交付、Word 审查意见导出、带修订痕迹的合同副本。

## 2. 传到 WorkBuddy：选「专家」，不是「技能」

| 产物 | 上传入口 |
|---|---|
| `dist/civil-ontology.zip` | 开放平台 → 专家 → 创建专家 → 上传 zip |
| `dist/workbuddy-publish.zip` | 开放平台 → 技能 → 创建技能 → 上传 zip |

判断依据：zip 根目录含 `.codebuddy-plugin/plugin.json`、`agents/`、`avatars/`、`skills/`，符合专家包结构；技能包要求 zip 根目录直接是 `SKILL.md`。`civil-review`、`word-review` 是专家内置技能，随专家包一起上传，不需要单独传。

上传步骤：

1. 登录 [WorkBuddy 开放平台](https://open.workbuddy.cn)，完成入驻与认证（个人或企业）。
2. 进入「专家」→「创建专家」（或客户端「我的专家」→「创建专家」）。
3. 上传 `dist/civil-ontology.zip`。
4. 确认市场信息（分类 `11-SecurityCompliance` 法务安全、名称、描述、3 个标签与 3 个快捷提示已在 `plugin.json` 中）。
5. 选择免费或付费（见第 5 节），提交审核；审核通过后发布上线。
6. 版本更新：改 `plugin.json` 版本号 → `pytest` + `tools/package.py` → 上传新版本 → 重新审核。

## 3. 在 WorkBuddy 里怎么用

1. 左侧【专家·技能·连接器】→【专家】→ 专家市场，搜索「民事法律关系本体」。
2. 点击【召唤专家】，进入对话。
3. 可直接点快捷提示：
   - 帮我审查这份合同
   - 咨询一个民事法律纠纷
   - 检索相关类案裁判
4. 上传合同 / 判决 / 材料，说明你的立场（买方 / 卖方）、阶段（签约前 / 履约中）和要解决的问题。

### 场景示例

合同审查：

> 帮我审查这份采购合同，我方是买方，签约前；重点看付款、验收和违约责任，给出能不能签的签署意见。

输出按四部分交付：合同情况 / 业务背景 / 请求权基础 / 审查结果与签署意见（须先处理、待确认、对我方有利）。

法律咨询：

> 对方逾期付款三个月，合同约定违约金日万分之五，我可以主张哪些权利？需要准备哪些证据？

围绕民事主体、法律关系、请求权基础、构成要件与法律效果分析。

类案检索：

> 找几个买方逾期付款、卖方主张违约金的类似案例，说明裁判要点和差异。

专家会说明检索范围、对比要点与结论限制；没有裁判来源时会如实说明，不编造判例。

Word 交付：

> 把审查意见导出成 Word。
> 对这份 Word 合同生成带修订痕迹的修改稿。

## 4. 包内 CLI（高级 / 调试用）

在专家包根目录执行，需要 Node.js：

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

## 5. 收费

WorkBuddy 开放平台支持发布**免费**或**付费**资产，目前只有**技能和专家**可以设为付费（专家团、Buddy 应用、连接器暂不支持）。

- 付费模式：一次性付费（买断，永久使用）或按月付费（订阅）。
- 开通流程：开放平台「收入变现」→ 填资料（个人 / 企业）→ 平台审核 → 跳转微信签约；签约完成后才能发布付费资产。
- 免费试用：仅付费专家支持，最长 240 小时，每位用户每个资产只能领 1 次；试用期不产生收入。
- 收入与提现：在「收入变现」查看收入与账单；订单产生 30 天后可提现，提现时平台抽取服务费，微信支付抽取支付手续费。
- 退款：一次性付费与订阅均支持 7 天无理由退款；同一资产最多退款 3 次。
- 发布时选择免费或付费后不可修改，发布前先想清楚。
- 付费资产会加密防护并在云端运行。

## 6. 依赖与边界

- 包内脚本是 Node.js 模块（`.mjs`），运行环境需要 Node.js。
- 内置只读数据：民事法律关系本体、民法典条文、已确认审查方法、企业审查参考；引用以本地收录为准，未收录时会说明需查权威法规库。
- 未迁移上游 DSH 的画布、`/civil` 命令、关系图、周报和跨案状态存储；结论以 Markdown 输出。
- 审查意见供参考，不代替律师或当事人的最终判断；正式意见需人工复核。
