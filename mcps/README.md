# MCP / 连接器

WorkBuddy 专家可声明运行时依赖的 MCP 服务或已有连接器，召唤前由平台弹出引导卡片。

- 专家包内声明：`plugin.json` 的 `dependencies.mcpServers` / `dependencies.connectors`，或包根目录 `.mcp.json`。
- 本机编码 Agent 的项目级 MCP 配置源：`mcps/<platform>/`（`claude` / `codex` / `comate`），由 `install.sh` 合并到运行时配置。
- Token 使用 `${VAR}` 占位，严禁写入真实凭据。
- 字段说明见 [包结构与字段](../docs/development/package-formats.md)。

当前暂无配置。
