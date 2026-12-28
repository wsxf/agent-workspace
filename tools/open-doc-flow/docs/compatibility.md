# 兼容性与扩展规划

## 支持矩阵（v0.1.0）

| 输入 | 输出 | 后端 | 备注 |
|---|---|---|---|
| docx / doc / odt / rtf | pdf | LibreOffice | 保留原版式属性；不执行宏 |
| xlsx / xls / ods | pdf | LibreOffice | 遵守打印区/隐藏表/分页；解析友好模式防文本裁剪 |
| pptx / ppt / odp | pdf | LibreOffice | 不导出隐藏页/备注页 |
| txt / md / markdown | pdf | 安全 HTML + LibreOffice | 严格编码检测；Markdown 支持表格/代码块 |
| html / htm | pdf | 安全 HTML + LibreOffice | 清除脚本、远程资源、越界本地图片 |
| csv / tsv | pdf | HTML 表格 + LibreOffice | 全字段字符串、保留前导零、HTML 转义 |
| jpg/png/gif/bmp/tif/tiff/webp | pdf | Pillow + ReportLab | EXIF 旋转、白底透明合成、多帧 TIFF 默认全帧 |
| pdf | - | 预留 | v0.2/v0.3 实现反向转换 |

## 模式差异

- `parse-friendly`（默认）：优先不丢可见内容；对 Excel 固定行高/合并格做局部防裁剪修补。
- `fidelity`：不改写源文档版式，按原文件交给后端。

## 已知限制

- Office 格式依赖系统 LibreOffice；无 LibreOffice 时返回 `BACKEND_UNAVAILABLE`。
- 复杂公式/图表/EMF/SVG 的质量取决于 LibreOffice；本工具不承诺与 WPS 像素级一致，优先保证内容与可提取性。
- 嵌入 Office 文档内部的图片目前不主动做 EXIF 旋转；独立图片输入已修正。
- 故障注入按当前环境执行；macOS 下 LibreOffice 不是强沙箱，不可信输入建议额外容器隔离。
- 字体覆盖依赖本机字体；诊断缺失码点并报告，不内置大体积字库。

## PDF 反向扩展设计

`Backend.supports(source, target)` 与注册表已支持非 PDF 目标方向；后续新增：

- v0.2：`pdf_to_text`（pdftotext/PyMuPDF 可选）、`pdf_to_images`（pdftoppm）。
- v0.3：`pdf_to_markdown` / `pdf_to_html`（布局与阅读顺序恢复）。
- 更后期：`pdf_to_docx/xlsx/pptx` 单独设计，不承诺无损。

v0.1 对 PDF 输入返回 `UNSUPPORTED_FORMAT` 并明确提示将于后续版本提供。
