# 打包与发布流程

## 本地校验与打包

```sh
# 运行全部结构检查和包校验
python3 -m pytest tests

# 校验所有技能与专家包
python3 tools/package.py --check

# 打包为可上传的 zip（输出到 dist/）
python3 tools/package.py --all

# 只打包指定包
python3 tools/package.py experts/civil-ontology
python3 tools/package.py skills/workbuddy-publish
```

zip 结构规则：

- 技能包：zip 根目录直接是技能目录（含 `SKILL.md`）。
- 专家 / 专家团包：zip 根目录直接是专家目录（含 `.codebuddy-plugin/plugin.json`）。
- 包内不包含 `node_modules/`、`.git/`、测试产物等无关文件。

## 上传到 WorkBuddy

1. 登录 [WorkBuddy 开放平台](https://open.workbuddy.cn) 并完成开发者入驻与资质认证。
2. 进入对应能力（技能 / 专家 / 专家团），新建并上传 `dist/` 中的 zip。
3. 平台解析失败时：对照 [包结构与字段](package-formats.md) 检查必填字段、数量约束、路径与头像规格。
4. 补齐市场展示信息后提交审核，审核通过后发布上线。
5. 版本更新：修改版本号 → 重新校验打包 → 上传新版本 → 重新审核。

上传入口怎么选：

- zip 根目录含 `SKILL.md` → 技能（技能市场【添加技能】）。
- zip 根目录含 `.codebuddy-plugin/plugin.json` → 专家 / 专家团（专家市场【我的专家】）。
- 专家包内的 `skills/` 随专家一起上传，不单独传。
- 收费：发布时可选免费或付费（一次性买断 / 按月订阅，目前仅技能与专家支持）；详见 [收入变现（收费）](../product-spec/workbuddy-monetization.md)。
- 具体示例见 [civil-ontology 使用手册](../features/civil-ontology-manual.md)。

## Buddy 应用

Buddy 应用在开放平台左侧导航按 5 个模块配置（创建应用 / 首页配置 / 市场配置 / 其他配置 / 预览调试），配置导出 JSON 可保存到 `buddy-apps/<name>/config.json` 版本管理。

发布流程：创建应用 → 填写基础信息 → 创建审核通过 → 分模块配置 → 预览调试 → 提交审核 → 发布上线。

## 发布前自检

- [ ] `python3 -m pytest tests` 与 `python3 tools/package.py --check` 通过。
- [ ] `displayDescription.zh` 在 40–50 字之间。
- [ ] `defaultInitPrompt` 与 `quickPrompts[0]` 一致。
- [ ] `tags`、`quickPrompts` 各 3 条，中英文齐全。
- [ ] 头像为 512×512 PNG/JPG 且 ≤500KB。
- [ ] 包内无真实 Token、密钥、本机绝对路径。
- [ ] `README.md` 说明用途与使用方式。
