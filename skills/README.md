# Skills

WorkBuddy 技能包源码。每个技能位于 `skills/<name>/`，`SKILL.md` 使用 WorkBuddy 字段（`display_name`、`description_zh`、`examples_zh` 等）。

```
skills/<name>/
├── SKILL.md          # 必须
├── references/       # 可选
├── scripts/          # 可选
└── templates/        # 可选
```

## 当前技能

| Skill | 用途 |
|---|---|
| [workbuddy-publish](workbuddy-publish/SKILL.md) | 校验并打包本 workspace 中的 WorkBuddy 技能 / 专家包 |

## 调用

```sh
/usr/bin/python3 -m pytest tests -q
/usr/bin/python3 tools/package.py --check
/usr/bin/python3 tools/package.py --all
```
