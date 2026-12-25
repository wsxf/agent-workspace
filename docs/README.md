# Knowledge Workspace

`docs/` 保存经过提炼、可长期复用的知识。执行过程、计划、草稿和临时证据放在 `artifacts/<work-item>/`。

## 分类

| 分类 | 职责 |
|---|---|
| `product-spec/` | WorkBuddy 平台概念、字段语义、产品能力与术语 |
| `development/` | 包结构、打包与发布流程、工程约定 |
| `architecture/` | workspace 自身结构、校验与打包链路 |
| `testing/` | 包校验规则、质量门禁与验收标准 |
| `environment/` | 账号、仓库、开放平台入口等环境坐标（不含密钥） |
| `features/` | 已沉淀能力的说明、用法与验收 |
| `ui-design/` | 头像、icon、背景图等素材规范 |

## 使用规则

- 修改行为或配置前，先读受影响分类的 `index.md` 与相关文档。
- 长期内容放入语义匹配的分类，并更新该分类的 `index.md`。
- 具有权威来源的文档在 frontmatter 记录 `source` 和 `last_verified`（`YYYY-MM-DD`），正文是精简 fallback。
- 不得记录真实密码、token、AK/SK、cookie 或私钥。
