"""Tests for Word preprocessing and manifest generation."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest
from docx import Document

from opendocflow.errors import CorruptDocumentError
from opendocflow.models import ConvertOptions, DetectedFormat, Mode
from opendocflow.preprocess.word import build_word_manifest, preprocess_word


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("FIRST_PARAGRAPH_WORD_ALPHA")
    doc.add_paragraph("SECOND_PARAGRAPH_WORD_BETA")
    keep = doc.add_paragraph("THIRD_PARAGRAPH_WORD_GAMMA")
    keep.paragraph_format.keep_with_next = True
    for idx in range(4, 8):
        doc.add_paragraph(f"BODY_PARAGRAPH_{idx}_WORD")
    doc.add_paragraph("LONG_UNIQUE_PARAGRAPH_" + "X" * 180)
    doc.add_paragraph("TAIL_ONE_PARAGRAPH_MARKER")
    doc.add_paragraph("TAIL_TWO_PARAGRAPH_MARKER")
    doc.add_paragraph("LAST_PARAGRAPH_WORD_OMEGA")

    hidden_only = doc.add_paragraph()
    hidden_run = hidden_only.add_run("HIDDEN_SECRET_WORD_MARKER")
    hidden_run.font.hidden = True

    mixed = doc.add_paragraph()
    mixed.add_run("VISIBLE_PART_WORD ")
    mixed_hidden = mixed.add_run("HIDDEN_MIXED_PART_WORD")
    mixed_hidden.font.hidden = True

    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "TABLE_FIRST_CELL_MARKER"
    table.cell(0, 1).text = "TABLE_HEADER_SECOND_CELL"
    table.cell(1, 0).text = "TABLE_BODY_CELL_MARKER"

    section = doc.sections[0]
    section.header.paragraphs[0].text = "HEADER_VISIBLE_MARKER"
    section.footer.paragraphs[0].text = "FOOTER_VISIBLE_MARKER"

    doc.save(path)


def test_word_manifest_markers_and_hidden_text(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    _make_docx(source)

    manifest = build_word_manifest(source)

    assert manifest.kind == "word"
    assert manifest.text_chars > 0
    assert manifest.required_markers
    assert len(manifest.required_markers) <= 12
    assert len(manifest.excluded_markers) <= 20
    assert all(len(marker) <= 120 for marker in manifest.required_markers)
    assert all(len(marker) <= 120 for marker in manifest.excluded_markers)

    required = manifest.required_markers
    assert "FIRST_PARAGRAPH_WORD_ALPHA" in required
    assert "LAST_PARAGRAPH_WORD_OMEGA" in required
    assert "TABLE_FIRST_CELL_MARKER" in required
    assert any(marker.startswith("LONG_UNIQUE_PARAGRAPH_") for marker in required)

    excluded = manifest.excluded_markers
    assert "HIDDEN_SECRET_WORD_MARKER" in excluded
    assert "HIDDEN_MIXED_PART_WORD" in excluded

    for hidden in ("HIDDEN_SECRET_WORD_MARKER", "HIDDEN_MIXED_PART_WORD"):
        assert not any(hidden in marker for marker in required)

    hints = manifest.layout_hints
    for key in (
        "keepNext",
        "widowControl",
        "cantSplit",
        "tblHeader",
        "sections",
        "images",
    ):
        assert key in hints
    assert hints["keepNext"] >= 1
    assert hints["sections"] >= 1


def test_preprocess_word_returns_original_without_modification(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    workdir = tmp_path / "work"
    workdir.mkdir()
    _make_docx(source)
    before = _sha256(source)

    detected = DetectedFormat(fmt="docx", family="writer", container="zip")
    outcome = preprocess_word(
        source, detected, workdir, ConvertOptions(mode=Mode.PARSE_FRIENDLY)
    )

    assert outcome.path == source
    assert outcome.family == "writer"
    assert outcome.repairs == []
    assert outcome.warnings == []
    assert outcome.notes
    assert outcome.manifest.required_markers
    assert _sha256(source) == before
    assert list(workdir.iterdir()) == []


def test_word_corrupt_zip_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip document")
    with pytest.raises(CorruptDocumentError):
        build_word_manifest(bad)

    missing = tmp_path / "missing.docx"
    with zipfile.ZipFile(missing, "w") as zf:
        zf.writestr("word/styles.xml", "<w:styles/>")
    with pytest.raises(CorruptDocumentError):
        build_word_manifest(missing)
