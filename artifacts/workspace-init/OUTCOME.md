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
- 远端：`origin` = `https://github.com/wsxf/agent-workspace.git`；本地 `main` 领先 `origin/main`（`13830a7`）。
- 推送阻塞：`git push -u origin main` 报 `fatal: could not read Username for 'https://github.com': Device not configured`。
  - 已排查：`~/.git-credentials` 仅有 `icode.baidu.com` 与 `cnb.cool`；osxkeychain 无 github 条目；无 `~/.netrc`、无 `gh`、环境变量无 token；`~/.ssh/id_rsa` 存在但 `ssh -T git@github.com` 返回 `Permission denied (publickey)`，且 ssh-agent 无身份。
  - 需使用者配置 PAT 或 SSH 后执行：`git -C /Users/shenjunyu/Desktop/workbuddy-work push -u origin main`（详见 `docs/environment/accounts-and-links.md`）。
  - 独立仓库推送：`git -C /Users/shenjunyu/Desktop/workbuddy-work/dist/civil-ontology-workbuddy push -u origin main`（需先在 GitHub 新建 `wsxf/civil-ontology-workbuddy`）。

## 本机入口

- `repos/.repo-list` 与 `repos/*/overview.md` 已登记 `agent-workspace` 与 `civil-ontology-plugin-dsh`；上游源码克隆在 `repos/.source/civil-ontology-plugin-dsh`（不进 git）。

## 待确认

- fork 核查：`wsxf/civil-ontology-plugin-dsh` 公开 API 404，上游 `forks_count=0`，`wsxf` 13 个公开仓库中无该插件；账号下唯一可见 fork 是 `wsxf/LawTaskBench-CN`（fork 自 `liuranfeng/LawTaskBench-CN`，中文法律实务评测基准，不是本插件）。需使用者确认是否新建独立仓库。
- 本机无 GitHub 推送凭据（`git credential fill` 失败），工作区提交仅落在本地；推送与新建远端仓库需使用者执行。
