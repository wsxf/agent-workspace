# workspace-init OUTCOME

## 交付

- workspace 骨架：`AGENTS.md`、`README.md`、`install.sh`、`pytest.ini`、`.gitignore`、`docs/`（7 类）、`agents/`（4 个 subagent）、`tools/package.py`、`tests/`。
- 首个专家包：`experts/civil-ontology/`：
  - `.codebuddy-plugin/plugin.json`、`agents/civil-ontology.md`、512×512 头像。
  - `skills/civil-review/`（CLI + 移植的审查引擎 `scripts/lib/` + 只读数据 `references/ontology/`）与 `skills/word-review/`。
  - CLI 支持查询（ontology/statute/methods/method/company）与审查引擎（fields/analyze/counsel/report/word/revise）。
- 首个 workspace 技能：`skills/workbuddy-publish/SKILL.md`。
- 打包产物（`dist/`，gitignore）：
  - `civil-ontology.zip`（约 243 KB，含引擎与 word vendor）、`workbuddy-publish.zip`（约 1.2 KB）。
  - `civil-ontology-standalone.bundle`（约 239 KB，`git subtree split --prefix=experts/civil-ontology` 生成，ref 为 `refs/heads/main`，已实测 `git clone` 可检出且目录结构完整）。
  - `civil-ontology-workbuddy/`：从 bundle 克隆出的可推送独立仓库，已配置 `origin = https://github.com/wsxf/civil-ontology-workbuddy.git`。

## 验证

- `/usr/bin/python3 -m pytest tests -q`：14 passed（结构自检、专家包校验、Agent frontmatter、CLI 冒烟、审查引擎 analyze/counsel/report/word/revise 测试、打包工具退出码）。
- `/usr/bin/python3 tools/package.py --check`：`PASS skills/workbuddy-publish`、`PASS experts/civil-ontology`。
- 上游 `civil-ontology-plugin-dsh`（HEAD `92f4f9f`，包版本 1.0.3，位于 `repos/.source/civil-ontology-plugin-dsh`）自带 `node --test`：73 项全部通过（用于确认移植数据与规则一致）。
- 手工冒烟：`word` 产出 Microsoft Word 2007+ docx（约 11 KB）；`revise` 产出带修订 docx（约 8.5 KB）。
- `bash install.sh --no-runtime` 实测通过：创建 `.agents`、`.claude`、`.codex` 并建立 `agents` / `skills` 软链。

## 提交与推送

- 本地提交：
  - `5415fae` — `feat: initialize WorkBuddy agent workspace with civil-ontology expert`（77 文件，12,726 行）。
  - `1a9c270` — `docs: register repos, document GitHub push steps, record install verification`。
  - `75c07ca` — `docs: point upstream source to repos/.source, record fork check and standalone repo prep`。
  - `4a7f9bb` — `docs: register LawTaskBench-CN fork in repo registry`。
- 远端：`origin` = `git@github.com:wsxf/agent-workspace.git`（SSH）；`main` 已推送并与 `origin/main` 同步。
- 推送记录：使用者把本机 `~/.ssh/id_rsa.pub` 添加到 GitHub 后，`ssh -T git@github.com` 返回 `Hi wsxf!`；`git push -u origin main` 成功（`13830a7..f19a661  main -> main`）。
- 独立仓库：`dist/civil-ontology-workbuddy` 已备好（commit `dce737b`），remote 为 `git@github.com:wsxf/civil-ontology-workbuddy.git`；该 GitHub 仓库尚不存在（API 404），需先在 GitHub 新建后再推送。

## 本机入口

- `repos/.repo-list` 与 `repos/*/overview.md` 已登记 `agent-workspace` 与 `civil-ontology-plugin-dsh`；上游源码克隆在 `repos/.source/civil-ontology-plugin-dsh`（不进 git）。

## 待确认

- fork 核查：`wsxf/civil-ontology-plugin-dsh` 公开 API 404，上游 `forks_count=0`，`wsxf` 13 个公开仓库中无该插件；账号下唯一可见 fork 是 `wsxf/LawTaskBench-CN`（fork 自 `liuranfeng/LawTaskBench-CN`，中文法律实务评测基准，不是本插件）。需使用者确认是否新建独立仓库。
- `wsxf/civil-ontology-workbuddy` 尚不存在，新建后执行 `git -C dist/civil-ontology-workbuddy push -u origin main`。
