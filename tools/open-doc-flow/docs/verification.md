# 验证方案与证据

## 1. 测试分层

| 层级 | 位置 | 覆盖 |
|---|---|---|
| 单元测试 | `tests/unit/` | 格式识别、安全限制、修复、字体、预处理、图片几何、文本安全化、独立校验、LibreOffice 后端 |
| 集成测试 | `tests/integration/` | 真实 LibreOffice + Pillow 的 txt/md/csv/html/docx/xlsx/pptx/图片、损坏修复、隐藏内容、批处理、sidecar、CLI 退出码 |
| 故障测试 | `tests/fault/` | 缺文件、不支持格式、PDF 输入保留、输出冲突、加密 ODF、路径穿越、输入大小限制、空文件 |
| 公开样本验证 | `scripts/validate_public_cases.py` | 下载公开真实文档验证并输出 `validation/public_report.{json,md}` |

运行：

```bash
cd tools/open-doc-flow
/usr/bin/python3 -m pytest tests -q
PYTHONPATH=src /usr/bin/python3 scripts/validate_public_cases.py
```

## 2. 公开用例来源

全部来自公开仓库测试数据，脚本记录 URL 与 SHA-256，不把样本二进制提交进仓库：

- Apache POI `test-data/document`、`spreadsheet`、`slideshow`（正常文件、加密文件、损坏文件）
- python-docx / python-pptx 测试文件
- LibreOffice core ODF/RTF/HTML 测试样例
- recurser/exif-orientation-examples（EXIF Orientation=6）
- mwaskom/seaborn-data `iris.csv`
- Apache POI `README.md`

## 3. 判定标准

- 正常样本：状态为 `success` 或 `degraded`，PDF 存在，`structure=pass`。
- 加密样本：必须 `failed` 且 `error.code=ENCRYPTED_DOCUMENT`，不能静默产出。
- 损坏样本：必须被修复成功，或 gracefully 失败并给出稳定错误码（不允许非结构化崩溃）。
- 验收指标（发布门禁）：
  - 健康自造样本正常转换：100%
  - 白名单可修复样本恢复：100%
  - 必要内容标记保全：100%（standard 不足则 degraded，strict 直接失败）
  - 隐藏内容泄露：0
  - 故障连坐 / 虚假成功：0

## 4. 当前结果

- 单元/集成/故障测试：`215 passed`（`PYTHONPATH=src /usr/bin/python3 -m pytest tests -q`，33s）。
- 公开用例验证：`34/34 passed`（62,348 ms，见 `validation/public_report.{json,md}`）。
  - 28 个正常样本 `success`：Word/Excel/Slides（OOXML 与旧格式）、ODF、RTF、HTML、Markdown、CSV、EXIF 方向 JPG、TIFF。
  - 1 个 `degraded`：`poi_123233_charts.xlsx`（图表工作簿；图表标签按可见内容处理，可见表数值 `41506` 未被 LibreOffice 打印，给出告警而非虚假成功）。
  - 4 个加密样本（doc/xls/ppt/xlsx）全部以 `ENCRYPTED_DOCUMENT` 拒绝，无产物。
  - 1 个损坏样本 `xlsx-corrupted.xlsx` 优雅失败（`REPAIR_FAILED` 警告 + `BACKEND_FAILED`），无崩溃。
- 发布门禁结果：隐藏内容泄露 0，虚假成功 0，健康文件零改写，故障不连坐。
- 公开验证驱动的修复：
  - ODF 只严格校验关键 XML，避免 `Configurations2/accelerator/current.xml` 误判损坏。
  - Excel 清单识别图表引用的隐藏表标签（如 `Camping Equipment`），不把它们当隐藏泄露。
  - Excel 必含标记优先文本型单元格，避免日期序列号与格式化显示不一致。
  - 解析友好模式对“右侧有内容阻挡”的截断单元格自动扩列宽（如 `Inflow Date`）。
  - Word 只读取被引用的页眉页脚并跳过动态字段（页码），避免分页差异造成误报。
  - 内容校验同时使用 `pdftotext -layout` 与原始顺序，并对长标记支持跨栏顺序匹配。
