# OpenDocFlow 架构设计（v0.1.0）

> 设计输入：WPS→PDF 逆向审核稿（`wps-pdf-research/OUTCOME.md`）、41 份真机对拍汇总（`SYNC-SUMMARY.md`）与 `facts.json`。  
> 设计目标：**纯开源、容错优先、可验证、可扩展到 PDF 双向转换**，不重复造 Office 排版引擎。

## 1. 定位与边界

- 首版范围：DOCX/DOC/ODT/RTF、XLSX/XLS/ODS、PPTX/PPT/ODP、TXT/Markdown/HTML/CSV/TSV、常见图片 → PDF。
- 首版不做：OCR、CAD、自研排版、GUI、PDF→Office 重建、宏执行、联网传播。
- 后续规划：v0.2 PDF→TXT/图片；v0.3 PDF→Markdown/HTML；后续再评估 PDF→DOCX/XLSX/PPTX。
- 默认模式：`parse-friendly`（解析友好优先：不丢内容、不泄露隐藏内容、文字可提取），可切 `fidelity`。

## 2. 总体架构

```text
             CLI / Python SDK
                     │
              BatchController（子进程隔离）
                     │
             FormatDetector
                     │
          SecurityGuard / Preflight
                     │
              RepairEngine（白名单、只改副本）
                     │
          SourceContentManifest（必要/排除标记）
                     │
         FontResolver / LayoutFixer（Excel 防裁剪）
                     │
              BackendRegistry
             ┌───────┴────────┐
       LibreOffice       Pillow + ReportLab
             │                │
             └───────┬────────┘
                     │
               PostProcessor（仅在必要时重建页树）
                     │
               PDFVerifier（结构/内容/字体/可见性/视觉）
                     │
           ┌─────────┴─────────┐
         通过                 失败/降级
           │                     │
        原子发布           不发布或 degraded 报告
```

架构原则：

- 一个文件一个任务；每次转换使用独立临时目录与 LibreOffice profile。
- 后端只负责转换，不负责宣布成功；校验器独立于后端。
- 健康文件零改写；修复只作用于隔离副本并审计。
- 不引入数据库、队列、常驻服务；不依赖任何闭源组件。

## 3. 代码结构

```text
src/opendocflow/
├── cli.py / api.py / __main__.py       # CLI 与 Python API
├── pipeline.py                         # 单文件管线编排
├── batch.py / worker.py                # 批处理与子进程隔离
├── models.py / errors.py / config.py   # 公共契约、错误码、常量
├── detect.py                           # 魔数 + 容器识别
├── security.py                         # 大小/zip bomb/路径/加密预检
├── postprocess.py                      # PDF 后处理（必要时 pypdf 重建）
├── repair/
│   ├── archive.py                      # 安全读 zip、局部头恢复、重建
│   ├── xml.py                          # 严格 XML 校验、控制字符/DOCTYPE 清洗
│   └── ooxml.py                        # OOXML/ODF 白名单修复与复核
├── fonts/
│   ├── catalog.py                      # 字体目录/族/cmap 索引
│   └── coverage.py                     # 字符级覆盖诊断与回退族
├── preprocess/
│   ├── word.py                         # 可见文本 manifest + 隐藏文本排除
│   ├── excel.py                        # 打印区/隐藏行列/隐藏表 + 行高防裁剪
│   ├── slides.py                       # 隐藏页/备注排除 + 文本清单
│   └── text.py                         # 编码检测、Markdown/HTML 安全化、CSV 表格
├── backends/
│   ├── base.py / registry.py           # 后端协议与选择
│   ├── libreoffice.py                  # 隔离 profile、JSON filter、超时回收
│   └── image.py                        # Photo2Pdf 公式、EXIF、多帧、合并
└── verify/
    ├── pdf.py                          # 结构/页框/加密检查
    ├── content.py                      # 文本抽取与标记对照（含可见性）
    ├── fonts.py                        # 字体嵌入/ToUnicode
    └── visual.py                       # pdftoppm 渲染抽查
```

## 4. 转换管线

1. **detect**：魔数 + 容器内容（OOXML 成员、ODF mimetype、CFB 流名）识别真实格式；不信任扩展名。
2. **preflight / security**：输入大小、ZIP 成员数/解压量/压缩比/路径穿越/符号链接、加密检测（OOXML CFB、ODF manifest、PDF `/Encrypt`、Word FIB、Excel FILEPASS、PPT 标记）。
3. **repair**：对 OOXML/ODF 做 ZIP 重建与 XML 清洗；健康文件直接返回原路径不改写；修复超时 10s，修复失败降级尝试原文件并记录 `REPAIR_FAILED`。
4. **preprocess / manifest**：
   - Word：可见段落/表格/页眉页脚/脚注标记、隐藏文本排除、版式属性统计。
   - Excel：可见表 + 打印区内标记；隐藏表/行列/打印区外进入排除标记；`parse-friendly` 对固定行高+换行/合并长文本局部修补。
   - PPT：可见页文本标记；隐藏页、备注页文本进入排除标记。
   - 文本类：严格解码（BOM→UTF-8→GB18030→CP1252，不静默替换）、HTML 安全清洗、CSV 全字符串表格、统一 UTF-8 HTML。
