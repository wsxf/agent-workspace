"""Tests for PowerPoint preprocessing and manifest generation."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Dict

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from opendocflow.errors import CorruptDocumentError
from opendocflow.models import ConvertOptions, DetectedFormat, Mode
from opendocflow.preprocess.slides import build_slide_manifest, preprocess_slides


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_pptx(path: Path, tmp_path: Path) -> None:
    image_path = tmp_path / "pixel.png"
    Image.new("RGB", (16, 16), (255, 0, 0)).save(image_path)

    prs = Presentation()

    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "SLIDE_ONE_TITLE_MARKER"
    slide1.placeholders[1].text = "SLIDE_ONE_BODY_UNIQUE_MARKER_LONG"
    slide1.notes_slide.notes_text_frame.text = "NOTES_ONLY_UNIQUE_MARKER"

    slide2 = prs.slides.add_slide(prs.slide_layouts[5])
    slide2.shapes.title.text = "SLIDE_TWO_TITLE_MARKER"
    table = slide2.shapes.add_table(
        2, 2, Inches(1), Inches(2), Inches(4), Inches(1)
    ).table
    table.cell(0, 0).text = "SLIDE_TWO_TABLE_MARKER_UNIQUE"

    slide3 = prs.slides.add_slide(prs.slide_layouts[6])
    slide3.shapes.add_picture(str(image_path), Inches(1), Inches(1))
    textbox = slide3.shapes.add_textbox(
        Inches(1), Inches(2), Inches(4), Inches(1)
    )
    textbox.text_frame.text = "SLIDE_THREE_TEXTBOX_MARKER_UNIQUE"

    prs.save(path)


def _rewrite_zip_member(path: Path, member: str, data: bytes) -> None:
    with zipfile.ZipFile(path, "r") as zf:
        members: Dict[str, bytes] = {
            info.filename: zf.read(info.filename)
            for info in zf.infolist()
            if not info.is_dir()
        }
    members[member] = data
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, payload in members.items():
            zout.writestr(name, payload)
    tmp.replace(path)


def _set_slide_root_hidden(path: Path, member: str) -> None:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read(member)
    root = etree.fromstring(xml)
    root.set("show", "0")
    _rewrite_zip_member(
        path, member, etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    )


def _set_sld_id_hidden(path: Path, slide_index: int) -> None:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("ppt/presentation.xml")
    root = etree.fromstring(xml)
    sld_ids = [
        elem
        for elem in root.iter()
        if isinstance(elem.tag, str) and elem.tag.rsplit("}", 1)[-1] == "sldId"
    ]
    sld_ids[slide_index].set("show", "0")
    _rewrite_zip_member(
        path,
        "ppt/presentation.xml",
        etree.tostring(root, xml_declaration=True, encoding="UTF-8"),
    )


def test_slide_manifest_markers_layout_and_notes(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    _make_pptx(source, tmp_path)

    manifest = build_slide_manifest(source)

    assert manifest.kind == "slides"
    assert manifest.text_chars > 0
    assert 0 < len(manifest.required_markers) <= 12
    assert len(manifest.excluded_markers) <= 20
    assert all(len(marker) <= 120 for marker in manifest.required_markers)

    required = manifest.required_markers
    assert "SLIDE_ONE_TITLE_MARKER" in required
    assert "SLIDE_ONE_BODY_UNIQUE_MARKER_LONG" in required
    assert "SLIDE_TWO_TABLE_MARKER_UNIQUE" in required
    assert "SLIDE_THREE_TEXTBOX_MARKER_UNIQUE" in required

    excluded = manifest.excluded_markers
    assert "NOTES_ONLY_UNIQUE_MARKER" in excluded
    assert all("NOTES_ONLY_UNIQUE_MARKER" not in marker for marker in required)

    hints = manifest.layout_hints
    assert hints["slide_count"] == 3
    assert hints["hidden_slide_count"] == 0
    assert hints["visible_slide_count"] == 3
    assert hints["tables"] >= 1
    assert hints["pictures"] >= 1
    assert hints["charts"] == 0


def test_slide_manifest_excludes_hidden_slide_by_root_show(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    _make_pptx(source, tmp_path)
    hidden = tmp_path / "hidden.pptx"
    hidden.write_bytes(source.read_bytes())
    _set_slide_root_hidden(hidden, "ppt/slides/slide2.xml")

    manifest = build_slide_manifest(hidden)

    assert manifest.layout_hints["hidden_slide_count"] == 1
    assert manifest.layout_hints["slide_count"] == 3
    assert "SLIDE_TWO_TABLE_MARKER_UNIQUE" not in manifest.required_markers
    assert any(
        "SLIDE_TWO_TABLE_MARKER_UNIQUE" in marker
        for marker in manifest.excluded_markers
    )
    assert "SLIDE_ONE_BODY_UNIQUE_MARKER_LONG" in manifest.required_markers
    assert "SLIDE_THREE_TEXTBOX_MARKER_UNIQUE" in manifest.required_markers
    assert any(
        "NOTES_ONLY_UNIQUE_MARKER" in marker
        for marker in manifest.excluded_markers
    )


def test_slide_manifest_excludes_hidden_slide_by_sld_id_show(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    _make_pptx(source, tmp_path)
    hidden = tmp_path / "hidden_by_id.pptx"
    hidden.write_bytes(source.read_bytes())
    _set_sld_id_hidden(hidden, 1)

    manifest = build_slide_manifest(hidden)

    assert manifest.layout_hints["hidden_slide_count"] == 1
    assert "SLIDE_TWO_TABLE_MARKER_UNIQUE" not in manifest.required_markers
    assert any(
        "SLIDE_TWO_TABLE_MARKER_UNIQUE" in marker
        for marker in manifest.excluded_markers
    )


def test_preprocess_slides_returns_original(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    workdir = tmp_path / "work"
    workdir.mkdir()
    _make_pptx(source, tmp_path)
    before = _sha256(source)

    detected = DetectedFormat(fmt="pptx", family="impress", container="zip")
    outcome = preprocess_slides(
        source, detected, workdir, ConvertOptions(mode=Mode.PARSE_FRIENDLY)
    )

    assert outcome.path == source
    assert outcome.family == "impress"
    assert outcome.repairs == []
    assert outcome.warnings == []
    assert outcome.notes
    assert outcome.manifest.required_markers
    assert _sha256(source) == before
    assert list(workdir.iterdir()) == []


def test_slides_corrupt_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pptx"
    bad.write_bytes(b"not a zip deck")
    with pytest.raises(CorruptDocumentError):
        build_slide_manifest(bad)

    missing = tmp_path / "missing.pptx"
    with zipfile.ZipFile(missing, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", "<p:sld/>")
    with pytest.raises(CorruptDocumentError):
        build_slide_manifest(missing)

    malformed = tmp_path / "malformed.pptx"
    with zipfile.ZipFile(malformed, "w") as zf:
        zf.writestr(
            "ppt/presentation.xml",
            "<p:presentation xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'",
        )
    with pytest.raises(CorruptDocumentError):
        build_slide_manifest(malformed)
