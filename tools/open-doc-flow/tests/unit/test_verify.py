"""Unit tests for opendocflow.verify (structure, content, fonts, visual)."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

import opendocflow.verify.visual as visual_module
from opendocflow.models import CheckStatus, ContentManifest, VerifyLevel
from opendocflow.verify.content import (
    extract_text,
    normalize_for_match,
    verify_content,
)
from opendocflow.verify.fonts import verify_fonts
from opendocflow.verify.pdf import verify_structure
from opendocflow.verify.visual import verify_visual

HAS_PDFTOPPM = shutil.which("pdftoppm") is not None
requires_pdftoppm = pytest.mark.skipif(
    not HAS_PDFTOPPM, reason="pdftoppm not available"
)

_TTF_FONT_CANDIDATES = (
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)


def _find_ttf_font() -> Optional[Path]:
    for candidate in _TTF_FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


_TTF_FONT = _find_ttf_font()
_REGISTERED_FONTS = set()


def _ensure_cjk_font() -> str:
    name = "OdfTestSong"
    if name not in _REGISTERED_FONTS:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        _REGISTERED_FONTS.add(name)
    return "STSong-Light"


def _ensure_ttf_font() -> Optional[str]:
    if _TTF_FONT is None:
        return None
    name = "OdfTestTTF"
    if name not in _REGISTERED_FONTS:
        pdfmetrics.registerFont(TTFont(name, str(_TTF_FONT)))
        _REGISTERED_FONTS.add(name)
    return name


def _write_simple_pdf(
    path: Path, pages: int = 1, text: str = "OpenDocFlow PDF"
) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=A4)
    for index in range(pages):
        pdf.setFont("Helvetica", 14)
        pdf.drawString(72, 760, f"{text} page {index + 1}")
        pdf.showPage()
    pdf.save()
    return path


def _write_cjk_pdf(
    path: Path,
    text: str = "Hello OpenDocFlow 你好世界",
    pages: int = 1,
) -> Path:
    font_name = _ensure_cjk_font()
    pdf = canvas.Canvas(str(path), pagesize=A4)
    for _ in range(pages):
        pdf.setFont(font_name, 14)
        pdf.drawString(72, 760, text)
        pdf.showPage()
    pdf.save()
    return path


def _write_blank_pdf(path: Path) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.showPage()
    pdf.save()
    return path


def _write_image_only_pdf(path: Path, image_path: Path) -> Path:
    Image.new("RGB", (120, 120), (30, 90, 180)).save(image_path)
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.drawImage(str(image_path), 72, 400, width=300, height=300)
    pdf.showPage()
    pdf.save()
    return path


def _write_encrypted_pdf(path: Path) -> Path:
    from pypdf import PdfWriter

    plain = path.with_name(path.stem + "-plain.pdf")
    _write_simple_pdf(plain)
    writer = PdfWriter(clone_from=str(plain))
    writer.encrypt("secret-password")
    with path.open("wb") as handle:
        writer.write(handle)
    return path


# ---------------------------------------------------------------------------
# verify_structure
# ---------------------------------------------------------------------------


def test_verify_structure_valid_pdf(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "valid.pdf", pages=2)
    result = verify_structure(pdf)
    assert result.ok is True
    assert result.status == CheckStatus.PASS.value
    assert result.pages == 2
    assert result.encrypted is False
    assert result.issues == []
    assert len(result.page_sizes) == 2
    width, height = result.page_sizes[0]
    assert width == pytest.approx(595.28, abs=1.0)
    assert height == pytest.approx(841.89, abs=1.0)


def test_verify_structure_missing_file(tmp_path):
    result = verify_structure(tmp_path / "nope.pdf")
    assert result.ok is False
    assert result.status == CheckStatus.FAIL.value
    assert any("not found" in issue for issue in result.issues)


def test_verify_structure_empty_file(tmp_path):
    pdf = tmp_path / "empty.pdf"
    pdf.write_bytes(b"")
    result = verify_structure(pdf)
    assert result.ok is False
    assert result.status == CheckStatus.FAIL.value
    assert any("empty" in issue for issue in result.issues)


def test_verify_structure_non_pdf_content(tmp_path):
    pdf = tmp_path / "fake.pdf"
    pdf.write_bytes(b"this is definitely not a pdf file")
    result = verify_structure(pdf)
    assert result.ok is False
    assert result.status == CheckStatus.FAIL.value
    assert any("header" in issue for issue in result.issues)


def test_verify_structure_truncated_pdf(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "truncated.pdf")
    data = pdf.read_bytes()
    pdf.write_bytes(data[: len(data) // 2])
    result = verify_structure(pdf)
    assert result.ok is False
    assert result.status == CheckStatus.FAIL.value
    assert result.issues


def test_verify_structure_encrypted_pdf(tmp_path):
    pdf = _write_encrypted_pdf(tmp_path / "encrypted.pdf")
    result = verify_structure(pdf)
    assert result.ok is False
    assert result.status == CheckStatus.FAIL.value
    assert result.encrypted is True
    assert any("encrypted" in issue.lower() for issue in result.issues)


# ---------------------------------------------------------------------------
# verify_content
# ---------------------------------------------------------------------------


def test_extract_text_reads_latin_and_cjk(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "text.pdf")
    text = extract_text(pdf)
    assert "OpenDocFlow" in text
    assert "你好世界" in text


def test_normalize_for_match_handles_whitespace_case_and_zero_width():
    assert normalize_for_match("Hello \n OpenDocFlow") == normalize_for_match(
        "hello\u3000opendocflow"
    )
    assert normalize_for_match("Open\u200bDocFlow") == normalize_for_match(
        "OpenDocFlow"
    )
    assert normalize_for_match("A-B") == "a-b"
    assert normalize_for_match("") == ""


def test_verify_content_markers_pass(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "content.pdf")
    manifest = ContentManifest(
        kind="test",
        required_markers=["OpenDocFlow", "你好世界"],
        excluded_markers=["SECRET_TOKEN"],
    )
    result = verify_content(pdf, manifest, VerifyLevel.STANDARD)
    assert result.content_status == CheckStatus.PASS.value
    assert result.visibility_status == CheckStatus.PASS.value
    assert result.missing_markers == []
    assert result.excluded_hits == []
    assert result.extracted_chars > 0


def test_verify_content_missing_marker_partial_then_strict_fail(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "missing.pdf")
    manifest = ContentManifest(
        kind="test",
        required_markers=["OpenDocFlow", "不存在的标记"],
    )

    standard = verify_content(pdf, manifest, VerifyLevel.STANDARD)
    assert standard.content_status == CheckStatus.PARTIAL.value
    assert standard.missing_markers == ["不存在的标记"]
    assert standard.visibility_status == CheckStatus.PASS.value

    strict = verify_content(pdf, manifest, VerifyLevel.STRICT)
    assert strict.content_status == CheckStatus.FAIL.value
    assert strict.missing_markers == ["不存在的标记"]


def test_verify_content_excluded_marker_fail(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "excluded.pdf")
    manifest = ContentManifest(
        kind="test",
        required_markers=["OpenDocFlow"],
        excluded_markers=["你好世界", "NotPresent"],
    )
    result = verify_content(pdf, manifest, VerifyLevel.STANDARD)
    assert result.content_status == CheckStatus.PASS.value
    assert result.visibility_status == CheckStatus.FAIL.value
    assert result.excluded_hits == ["你好世界"]


def test_verify_content_basic_skips(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "basic.pdf")
    manifest = ContentManifest(
        kind="test",
        required_markers=["不存在的标记"],
        excluded_markers=["OpenDocFlow"],
    )
    result = verify_content(pdf, manifest, VerifyLevel.BASIC)
    assert result.content_status == CheckStatus.SKIPPED.value
    assert result.visibility_status == CheckStatus.SKIPPED.value
    assert result.missing_markers == []
    assert result.excluded_hits == []
    assert result.extracted_chars > 0


def test_verify_content_without_required_markers_skips_content(tmp_path):
    pdf = _write_cjk_pdf(tmp_path / "norequired.pdf")
    manifest = ContentManifest(kind="test", required_markers=[])
    result = verify_content(pdf, manifest, VerifyLevel.STANDARD)
    assert result.content_status == CheckStatus.SKIPPED.value
    assert result.visibility_status == CheckStatus.PASS.value


def test_image_only_pdf_has_no_extracted_text(tmp_path):
    pdf = _write_image_only_pdf(
        tmp_path / "image.pdf", tmp_path / "image.png"
    )
    text = extract_text(pdf)
    assert "OpenDocFlow" not in text
    manifest = ContentManifest(
        kind="image", required_markers=["OpenDocFlow"]
    )
    result = verify_content(pdf, manifest, VerifyLevel.STANDARD)
    assert result.content_status == CheckStatus.PARTIAL.value
    assert result.missing_markers == ["OpenDocFlow"]


# ---------------------------------------------------------------------------
# verify_fonts
# ---------------------------------------------------------------------------


def test_verify_fonts_standard_font_not_flagged(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "helvetica.pdf")
    result = verify_fonts(pdf)
    assert result.status == CheckStatus.PASS.value
    assert result.issues == []
    assert result.fonts
    assert any(font["base_font"] == "Helvetica" for font in result.fonts)
    assert any("standard font Helvetica" in note for note in result.notes)


@pytest.mark.skipif(_TTF_FONT is None, reason="no TTF font available")
def test_verify_fonts_embedded_ttf_pass(tmp_path):
    font_name = _ensure_ttf_font()
    assert font_name is not None
    pdf_path = tmp_path / "embedded.pdf"
    pdf = canvas.Canvas(str(pdf_path), pagesize=A4)
    pdf.setFont(font_name, 14)
    pdf.drawString(72, 760, "Hello OpenDocFlow")
    pdf.showPage()
    pdf.save()

    result = verify_fonts(pdf_path)
    assert result.status == CheckStatus.PASS.value
    assert result.issues == []
    embedded = [font for font in result.fonts if font["embedded"] == "yes"]
    assert embedded
    assert any(font["to_unicode"] == "yes" for font in embedded)


def test_verify_fonts_no_font_resources_skipped(tmp_path):
    # pypdf blank page has no /Resources at all; reportlab always injects a
    # default Helvetica font resource even for image-only PDFs.
    from pypdf import PdfWriter

    pdf_path = tmp_path / "nofont.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    result = verify_fonts(pdf_path)
    assert result.status == CheckStatus.SKIPPED.value
    assert result.fonts == []
    assert any("no fonts" in note for note in result.notes)


# ---------------------------------------------------------------------------
# verify_visual
# ---------------------------------------------------------------------------


def test_verify_visual_basic_skipped(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "visual-basic.pdf")
    result = verify_visual(pdf, VerifyLevel.BASIC)
    assert result.status == CheckStatus.SKIPPED.value
    assert result.rendered_pages == 0


@requires_pdftoppm
def test_verify_visual_text_page_pass(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "visual-text.pdf")
    workdir = tmp_path / "work"
    result = verify_visual(pdf, VerifyLevel.STANDARD, workdir=workdir)
    assert result.status == CheckStatus.PASS.value
    assert result.rendered_pages == 1
    assert result.issues == []
    assert not list(workdir.glob("odf-visual-*"))


@requires_pdftoppm
def test_verify_visual_image_only_page_pass(tmp_path):
    pdf = _write_image_only_pdf(
        tmp_path / "visual-image.pdf", tmp_path / "visual-image.png"
    )
    result = verify_visual(pdf, VerifyLevel.STANDARD)
    assert result.status == CheckStatus.PASS.value
    assert result.rendered_pages == 1


@requires_pdftoppm
def test_verify_visual_blank_page_partial(tmp_path):
    pdf = _write_blank_pdf(tmp_path / "blank.pdf")
    result = verify_visual(pdf, VerifyLevel.STANDARD)
    assert result.status == CheckStatus.PARTIAL.value
    assert result.rendered_pages == 1
    assert any("appears blank" in issue for issue in result.issues)


@requires_pdftoppm
def test_verify_visual_expected_pages_mismatch_partial(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "mismatch.pdf", pages=1)
    result = verify_visual(pdf, VerifyLevel.STANDARD, expected_pages=3)
    assert result.status == CheckStatus.PARTIAL.value
    assert any("expected 3 pages" in issue for issue in result.issues)


@requires_pdftoppm
def test_verify_visual_strict_renders_up_to_five(tmp_path):
    pdf = _write_simple_pdf(tmp_path / "strict.pdf", pages=3)
    result = verify_visual(pdf, VerifyLevel.STRICT)
    assert result.status == CheckStatus.PASS.value
    assert result.rendered_pages == 3
    assert result.issues == []


def test_verify_visual_missing_pdftoppm_skipped(tmp_path, monkeypatch):
    pdf = _write_simple_pdf(tmp_path / "no-tool.pdf")
    original_which = visual_module.shutil.which

    def fake_which(name, *args, **kwargs):
        if name == "pdftoppm":
            return None
        return original_which(name, *args, **kwargs)

    monkeypatch.setattr(visual_module.shutil, "which", fake_which)
    result = verify_visual(pdf, VerifyLevel.STANDARD)
    assert result.status == CheckStatus.SKIPPED.value
    assert result.rendered_pages == 0
    assert any("pdftoppm" in note for note in result.notes)


def test_verify_visual_pdftoppm_failure_partial(tmp_path, monkeypatch):
    pdf = _write_simple_pdf(tmp_path / "broken-tool.pdf")
    original_which = visual_module.shutil.which

    def fake_which(name, *args, **kwargs):
        if name == "pdftoppm":
            return str(tmp_path / "missing-pdftoppm-binary")
        return original_which(name, *args, **kwargs)

    monkeypatch.setattr(visual_module.shutil, "which", fake_which)
    result = verify_visual(pdf, VerifyLevel.STANDARD)
    assert result.status == CheckStatus.PARTIAL.value
    assert result.rendered_pages == 0
    assert any("pdftoppm failed" in note for note in result.notes)
