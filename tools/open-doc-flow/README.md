# OpenDocFlow

基于 WPS→PDF 逆向结论设计的**纯开源、容错优先**文档转 PDF 工具。  
当前交付 **v0.1.0**：先把常见格式稳定转成 PDF，并在架构上为后续 PDF 与 Office/文本格式互转预留扩展点。

- 包名：`opendocflow`
- CLI：`odflow`
- 许可证：Apache-2.0
- 默认模式：`parse-friendly`（解析友好优先：不丢可见内容、不泄露隐藏内容、文字可提取）

## 能力范围

| 输入类型 | 格式 | 后端 |
|---|---|---|
| Word | docx / doc / odt / rtf | LibreOffice Headless |
| Excel | xlsx / xls / ods | LibreOffice Headless |
| Slides | pptx / ppt / odp | LibreOffice Headless |
| 文本类 | txt / md / markdown / html / htm / csv / tsv | 安全 HTML 预处理 + LibreOffice |
| 图片 | jpg / jpeg / png / gif / bmp / tif / tiff / webp | Pillow + ReportLab（WPS Photo2Pdf 几何公式） |
| 未来 | PDF → TXT/图片/Markdown/HTML/DOCX/XLSX/PPTX | 接口已预留，v0.1 不实现 |

## 从 WPS 逆向吸收的逻辑

| WPS 实测/逆向结论 | OpenDocFlow 落地 |
|---|---|
| 损坏文档先尝试打开/修复，而不是直接判死 | 安全修复链：ZIP 本地头恢复、XML 非法控制字符清洗、白名单重建、健康文件绝不改写 |
| 缺字体族静默回退，字符级可见性才是关键 | 字体目录扫描 + 字符/码点覆盖率诊断 + 输出 PDF 嵌入与 ToUnicode 校验 |
| Excel 打印区、隐藏表/行列、手动分页、fitToPage、空行 | 清单提取与隐藏内容校验；禁止 `SinglePageSheets=true`；隐藏内容泄露直接判失败 |
| 固定行高/合并单元格会裁剪长文本 | 解析友好模式自动解除裁剪风险（移除固定行高或增高合并行），默认保留打印区/分页设置 |
| Word keepNext / widow / cantSplit / repeatHeader | 保留原文件属性交给 LibreOffice 原生渲染；校验文本完整性而不是强求页数一致 |
| PPT 图片 DPI 元数据不影响放置尺寸 | 按对象几何尺寸转换；图片输入统一按 96 PPI 与 WPS 公式换算 |
| WPS 忽略 EXIF 方向、只取 TIFF 首帧 | 我们主动按 EXIF 旋转；多帧 TIFF 默认逐帧输出（可配 `--frames first`） |
| Photo2Pdf 等比居中公式与部分失败语义 | 精确复刻几何公式；批处理逐文件隔离、允许部分成功并输出清单 |
| 字体子集/Unicode 映射影响可搜索性 | 后置校验嵌入、子集、ToUnicode、文本抽取可用性 |
| 批处理有 Success/Failed 列表 | `BatchResult` 与 CLI 退出码 0/1/2 区分成功、部分失败/降级、全部失败 |

## 环境依赖

- Python 3.9+（本机 `/usr/bin/python3` 为 3.9.6）
- Python 包：`Pillow`、`reportlab`、`pypdf`、`lxml`、`fonttools`、`Markdown`
  （测试额外需要 `pytest`、`python-docx`、`openpyxl`、`python-pptx`）
- 系统工具（可选但强烈建议）：
  - LibreOffice 7.4+（Office/RTF/HTML/文本转换所需；本机 26.2.4.2）
  - Poppler：`pdftotext`、`pdffonts`、`pdftoppm`、`pdfinfo`（独立校验；缺失时自动回退 pypdf）

## 安装与运行

### 1. 直接用源码运行（本机推荐）

```bash
cd tools/open-doc-flow
PYTHONPATH=src /usr/bin/python3 -m opendocflow doctor
PYTHONPATH=src /usr/bin/python3 -m opendocflow convert input.docx -o output.pdf
```

或使用启动脚本：

