# OpenDocFlow 交付结果（OUTCOME）

## 目标

基于 WPS→PDF 逆向结论，设计并建设纯开源、容错优先的“其他格式 → PDF”工具；为后续 PDF 与其他格式互转预留扩展；架构师完成设计与审核，并行实现，公开用例验证后推送仓库并交付打包工具。

## 交付物

- 工具源码：`tools/open-doc-flow/`（包 `opendocflow`，CLI `odflow`，Apache-2.0）
- 设计/审核：`artifacts/open-doc-flow/design.md`、`tools/open-doc-flow/docs/architecture.md`
- 验证报告：`tools/open-doc-flow/validation/public_report.{md,json}`
- 发行包（同时位于 `tools/open-doc-flow/dist/` 与 `dist/open-doc-flow-0.1.0/`）：
  - `opendocflow-0.1.0-py3-none-any.whl` — 109,817 B，sha256 `997778dbf40b0e0fbad819f9db36ec1e663b22ae7852114d5733d770e135ecd2`
  - `open-doc-flow-0.1.0.zip` — 180,650 B，sha256 `40939eca1a30950d351069441f845fa5dfce2072fd4034902731322f342d35e8`
  - `open-doc-flow-0.1.0.tar.gz` — 151,753 B，sha256 `b411566d040688f8822561cf45d5211a7cef95c3670107882f0634cf0783d989`
  - `odflow-0.1.0.pyz` — 227,886 B，sha256 `601b38b451c8e24a46ba6447ce30304bcd708a4138ed4c45f9a63aec88e8e361`
  - `SHA256SUMS`
- 仓库：`https://github.com/wsxf/agent-workspace`（SSH `origin/main`，目录 `tools/open-doc-flow/`）

## 实现要点

- 管线：`detect → security/preflight → repair → preprocess/manifest → fonts → backend → postprocess → independent verify → atomic publish`。
- 后端：LibreOffice Headless（Office/ODF/RTF/HTML/文本）+ Pillow/ReportLab（图片，精确复刻 WPS Photo2Pdf 公式）。
- WPS 逆向落地：安全修复链（ZIP 本地头恢复/XML 控制字符清洗/关键 XML 白名单）、隐藏表/行列/幻灯/备注泄露检测、Excel 行高与列宽防裁剪、字体字符级覆盖诊断、PDF 嵌入/ToUnicode 检查、EXIF 主动旋转、多帧 TIFF 全帧、批处理子进程隔离与部分失败语义。
- 扩展：`Backend.supports(source, target)` 与注册表支持未来 PDF→TXT/图片（v0.2）/Markdown/HTML（v0.3）方向；v0.1 对 PDF 输入返回 `UNSUPPORTED_FORMAT`。
- 安全：100 MiB 输入、512 MiB 解压、1 万成员、200× 压缩比上限；路径穿越/符号链接/XXE/宏/HTML 脚本与远程资源清洗；加密文档识别拒绝。

## 验证证据

- 工具测试：`cd tools/open-doc-flow && PYTHONPATH=src /usr/bin/python3 -m pytest tests -q`
  - 结果：`215 passed, 2 warnings in 33.22s`
- workspace 自检：`cd /Users/shenjunyu/Desktop/workbuddy-work && /usr/bin/python3 -m pytest tests -q`
  - 结果：`27 passed in 3.19s`
- 公开用例验证：`PYTHONPATH=src /usr/bin/python3 scripts/validate_public_cases.py`
  - 结果：`34/34 passed`（62,348 ms）
  - 28 个正常样本 `success`（Word/Excel/Slides/ODF/RTF/HTML/Markdown/CSV/EXIF JPG/TIFF）
  - 1 个降级：`poi_123233_charts.xlsx`（图表标签正确过滤；可见图像表数值 `41506` 未被 LibreOffice 打印，告警而非虚假成功）
  - 4 个加密样本（doc/xls/ppt/xlsx）均以 `ENCRYPTED_DOCUMENT` 拒绝
  - 1 个损坏样本 `xlsx-corrupted.xlsx` 优雅失败（`REPAIR_FAILED` + `BACKEND_FAILED`，无崩溃）
  - 隐藏内容泄露 0，健康文件零改写
- 打包产物可用性：
  - `./bin/odflow --version` → `0.1.0`
  - `/usr/bin/python3 dist/odflow-0.1.0.pyz convert <txt> -o <pdf>` → `success / pages=1 / structure=pass / content=pass`
  - wheel 安装到隔离目录后 `python -m opendocflow convert <txt> -o <pdf>` → `success / pages=1 / content=pass`

## 未决 / 后续

- PDF 反向转换（PDF→TXT/图片、→Markdown/HTML、→Office）按设计后续版本实现。
- `xlsx-corrupted.xlsx` 当前为优雅失败，可进一步按 WPS 容错思路增强 `_rels/.rels` 级重建。
- 图表工作簿中超出打印布局的可见单元格仍可能未渲染（记为 `degraded`）。
- 嵌入 Office 文档内部的图片 EXIF 方向未做预处理，仅独立图片输入修正。
- 当前只在 macOS 15.6.1 + LibreOffice 26.2.4.2 实测；Linux 路径兼容但需补跑。
- 因本机无 GitHub 建仓 token，采用架构师方案 A：推送到 `wsxf/agent-workspace` 的 `tools/open-doc-flow/`，未新建独立仓库。

## 仓库推送

- 初始功能提交：`bc586a7f6208268842fd062c124ca8b52a11fab2`（`main`，65 files, 16968 insertions）
- 远端：`git@github.com:wsxf/agent-workspace.git` `refs/heads/main` 已核对一致
- 后续仅本文件提交哈希回填（见 `git log -- artifacts/open-doc-flow/OUTCOME.md`）
