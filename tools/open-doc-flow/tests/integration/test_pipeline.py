"""End-to-end pipeline integration tests (real LibreOffice + image backend)."""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

from opendocflow import Converter, ConvertOptions
from opendocflow.models import Status
from opendocflow.verify.content import extract_text


pytestmark = pytest.mark.integration


def _convert(tmp_path: Path, source: Path, **kwargs):
    out = tmp_path / (source.stem + ".pdf")
    options = ConvertOptions(**kwargs)
    result = Converter().convert(source, out, options=options)
    return result, out


def test_txt_conversion(tmp_path):
    src = tmp_path / "hello.txt"
    src.write_text("Hello OpenDocFlow 你好世界\nLine 2 <tag> & stuff\n", encoding="utf-8")
    result, out = _convert(tmp_path, src)
    assert result.status == Status.SUCCESS, result.error
    assert out.exists() and out.stat().st_size > 0
    assert result.verification.structure == "pass"
    assert result.verification.content == "pass"
    assert result.metrics.pages >= 1
    text = extract_text(out)
    assert "OpenDocFlow" in text and "你好世界" in text


def test_markdown_csv_html_conversion(tmp_path):
    md = tmp_path / "doc.md"
    md.write_text("# 标题\n\n- 项目 A\n- 项目 B\n\n| 列1 | 列2 |\n|---|---|\n| x1 | y1 |\n", encoding="utf-8")
    result, out = _convert(tmp_path, md)
    assert result.status == Status.SUCCESS, result.error
    text = extract_text(out)
    assert "标题" in text and "项目" in text and "x1" in text

    csv_path = tmp_path / "table.csv"
    csv_path.write_text("代码,名称\n001,甲\n002,乙\n", encoding="utf-8")
    result, out = _convert(tmp_path, csv_path)
    assert result.status == Status.SUCCESS, result.error
    text = extract_text(out)
    assert "001" in text and "甲" in text

    html_path = tmp_path / "page.html"
    html_path.write_text(
        "<html><body><script>alert(1)</script><h1>网页标题</h1>"
        "<p onclick='x()'>正文段落</p><img src='https://example.com/a.png'></body></html>",
        encoding="utf-8",
    )
    result, out = _convert(tmp_path, html_path)
    assert result.status == Status.SUCCESS, result.error
    text = extract_text(out)
    assert "网页标题" in text and "正文段落" in text
    assert "alert(1)" not in text


def test_docx_conversion(tmp_path):
    src = tmp_path / "doc.docx"
    doc = Document()
    doc.add_heading("合同标题", 0)
    for i in range(1, 13):
        doc.add_paragraph(f"第{i}段 MarkerDocx-{i:02d}")
    doc.save(src)
    result, out = _convert(tmp_path, src)
    assert result.status == Status.SUCCESS, result.error
    assert result.metrics.pages >= 1
    assert result.verification.content == "pass"
    text = extract_text(out)
    assert "合同标题" in text and "MarkerDocx-12" in text


def test_xlsx_conversion_hides_hidden_content(tmp_path):
    src = tmp_path / "book.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Visible"
    ws["A1"] = "标题 Title"
    for r in range(2, 20):
        ws.cell(row=r, column=1, value=f"可见行{r} VISIBLE_{r}")
    ws.cell(row=19, column=1, value="隐藏行 HIDDEN_ROW_19")
    ws.row_dimensions[19].hidden = True
    hidden = wb.create_sheet("Hidden")
    hidden["A1"] = "隐藏表 HIDDEN_SHEET"
    hidden.sheet_state = "hidden"
    ws.print_area = "A1:A18"
    wb.save(src)

    result, out = _convert(tmp_path, src)
    assert result.status == Status.SUCCESS, result.error
    assert result.verification.content == "pass"
    assert result.verification.visibility == "pass"
    text = extract_text(out)
    assert "可见行2" in text
    assert "HIDDEN_SHEET" not in text
    assert "HIDDEN_ROW_19" not in text


def test_xlsx_parse_friendly_unclip(tmp_path):
    src = tmp_path / "clip.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 12
    ws["A1"] = "短"
    long_text = "长文本内容" * 20 + " TAIL_END_UNCLIP"
    ws["A2"] = long_text
    ws["A2"].alignment = ws["A2"].alignment.copy(wrap_text=True)
    ws.row_dimensions[2].height = 20
    wb.save(src)

    result, out = _convert(tmp_path, src)
    assert result.status in {Status.SUCCESS, Status.DEGRADED}, result.error
    assert any(r.rule == "excel_unclip_row_height" for r in result.repairs), result.repairs
    text = extract_text(out)
    from opendocflow.verify.content import normalize_for_match

    assert "tail_end_unclip" in normalize_for_match(text)