```bash
./bin/odflow convert input.xlsx -o output.pdf
```

### 2. 安装 wheel

```bash
python3 -m pip install dist/opendocflow-0.1.0-py3-none-any.whl
odflow doctor
odflow convert input.pptx -o output.pdf
```

### 3. 直接运行单文件 zipapp（本机已有依赖时）

```bash
/usr/bin/python3 dist/odflow-0.1.0.pyz --version
/usr/bin/python3 dist/odflow-0.1.0.pyz convert input.docx -o output.pdf
```

## 常用命令

```bash
# 环境自检
odflow doctor --json

# 单文件转换
odflow convert input.docx -o output.pdf --report report.json

# 严格校验（内容缺失即判定失败，不发布产物）
odflow convert input.xlsx -o output.pdf --verify strict

# 解析友好 / 保真模式切换
odflow convert input.xlsx -o output.pdf --mode parse-friendly
odflow convert input.xlsx -o output.pdf --mode fidelity

# 批量转换（逐文件隔离子进程，允许部分成功）
odflow batch ./inputs -o ./outputs --jobs 2 --recursive --report batch.json

# 多张图片合并为一个 PDF（含 EXIF 方向修正、多帧 TIFF）
odflow merge-images a.jpg b.png c.tiff -o album.pdf

# 独立校验已生成 PDF
odflow verify output.pdf --json

# 输出可解析内容清单 sidecar
odflow convert input.docx -o output.pdf --content-sidecar

# 查看支持格式与未来方向
odflow formats --json
```

### 退出码

| 退出码 | 含义 |
|---:|---|
| 0 | 全部成功 |
| 1 | 转换失败 / 全部失败 |
| 2 | 降级或部分失败（PDF 已产出但校验存在告警，或批处理有失败项） |
| 3 | 参数、环境或安全前置错误 |

## 校验体系

每个产物都会经过独立于转换后端的校验：

- `structure`：pypdf + pdfinfo，PDF 可解析、非加密、页数 > 0、页面尺寸合法
- `content`：pdftotext（回退 pypdf）对照源文档必要标记，缺失则降级/严格模式失败
- `visibility`：隐藏表/隐藏行列/隐藏幻灯片/备注/打印区外内容不得出现在 PDF
- `fonts`：字体嵌入、ToUnicode、非标准字体未嵌入检查
- `visual`：pdftoppm 低分辨率渲染抽查空白页与预期页数

`--verify basic|standard|strict` 控制强度。任何隐藏内容泄露或结构失败都不会发布产物。

## 公开用例验证

当前结果：

- 单元 + 集成 + 故障测试：**215 passed**
- 公开样本在线验证：**34/34 passed**（28 成功、1 降级、4 加密拒绝、1 损坏文件优雅失败）

见 [docs/verification.md](docs/verification.md) 与 `validation/public_report.{md,json}`。  
验证脚本：`scripts/validate_public_cases.py`（下载 Apache POI、python-docx、python-pptx、LibreOffice、Pillow 等公开测试样本，样本二进制不入库）。

## 设计文档

- [docs/architecture.md](docs/architecture.md)：架构、管线、模块边界、WPS 逻辑逐项落地、风险与自审
- [docs/verification.md](docs/verification.md)：验证方法、公开用例与验收指标
- [docs/compatibility.md](docs/compatibility.md)：格式兼容矩阵、限制与 PDF 反向规划
- [THIRD_PARTY.md](THIRD_PARTY.md)：第三方组件及许可证

## 安全声明

- 不执行文档宏；LibreOffice 使用隔离 profile 与短时子进程。
- ZIP 输入检查成员数、解压总量、压缩比、路径穿越与符号链接。
- HTML/Markdown 清洗脚本、事件属性、远程资源与本地越界图片引用。
- 加密文档返回 `ENCRYPTED_DOCUMENT`，不尝试破解。
- 解析修复只作用于隔离副本，健康文件零改写。
- 默认限制：输入 100 MiB、解压 512 MiB、1 万成员、压缩比 200×、单文件 120s。

## 许可证

Apache License 2.0。详见 `LICENSE`。
