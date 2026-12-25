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

## 提交与推送

- 本地提交：`5415fae` — `feat: initialize WorkBuddy agent workspace with civil-ontology expert`（77 文件，12,726 行）。
- 远端：`origin` = `https://github.com/wsxf/agent-workspace.git`；本地 `main` 领先 `origin/main`（`13830a7`）。
- 推送阻塞：`git push -u origin main` 报 `fatal: could not read Username for 'https://github.com': Device not configured`。
  - 已排查：`~/.git-credentials` 仅有 `icode.baidu.com` 与 `cnb.cool`；osxkeychain 无 github 条目；无 `~/.netrc`、无 `gh`、无 SSH 私钥、环境变量无 token。
  - 需使用者配置 PAT 或 SSH 后执行：`git -C /Users/shenjunyu/Desktop/workbuddy-work push -u origin main`（详见 `docs/environment/accounts-and-links.md`）。
- 独立仓库准备：`dist/civil-ontology-standalone.bundle` 由 `git subtree split --prefix=experts/civil-ontology` 生成，可 `git clone` 后推送到新建仓库（如 `wsxf/civil-ontology-workbuddy`）。

## 本机入口

- `bash install.sh --no-runtime` 实测通过：创建 `.agents`、`.claude`、`.codex` 并建立 `agents` / `skills` 软链，`.comate/` 同样已链接。
- `repos/.repo-list` 与 `repos/*/overview.md` 已登记 `agent-workspace` 与 `civil-ontology-plugin-dsh`。

## 待确认

- `wsxf/civil-ontology-plugin-dsh` fork 未在 GitHub 查到（API 404，可能未创建或为私有），暂以 `experts/civil-ontology/` 作为改造产物目录，并预备了可独立推送的 bundle。
- 本机无 GitHub 推送凭据（`git credential fill` 失败），工作区提交仅落在本地；推送与新建远端仓库需使用者执行。
