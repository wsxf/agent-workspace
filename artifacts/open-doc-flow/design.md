# OpenDocFlow 设计、审核与实现清单

Goal：基于 WPS→PDF 逆向结论，建设纯开源、稳定、容错的“其他格式 → PDF”工具，并为后续 PDF 与其他格式互转预留扩展；架构师设计+审核，并行实现，公开用例验证后推送仓库并交付打包工具。

## 输入与依据

- `document-parser/artifacts/wps-pdf-research/OUTCOME.md`（WPS 十专题逆向审核稿）
- `document-parser/artifacts/wps-layout-experiment-20261222/results/SYNC-SUMMARY.md` 与 `facts.json`（41 份真机样本）
- 本地环境：macOS 15.6.1、Python 3.9.6（Pillow/reportlab/pypdf/lxml/fontTools/Markdown/pytest 等）、LibreOffice 26.2.4.2、Poppler。
- 仓库约束：`git@github.com:wsxf/agent-workspace.git`，当前仅有 SSH push 权限，无 GitHub 建仓 API token；采用架构师方案 A：在现有仓库 `tools/open-doc-flow/` 建独立工程目录。

## 架构师结论

项目 **OpenDocFlow**（包 `opendocflow`，CLI `odflow`，Apache-2.0，v0.1.0）：

- 管线：`detect → security/preflight → repair → preprocess/manifest → font diagnosis → backend convert → postprocess → independent verify → atomic publish`。
- 后端：LibreOffice Headless（Office/ODF/HTML/文本）+ Pillow/ReportLab（图片，WPS Photo2Pdf 公式）；批处理逐文件子进程隔离。
- 容错：ZIP 本地头恢复、XML 非法控制字符清洗、白名单重建；健康文件零改写；不猜正文。
- 版式/内容：Excel 隐藏表/行列/打印区外内容进入排除清单；解析友好模式对固定行高/合并长文本做局部防裁剪；Word 保留 keepNext/widow/cantSplit/tblHeader；PPT 排除隐藏页/备注。
- 字体：字符级 cmap 覆盖诊断 + 输出 PDF 嵌入/ToUnicode 检查；缺字报告 `U+XXXX`。
- 图片：EXIF 方向主动修正；多帧 TIFF 默认全帧；几何公式精确复刻。
- 校验：结构（pypdf/pdfinfo）、内容（pdftotext 对照标记）、可见性（排除标记命中即 fail）、字体、视觉（pdftoppm 抽检）；隐藏泄露/结构失败不发布。
- 未来：PDF→TXT/图片（v0.2）、PDF→Markdown/HTML（v0.3）、PDF→Office 另立项；后端注册表支持非 PDF 目标方向。

## 架构师自审与修订

- **P0 隐藏内容泄露**：关闭全表适页不够，必须有排除标记 + PDF 文本命中检测；命中直接失败。
- **P0 误修**：禁止暴力恢复 XML/删除正文；健康文件不改写；关键部件缺失直接失败。
- **P0 虚假成功**：PDF 可打开≠转换成功；五层独立校验，standard 缺失降级、strict 失败。
- **P0 安全隔离**：Cartesian 防 ZIP bomb/路径穿越/XXE/宏；LibreOffice 隔离 profile、shell=False、超时 killpg；macOS 无强沙箱，不可信输入需容器。
- **P1 字体误判**：cmap、嵌入、ToUnicode、实际抽取分开校验。
- **P1 范围膨胀**：v0.1 不做 OCR/自研排版/PDF 反向重建/GUI。
- **修订基线**：v0.1.0 纯开源离线，默认 parse-friendly；公开样本 URL+SHA-256 可复现。

## 并行实现任务与文件边界

| 任务 | 文件 |
|---|---|
| T01 公共契约 | `models.py`、`errors.py`、`config.py` |
| T02 识别/安全/修复 | `detect.py`、`security.py`、`repair/{archive,xml,ooxml}.py` |
| T03 字体与后端 | `fonts/{catalog,coverage}.py`、`backends/{base,registry,libreoffice}.py` |
| T04 Office 预处理 | `preprocess/{word,excel,slides}.py` |
| T05 图片/文本 | `backends/image.py`、`preprocess/text.py` |
| T06 独立校验 | `verify/{pdf,content,fonts,visual}.py` |
| T07 编排/CLI | `pipeline.py`、`batch.py`、`worker.py`、`api.py`、`cli.py`、`report.py`、`postprocess.py` |
| T08 测试/交付 | `tests/{unit,integration,fault}`、`scripts/validate_public_cases.py`、`scripts/package.py`、文档 |

## 验收

- 单测/集成/故障测试全部通过（见 `OUTCOME.md`）。
- 公开用例验证报告 `tools/open-doc-flow/validation/public_report.{json,md}`。
- 源码推送至 `wsxf/agent-workspace`，打包产物（wheel/zip/tar/zipapp/SHA256SUMS）交付。
