# 质量门禁

## 运行方式

```sh
python3 -m pytest tests
python3 tools/package.py --check
```

`tests/test_workspace.py` 校验 workspace 目录与文档索引；`tests/test_workbuddy_packages.py` 逐项校验 `skills/` 与 `experts/` 下每个包；`tools/package.py --check` 使用同一套规则，并在校验通过后打包。

## 技能包门禁（`skills/<name>/`）

- 存在 `SKILL.md`，含 YAML frontmatter；`name` 与目录名一致。
- 必填字段：`name`、`display_name`、`display_name_en`、`description`、`description_zh`、`description_en`、`version`、`author`。
- 引用的 `references/`、`scripts/`、`templates/` 路径真实存在。

## 专家 / 专家团门禁（`experts/<name>/`）

- 存在 `.codebuddy-plugin/plugin.json`，JSON 合法。
- `name` 与目录名一致，且 `plugin == name`；`version` 为语义化版本。
- `agents[]` 中每个文件存在，`agentName` 对应 `agents/<agentName>.md`，其 frontmatter 的 `name` 与文件名一致，且声明了 `description`、`displayName{en,zh}`、`profession{en,zh}`；不得声明 `tools`。
- `displayDescription` 含 `en`、`zh`，中文长度 40–50 字。
- `defaultInitPrompt` 与 `quickPrompts[0]` 完全一致；`quickPrompts` 与 `tags` 各 3 条且中英文齐全。
- `categoryId` 在平台行业分类列表内。
- `avatar` 文件存在，为 PNG/JPG，≤ 500KB（有 `sips` 时校验 512×512）。
- 引用的 `skills` 目录存在且含 `SKILL.md`。
- 专家团：`expertType == "team"`，`teamInfo.leadAgent` / `memberAgents` 与 `agents` 对应，存在 `settings.json` 且声明主理人，`members` 覆盖所有 Agent。
- 包内不存在真实密钥（扫描常见 token 前缀与 `sk-` 等模式）。