def test_pptx_conversion(tmp_path):
    src = tmp_path / "deck.pptx"
    prs = Presentation()
    for i in range(1, 4):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"幻灯片 {i} SlideMarker_{i}"
        slide.placeholders[1].text = f"正文 {i} BodyMarker_{i}"
    prs.save(src)

    result, out = _convert(tmp_path, src)
    assert result.status == Status.SUCCESS, result.error
    assert result.metrics.pages == 3
    text = extract_text(out)
    assert "SlideMarker_1" in text and "SlideMarker_3" in text


def test_image_exif_and_multiframe(tmp_path):
    png = tmp_path / "red.png"
    Image.new("RGB", (240, 120), (220, 40, 40)).save(png)
    result, out = _convert(tmp_path, png)
    assert result.status == Status.SUCCESS, result.error
    assert result.metrics.pages == 1
    reader = PdfReader(str(out))
    box = reader.pages[0].mediabox
    assert abs(float(box.width) - 595.2756) < 0.5
    assert abs(float(box.height) - 841.8898) < 0.5

    tiff = tmp_path / "multi.tiff"
    im1 = Image.new("RGB", (80, 40), (0, 0, 255))
    im2 = Image.new("RGB", (80, 40), (0, 200, 0))
    im1.save(tiff, save_all=True, append_images=[im2])
    result, out = _convert(tmp_path, tiff)
    assert result.status == Status.SUCCESS, result.error
    assert result.metrics.pages == 2

    rotated = tmp_path / "rotated.jpg"
    im = Image.new("RGB", (40, 20), (10, 120, 200))
    exif = im.getexif()
    exif[0x0112] = 6
    im.save(rotated, exif=exif)
    result, out = _convert(tmp_path, rotated)
    assert result.status == Status.SUCCESS, result.error
    assert result.metrics.pages == 1


def test_corrupt_xml_repaired_then_converted(tmp_path):
    src = tmp_path / "broken.docx"
    doc = Document()
    doc.add_paragraph("Repairable content REPAIR_MARKER")
    doc.save(src)

    # Inject an illegal XML control character into word/document.xml.
    entries = {}
    with zipfile.ZipFile(src) as zf:
        for name in zf.namelist():
            entries[name] = zf.read(name)
    entries["word/document.xml"] = entries["word/document.xml"].replace(
        b"REPAIR_MARKER", b"REPAIR_MARKER\x01"
    )
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)

    result, out = _convert(tmp_path, src)
    assert result.status in {Status.SUCCESS, Status.DEGRADED}, result.error
    assert any(r.rule == "xml_sanitize" for r in result.repairs), result.repairs
    assert out.exists()
    assert "REPAIR_MARKER" in extract_text(out)


def test_batch_partial_failure(tmp_path):
    good = tmp_path / "good.txt"
    good.write_text("Batch good file 批处理内容", encoding="utf-8")
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"\x00\x01\x02\x03not-a-document")
    out_dir = tmp_path / "out"
    report = tmp_path / "batch-report.json"

    batch = Converter().batch(
        [good, bad],
        out_dir,
        batch_options=__import__("opendocflow").BatchOptions(jobs=2, report_path=str(report)),
    )
    assert batch.total == 2
    assert batch.success_count == 1
    assert batch.failed_count == 1
    assert report.exists()
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["total"] == 2
    assert len(payload["failed_file_list"]) == 1
    assert (out_dir / "good.pdf").exists()


def test_content_sidecar(tmp_path):
    src = tmp_path / "side.docx"
    doc = Document()
    doc.add_paragraph("Sidecar content SIDECAR_MARKER")
    doc.save(src)
    out = tmp_path / "side.pdf"
    result = Converter().convert(
        src, out, options=ConvertOptions(content_sidecar=True)
    )
    assert result.status == Status.SUCCESS, result.error
    assert result.sidecar_path and Path(result.sidecar_path).exists()
    payload = json.loads(Path(result.sidecar_path).read_text(encoding="utf-8"))
    assert payload["manifest"]["kind"] == "word"
    assert payload["source"]["name"] == "side.docx"


def test_cli_convert_and_exit_codes(tmp_path):
    from opendocflow.cli import main

    src = tmp_path / "cli.txt"
    src.write_text("CLI conversion 中文内容 CLI_MARKER", encoding="utf-8")
    out = tmp_path / "cli.pdf"
    report = tmp_path / "cli.json"
    code = main(["convert", str(src), "-o", str(out), "--json", "--report", str(report)])
    assert code == 0
    assert out.exists()
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "success"

    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"\x00\x01\x02")
    code = main(["convert", str(bad), "-o", str(tmp_path / "bad.pdf")])
    assert code == 1
