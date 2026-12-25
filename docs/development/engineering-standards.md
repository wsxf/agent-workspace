# 工程约定

- 技能包放在 `skills/<name>/`，专家与专家团包放在 `experts/<name>/`；目录名使用小写字母与连字符，与包内 `name` 一致。
- 后续的 WorkBuddy 产物以本 workspace 的 `skills/`、`experts/` 为唯一源码，`dist/` 只是构建产物。
- 第三方的 DSH / 普通插件源码放到 `plugins/<upstream-name>/`（或作为独立仓库并在 `repos/` 登记），改造后产出 WorkBuddy 包。
- 包内脚本使用 Node.js 或 Python 标准库；数据文件放 `references/` 或 `scripts/data/`，避免重复拷贝大文件。
- 任何包内不得出现本机绝对路径、真实 token/密钥。
- 提交信息描述实际变更，例如 `feat(experts): add civil-ontology expert package`。
