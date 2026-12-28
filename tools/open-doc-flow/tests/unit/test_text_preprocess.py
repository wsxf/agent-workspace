"""Unit tests for text-family preprocessing (txt/md/html/csv/tsv)."""
from __future__ import annotations

import lxml.html as lxml_html
import pytest

from opendocflow.errors import UnsupportedFormatError
from opendocflow.models import ConvertOptions, DetectedFormat
from opendocflow.preprocess.text import (
    MAX_CSV_COLS,
    MAX_CSV_ROWS,
    ParseError,
    base_css,
    decode_text,
    preprocess_text,
    sanitize_html,
)


def _det(fmt: str) -> DetectedFormat:
    return DetectedFormat(fmt=fmt, family="text", container="file", extension_hint=fmt)


def _read_html(path):
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# decode_text
# ---------------------------------------------------------------------------


def test_decode_text_utf8():
    text, enc = decode_text("中文 abc".encode("utf-8"))
    assert text == "中文 abc"
    assert enc == "utf-8"


def test_decode_text_utf8_bom_stripped():
    text, enc = decode_text(b"\xef\xbb\xbfhello")
    assert text == "hello"
    assert enc == "utf-8-sig"


def test_decode_text_utf16_and_utf32_bom():
    text, enc = decode_text("你好".encode("utf-16"))
    assert text == "你好"
    assert enc == "utf-16"

    text32, enc32 = decode_text("你好".encode("utf-32"))
    assert text32 == "你好"
    assert enc32 == "utf-32"


def test_decode_text_gb18030_auto():
    raw = "中文测试".encode("gb18030")
    text, enc = decode_text(raw)
    assert text == "中文测试"
    assert enc == "gb18030"


def test_decode_text_explicit_encoding():
    raw = "中文".encode("gb18030")
    text, enc = decode_text(raw, "gb18030")
    assert text == "中文"
    assert enc == "gb18030"


def test_decode_text_invalid_bytes_raise_parse_error():
    with pytest.raises(ParseError):
        decode_text(b"\x81")


def test_decode_text_explicit_wrong_encoding_raises():
    raw = "中文".encode("gb18030")
    with pytest.raises(ParseError):
        decode_text(raw, "utf-8")


def test_decode_text_unknown_codec_raises():
    with pytest.raises(ParseError):
        decode_text(b"abc", "no-such-codec")


# ---------------------------------------------------------------------------
# TXT
# ---------------------------------------------------------------------------


def test_preprocess_txt_preserves_text_and_markers(tmp_path):
    content = "第一行 <tag> & stuff\n\n第二行\n    缩进保留"
    src = tmp_path / "note.txt"
    src.write_text(content, encoding="utf-8")

    outcome = preprocess_text(src, _det("txt"), tmp_path / "work", ConvertOptions())

    assert outcome.path == tmp_path / "work" / "prepared.html"
    assert outcome.path.exists()
    assert outcome.family == "writer"
    assert outcome.manifest.kind == "text"
    assert outcome.manifest.excluded_markers == []
    assert outcome.warnings == []

    html_out = _read_html(outcome.path)
    assert '<meta charset="utf-8">' in html_out
    assert "white-space: pre-wrap" in html_out
    assert "word-wrap: break-word" in html_out
    assert "font-family" in html_out
    assert "Noto Sans CJK SC" in html_out
    assert "&lt;tag&gt; &amp; stuff" in html_out
    assert "<tag>" not in html_out

    doc = lxml_html.fromstring(html_out)
    pre = doc.find(".//pre")
    assert pre is not None
    assert pre.text == content

    markers = outcome.manifest.required_markers
    assert "第一行 <tag> & stuff" in markers
    assert "第二行" in markers
    assert "缩进保留" in markers
    assert len(markers) <= 12
    # Markers must not leak the HTML template.
    assert all("font-family" not in m and "template" not in m for m in markers)
    assert outcome.manifest.layout_hints["encoding"] == "utf-8"
    assert outcome.manifest.text_chars == len(content)
    assert "encoding=utf-8" in outcome.notes
    assert "encoding=utf-8" in outcome.manifest.notes


