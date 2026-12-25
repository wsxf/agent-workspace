# Experts

WorkBuddy 专家 / 专家团包源码，每个目录是一个可独立打包上传的包。格式要求见 [包结构与字段](../docs/development/package-formats.md)。

```
experts/<name>/
├── .codebuddy-plugin/plugin.json
├── avatars/<name>.png
├── agents/<agentName>.md
├── skills/<skill>/SKILL.md
└── README.md
```

## 当前专家

| 包 | 说明 |
|---|---|
| [civil-ontology](civil-ontology/README.md) | 民事法律关系本体：合同审查、法律咨询、类案检索 |

## 新增专家

1. 复制 `experts/civil-ontology/` 结构，修改 `name`、`plugin`、`agentName`、展示字段与头像。
2. `displayDescription.zh` 控制在 40–50 字；`tags`、`quickPrompts` 各 3 条且中英文齐全；`defaultInitPrompt` 必须等于 `quickPrompts[0]`。
3. 运行 `python3 tools/package.py --check experts/<name>`，再打包上传。
