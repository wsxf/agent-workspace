# 账号与入口

本文件只记录坐标与语义，不记录任何密钥或 Token。

## GitHub

- 账号：`https://github.com/wsxf`
- workspace 仓库：`https://github.com/wsxf/agent-workspace`
- 本机 checkout：`/Users/shenjunyu/Desktop/workbuddy-work`
- 首个改造插件上游：`https://github.com/liuranfeng/civil-ontology-plugin-dsh`

## WorkBuddy 开放平台

- 主页 / 文档：`https://open.workbuddy.cn`
- 专家文档：`https://open.workbuddy.cn/docs/expert`
- 技能文档：`https://open.workbuddy.cn/docs/skill`
- 专家团文档：`https://open.workbuddy.cn/docs/expert-team`
- Buddy 应用文档：`https://open.workbuddy.cn/docs/buddy-app`
- 运营联系邮箱：`openworkbuddy@tencent.com`

## 凭据来源

- WorkBuddy 开放平台账号由使用者登录；本机不保存平台密码或 Token。
- GitHub 推送凭据由使用者本机 git credential 配置提供，不在仓库内保存。

## 推送与新建仓库

本机当前没有 github.com 凭据（`~/.git-credentials` 仅有 `icode.baidu.com`、`cnb.cool`），需要使用者先配置：

```bash
# 方式一：HTTPS + PAT（写入 store，注意勿提交）
printf 'protocol=https\nhost=github.com\nusername=wsxf\npassword=<PAT>\n\n' | git credential approve

# 方式二：SSH
gh auth login   # 或手动配置 ~/.ssh 公钥到 GitHub
```

配置后推送 workspace：

```bash
git -C /Users/shenjunyu/Desktop/workbuddy-work push -u origin main
```

适配插件单独建仓库（如使用本地 bundle `dist/civil-ontology-standalone.bundle`）：

```bash
git clone dist/civil-ontology-standalone.bundle civil-ontology-workbuddy
cd civil-ontology-workbuddy
git remote add origin https://github.com/wsxf/civil-ontology-workbuddy.git
git push -u origin main
```

## 已知仓库状态

- `wsxf/agent-workspace`：公开仓库，已存在。
- `wsxf/civil-ontology-plugin-dsh`：公开 API 404，上游 `forks_count=0`，`wsxf` 公开仓库中查无此插件（可能未创建或未公开）。
- `wsxf/LawTaskBench-CN`：`wsxf` 账号下唯一可见 fork（fork 自 `liuranfeng/LawTaskBench-CN`，中文法律实务任务基准），不是本插件。
- 待使用者确认是否新建 `wsxf/civil-ontology-workbuddy` 存放适配后的独立仓库（本地已备好 bundle）。