def test_preprocess_txt_gb18030_decoding(tmp_path):
    src = tmp_path / "gbk.txt"
    src.write_bytes("中文内容测试".encode("gb18030"))
    outcome = preprocess_text(src, _det("txt"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)
    assert "中文内容测试" in html_out
    assert outcome.manifest.layout_hints["encoding"] == "gb18030"
    assert any("encoding=gb18030" in n for n in outcome.notes)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def test_preprocess_markdown_tables_code_and_sanitize(tmp_path):
    md = (
        "# 标题一\n\n"
        "段落内容。\n\n"
        "```python\nprint(\"hi\")\n```\n\n"
        "| A | B |\n| - | - |\n| 1 | 2 |\n\n"
        "<script>alert(1)</script>\n"
    )
    src = tmp_path / "doc.md"
    src.write_text(md, encoding="utf-8")

    outcome = preprocess_text(src, _det("md"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)
    lower = html_out.lower()

    assert outcome.manifest.kind == "markdown"
    assert "<h1" in lower and "标题一" in html_out
    assert "<table" in lower and "<th" in lower
    assert "<code" in lower and "print" in html_out
    assert "<script" not in lower
    assert "alert(1)" not in html_out
    assert any("<script>" in note for note in outcome.notes)
    assert "标题一" in outcome.manifest.required_markers
    assert outcome.manifest.text_chars > 0


def test_preprocess_markdown_removes_remote_image(tmp_path):
    md = "![remote](http://evil.example/x.png)\n\n正文\n"
    src = tmp_path / "img.md"
    src.write_text(md, encoding="utf-8")
    outcome = preprocess_text(src, _det("markdown"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)
    assert "evil.example" not in html_out
    assert "正文" in html_out


# ---------------------------------------------------------------------------
# sanitize_html
# ---------------------------------------------------------------------------


def test_sanitize_html_blocks_unsafe_content_and_fixes_local_images(tmp_path):
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    local_img = site / "assets" / "pic.png"
    local_img.write_bytes(b"fake-png-bytes")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"secret")

    raw = f"""<html><head><title>页面</title>
<meta http-equiv="refresh" content="0;url=http://evil.example/">
<style>
@import url(http://evil.example/x.css);
body {{ background: url(https://evil.example/bg.png) no-repeat; color: red; }}
</style>
</head><body>
<h1 onclick="alert(1)">标题</h1>
<script>alert(1)</script>
<iframe src="http://evil.example/frame"></iframe>
<form action="http://evil.example"><input name="q"><button>go</button></form>
<a href="javascript:alert(1)">危险链接</a>
<img src="http://evil.example/remote.png" alt="远程图">
<img src="assets/pic.png" alt="本地图">
<img src="../outside.png" alt="越界图">
<img src="data:image/png;base64,AAAA" alt="数据图">
<p style="background:url(http://evil.example/p.png)">正文段落</p>
</body></html>"""

    output, notes = sanitize_html(raw, base_dir=site)
    lower = output.lower()

    for bad in (
        "<script",
        "alert(1)",
        "onclick",
        "javascript:",
        "evil.example",
        "@import",
        "http-equiv",
        "<iframe",
        "<form",
        "<input",
        "<button",
        "outside.png",
    ):
        assert bad not in lower, f"unsafe fragment survived: {bad}"

    assert local_img.resolve().as_uri() in output
    assert "越界图" in output  # alt preserved after src removal
    assert "data:image/png;base64,AAAA" in output
    assert "危险链接" in output
    assert "正文段落" in output
    assert "color: red" in output  # safe inline style kept
    assert '<meta charset="utf-8">' in output
    assert "white-space: pre-wrap" in output
    assert output.startswith("<!DOCTYPE html>")
    assert any("<script>" in n for n in notes)
    assert any("remote image" in n for n in notes)


def test_sanitize_html_fragment_wrapped_and_local_images_disabled(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    local_img = site / "pic.png"
    local_img.write_bytes(b"fake")

    output, _notes = sanitize_html(
        '<p>片段</p><img src="pic.png" alt="图">',
        base_dir=site,
        allow_local_images=False,
    )
    assert "片段" in output
    assert "file://" not in output
    assert "pic.png" not in output
    assert "图" in output  # alt kept
    assert '<meta charset="utf-8">' in output
    assert "</html>" in output


def test_sanitize_html_without_base_dir_drops_local_images():
    output, _notes = sanitize_html('<img src="pic.png" alt="图">', base_dir=None)
    assert "pic.png" not in output
    assert "图" in output


def test_preprocess_html_sanitizes_and_wraps(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    src = site / "page.html"
    src.write_text(
        "<html><head><title>Doc</title></head>"
        "<body><script>window.x=1</script><p>可见文本段落</p></body></html>",
        encoding="utf-8",
    )
    outcome = preprocess_text(src, _det("html"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)

    assert outcome.manifest.kind == "html"
    assert "可见文本段落" in html_out
    assert "<script" not in html_out.lower()
    assert "window.x" not in html_out
    assert "可见文本段落" in outcome.manifest.required_markers
    assert any("<script>" in note for note in outcome.notes)
    assert any("<script>" in note for note in outcome.manifest.notes)


def test_preprocess_htm_extension_alias(tmp_path):
    src = tmp_path / "page.htm"
    src.write_text("<p>htm 内容</p>", encoding="utf-8")
    outcome = preprocess_text(src, _det("htm"), tmp_path / "work", ConvertOptions())
    assert outcome.manifest.kind == "html"
    assert "htm 内容" in _read_html(outcome.path)


# ---------------------------------------------------------------------------
# CSV / TSV
# ---------------------------------------------------------------------------


def test_preprocess_csv_preserves_leading_zeros_quotes_and_escapes(tmp_path):
    content = 'id,name,note\n001,"Doe, John","line1\nline2"\n002,"<b>x</b> & y",z\n'
    src = tmp_path / "data.csv"
    src.write_text(content, encoding="utf-8")

    outcome = preprocess_text(src, _det("csv"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)

    assert outcome.manifest.kind == "csv"
    assert outcome.manifest.layout_hints["row_count"] == 3
    assert outcome.manifest.layout_hints["col_count"] == 3
    assert outcome.manifest.text_chars > 0
    assert outcome.warnings == []

    assert '<meta charset="utf-8">' in html_out
    assert "<table" in html_out
    assert "border-collapse: collapse" in html_out
    assert "white-space: pre-wrap" in html_out
    assert "001" in html_out
    assert "Doe, John" in html_out
    assert "line1" in html_out and "line2" in html_out
    assert "&lt;b&gt;x&lt;/b&gt; &amp; y" in html_out
    assert "<b>x</b>" not in html_out

    doc = lxml_html.fromstring(html_out)
    cells = doc.xpath("//td|//th")
    assert [c.text for c in cells][:3] == ["id", "name", "note"]
    assert "001" in [c.text for c in cells]

    markers = outcome.manifest.required_markers
    assert "001" in markers
    assert "002" in markers
    assert "Doe, John" in markers
    assert len(markers) <= 12


def test_preprocess_tsv(tmp_path):
    src = tmp_path / "data.tsv"
    src.write_text("a\tb\n1\t2\n", encoding="utf-8")
    outcome = preprocess_text(src, _det("tsv"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)

    assert outcome.manifest.kind == "csv"
    assert outcome.manifest.layout_hints["row_count"] == 2
    assert outcome.manifest.layout_hints["col_count"] == 2
    assert outcome.manifest.layout_hints["delimiter"] == "\t"
    assert "<th>a</th>" in html_out
    assert "<td>2</td>" in html_out


def test_csv_row_limit_truncates_with_warning(tmp_path):
    lines = ["c1,c2"] + ["x,y"] * (MAX_CSV_ROWS + 5)
    src = tmp_path / "big.csv"
    src.write_text("\n".join(lines), encoding="utf-8")

    outcome = preprocess_text(src, _det("csv"), tmp_path / "work", ConvertOptions())
    assert outcome.manifest.layout_hints["row_count"] == MAX_CSV_ROWS
    assert any("ROWS_TRUNCATED" in w.code for w in outcome.warnings)
    assert any("truncated" in n.lower() for n in outcome.manifest.notes)
    assert any("truncated" in n.lower() for n in outcome.notes)


def test_csv_column_limit_truncates_with_warning(tmp_path):
    header = ",".join(f"c{i}" for i in range(MAX_CSV_COLS + 7))
    src = tmp_path / "wide.csv"
    src.write_text(header + "\n", encoding="utf-8")

    outcome = preprocess_text(src, _det("csv"), tmp_path / "work", ConvertOptions())
    html_out = _read_html(outcome.path)
    assert outcome.manifest.layout_hints["col_count"] == MAX_CSV_COLS
    assert any("COLS_TRUNCATED" in w.code for w in outcome.warnings)
    assert f"c{MAX_CSV_COLS - 1}" in html_out
    assert f"c{MAX_CSV_COLS + 5}" not in html_out


def test_csv_markers_sampled_deduped_and_truncated(tmp_path):
    lines = ["cell"] + [f"v{i}" for i in range(40)] + ["", "v1"]
    src = tmp_path / "many.csv"
    src.write_text("\n".join(lines), encoding="utf-8")

    outcome = preprocess_text(src, _det("csv"), tmp_path / "work", ConvertOptions())
    markers = outcome.manifest.required_markers
    assert len(markers) == 12
    assert markers[0] == "cell"
    assert markers[-1] == "v39"
    assert len(set(markers)) == len(markers)
    assert all(m.strip() for m in markers)


def test_csv_long_cell_marker_truncated_to_100(tmp_path):
    long_cell = "甲" * 300
    src = tmp_path / "long.csv"
    src.write_text(f"{long_cell}\n", encoding="utf-8")
    outcome = preprocess_text(src, _det("csv"), tmp_path / "work", ConvertOptions())
    markers = outcome.manifest.required_markers
    assert markers == [long_cell[:100]]


def test_txt_markers_sampled_and_bounded(tmp_path):
    content = "\n".join(f"line {i} " + "x" * 200 for i in range(40))
    src = tmp_path / "long.txt"
    src.write_text(content, encoding="utf-8")
    outcome = preprocess_text(src, _det("txt"), tmp_path / "work", ConvertOptions())
    markers = outcome.manifest.required_markers
    assert len(markers) == 12
    assert all(len(m) <= 120 for m in markers)
    assert markers[0].startswith("line 0")
    assert markers[-1].startswith("line 39")


def test_unsupported_format_raises(tmp_path):
    src = tmp_path / "file.bin"
    src.write_bytes(b"data")
    with pytest.raises(UnsupportedFormatError):
        preprocess_text(src, _det("pdf"), tmp_path / "work", ConvertOptions())


def test_base_css_contains_required_rules():
    css = base_css()
    assert "white-space: pre-wrap" in css
    assert "border-collapse: collapse" in css
    assert "max-width: 100%" in css
    assert "Noto Sans CJK SC" in css
    assert "DejaVu Sans" in css
