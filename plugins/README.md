# Plugins

第三方 / DSH 插件源码与改造工程。

- 原始插件源码放在 `plugins/<upstream-name>/`，或克隆为独立仓库并在 `repos/` 登记。
- 改造为 WorkBuddy 产物时，能力落到 `skills/` 或 `experts/`，并在 `docs/features/<name>.md` 记录能力映射、差异与验收。
- 不改动上游源码目录中与改造无关的文件；改造产物自包含，不依赖上游运行时。

当前：首个插件 `civil-ontology-plugin-dsh` 已改造为 `experts/civil-ontology/`，详见 [civil-ontology](../docs/features/civil-ontology.md)。