5. **字体诊断**：本地字体 cmap 覆盖检查；缺失码点写入验证结果与警告，严格模式降级；不阻止转换。
6. **convert**：LibreOffice 导出 filter（不使用 `SinglePageSheets=true`）；图片后端按 WPS Photo2Pdf 公式排版。
7. **postprocess**：正常 PDF 不重编码；pypdf 读取失败时重建页树并记 note。
8. **verify**：结构、内容、字体、可见性、视觉五层独立校验。
9. **publish**：校验通过后写临时文件再 `os.replace` 原子发布；隐藏内容泄露/结构失败/严格模式内容缺失不发布。

## 5. WPS 逆向结论落地对照

| 逆向证据 | 落地位置 | 行为 |
|---|---|---|
| 先修后判、容错打开 | `repair/*`, `pipeline.py` | 本地头恢复、XML 控制字符清洗、白名单重建；不猜正文 |
| 字形索引/逐字符检查 | `fonts/catalog.py`, `coverage.py` | 按码点汇总 cmap，缺字报告 `U+XXXX` |
| 字体子集 + Unicode 映射 | `verify/fonts.py` | 嵌入/ToUnicode 检查，缺失告警或升级 |
| Excel 手动分页 vs fitToPage | `preprocess/excel.py`, `verify/content.py` | 不改分页设置；以内容完整性验收；隐藏内容校验 |
| 固定行高/合并格裁剪 | `preprocess/excel.py` | 解析友好模式解除裁剪；修补只改 worksheet 部件 |
| 隐藏表/行列不输出 | `preprocess/excel.py` | 清单排除 + PDF 文本命中即 `HIDDEN_CONTENT_LEAK` |
| Word keepNext/widow/cantSplit/tblHeader | `preprocess/word.py` | 保留原属性交由后端；校验全文而非页数 |
| PPT 隐藏页/备注/图片 DPI | `preprocess/slides.py` | 隐藏页/备注排除；图片尺寸按对象几何 |
| EXIF 方向 WPS 忽略 | `backends/image.py` | 主动 `exif_transpose` 修正 |
| TIFF 仅首帧 | `backends/image.py` | 默认逐帧（`--frames all`），可配 `first` |
| Photo2Pdf 公式 | `backends/image.py` | `s=min((W-2m)/w,(H-2m)/h)`，未放大时 `min(1,s)`，居中 |
| 批处理 Success/Failed 列表 | `batch.py`, `models.py` | 逐文件子进程、结果清单、部分失败继续 |

## 6. 关键数据契约

- `ConvertOptions`：mode/repair/verify/timeout/paper/margin/frames/limits。
- `ContentManifest`：必要标记、排除标记、版式提示、预期页数、文本字数。
- `ConvertResult`：源/目标哈希、状态（success/degraded/failed）、尝试记录、修复记录、警告、五层验证、指标、错误。
- `BatchResult`：成功/降级/失败计数与文件清单。

报告 JSON 不含源文档正文，只含标记摘要与统计；`--content-sidecar` 才输出内容清单附件。

## 7. 安全与资源边界

- 输入 ≤ 100 MiB；解压 ≤ 512 MiB；成员 ≤ 10000；压缩比 ≤ 200×。
- 拒绝 `..`/绝对路径/盘符/符号链接/重复成员（重复保留最后一个并记录）。
- XML 严格解析：关闭 DTD/外部实体/网络访问；清除非法控制字符与 DOCTYPE。
- HTML/Markdown：去脚本/事件属性/iframe/form/远程资源；本地图片只允许源目录内路径。
- LibreOffice：`shell=False`、隔离 `UserInstallation` profile、超时 killpg；不执行宏。
- 本机 macOS 资源隔离有限，不可信输入建议在容器/沙箱中运行（文档明示）。

## 8. 架构师自审与修订基线

自审阻断项及处理：

- **隐藏内容泄露**：不仅关闭全表适页，还做内容清单排除与 PDF 文本命中检查；命中直接 fail。
- **误修文档**：健康文件零改写；只清洗控制字符/重建容器；关键部件缺失直接 `REPAIR_FAILED`，不猜测恢复正文。
- **虚假成功**：五层验证；PDF 可打开不等于成功，内容缺失在 standard 记 degraded、strict 判 fail。
- **字体误判**：cmap 覆盖、字体嵌入、ToUnicode、实际文本抽取分项检查。
- **验证不可复现**：固定公开样本 URL + SHA-256 报告；字体/后端版本写入 doctor 与报告。
- **范围膨胀**：v0.1 不做 OCR/自研排版/PDF 反向重建/GUI；PDF 反向仅保留扩展点。

最终基线：OpenDocFlow v0.1.0，Python 3.9 兼容，Apache-2.0，纯开源离线，默认解析友好、白名单修复、逐文件隔离、独立校验。

## 9. 风险与后续

| 风险 | 缓解 |
|---|---|
| LibreOffice 体积/启动慢 | 批处理隔离 profile 并行；后续可做受限常驻池 |
| 字体环境差异 | 记录版本/字体，缺字诊断，允许 `--font-dir`；严格模式暴露风险 |
| 嵌入 Office 的图片 EXIF 未修正 | 当前仅独立图片链路修正，文档内图片交给后端原生行为（后续可预处理 media） |
| 复杂版式/图表与 WPS 差异 | 以内容完整与文字可提取为优先；页数差异仅记录 |
| Poppler 工具 GPL | 仅作为可选外部 CLI 做验证，pypdf 可回退；不静态链接 |
| 跨平台 | 目前验证 macOS ARM64；Linux 代码路径已兼容，需补实测 |
