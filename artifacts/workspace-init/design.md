# workspace-init 设计

## 目标

参考本机 `dumate-textmind` 的结构与协作约定，为 `wsxf/agent-workspace` 初始化一个面向 WorkBuddy 的能力开发 workspace：沉淀技能、专家 / 专家团、Buddy 应用与连接器；并把首个第三方插件 `civil-ontology-plugin-dsh` 改造为可上传的 WorkBuddy 专家包。

## 决策

- **目录映射**：沿用 dumate-textmind 的 `AGENTS.md` + `docs/`（按 Knowledge Object 分类）+ `artifacts/` + `agents/` + `install.sh` 桥接结构；新增 `experts/`、`buddy-apps/`，把 `skills/` 改为 WorkBuddy 技能字段。
- **校验与打包**：`tools/package.py` 用 Python 标准库实现字段校验与 zip 打包，`tests/` 复用同一套逻辑，避免两套规则。
- **civil 改造**：DSH 插件工具（`civil_*`）→ 包内 Node CLI（`civil-cli.mjs`）。
  - 查询命令：`ontology` / `statute` / `methods` / `method` / `company`。
  - 审查引擎移植：`analysis.mjs`、`case-process.mjs`、`question-model.mjs`、`counsel-view.mjs`、`report-view.mjs`、`review-narrative.mjs`、`method-accountability.mjs`、`approved-methods.mjs`、`company-policy.mjs`、`company-thresholds.mjs`、`trade-review.mjs`、`standard-terms.mjs`、`agent-record.mjs`、`case-intake.mjs`、`word-tools.mjs` 及 `word/vendor` 放入 `scripts/lib/`；数据路径改指 `references/ontology/`，保留 `word/NOTICE.md` 与 `APP-AGPL-3.0.txt`。
  - 新增命令：`fields`（packet schema）、`analyze`、`counsel`、`report`（可 `--out` 写 md/html）、`word`（导出 docx）、`revise`（生成带修订 docx）。
  - 暂不迁移：DSH 画布 / 周报 / 会话内案件状态与跨案经验存储；由对话上下文及显式 JSON 输入承担。
  - 两个 DSH skill 转为 WorkBuddy 技能字段并补充新命令说明；Agent 提示词同步更新。
- **头像**：用 `qlmanage` 将上游 `icon.svg` 转为 512×512 PNG。
- **发布边界**：workspace 只做本地校验与打包；GitHub 推送与平台上传需使用者本机凭据。
