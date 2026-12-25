# workspace-init OUTCOME

## 交付

- workspace 骨架：`AGENTS.md`、`README.md`、`install.sh`、`pytest.ini`、`.gitignore`、`docs/`（7 类）、`agents/`（4 个 subagent）、`tools/package.py`、`tests/`。
- 首个专家包：`experts/civil-ontology/`：
  - `.codebuddy-plugin/plugin.json`、`agents/civil-ontology.md`、512×512 头像。
  - `skills/civil-review/`（CLI + 移植的审查引擎 `scripts/lib/` + 只读数据 `references/ontology/`）与 `skills/word-review/`。
  - CLI 支持查询（ontology/statute/methods/method/company）与审查引擎（fields/analyze/counsel/report/word/revise）。
- 首个 workspace 技能：`skills/workbuddy-publish/SKILL.md`。
- 打包产物：`dist/civil-ontology.zip`（约 243 KB，含引擎与 word vendor）、`dist/workbuddy-publish.zip`（约 1.2 KB），均在 `dist/`（gitignore）。

## 验证

- `/usr/bin/python3 -m pytest tests -q`：14 passed（结构自检、专家包校验、Agent frontmatter、CLI 冒烟、审查引擎 analyze/counsel/report/word/revise 测试、打包工具退出码）。
- `/usr/bin/python3 tools/package.py --check`：`PASS skills/workbuddy-publish`、`PASS experts/civil-ontology`。
- 上游 `civil-ontology-plugin-dsh` 自带 `node --test`：73 项全部通过（用于确认移植数据与规则一致）。
- 手工冒烟：`word` 产出 Microsoft Word 2007+ docx（约 11 KB）；`revise` 产出带修订 docx（约 8.5 KB）。

## 待确认

- `wsxf/civil-ontology-plugin-dsh` fork 未在 GitHub 查到（API 404，可能未创建或为私有），暂以 `experts/civil-ontology/` 作为改造产物目录。
- 本机无 GitHub 推送凭据（`git credential fill` 失败），工作区提交仅落在本地；推送与新建远端仓库需使用者执行。
