"""Unit tests for opendocflow.repair (archive/xml/ooxml)."""
from __future__ import annotations

import hashlib
import struct
import zipfile
from pathlib import Path

import pytest
from docx import Document

from opendocflow.detect import detect_format
from opendocflow.errors import RepairFailedError
from opendocflow.models import ConvertOptions, RepairLevel
from opendocflow.repair.archive import (
    read_zip_entries_safely,
    rebuild_zip,
    scan_zip_local_headers,
)
from opendocflow.repair.ooxml import repair_input
from opendocflow.repair.xml import (
    has_illegal_control_chars,
    is_well_formed_xml,
    sanitize_xml_bytes,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_docx(path: Path, text: str = "Hello World") -> Path:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))
    return path


def copy_zip(src: Path, dst: Path, replace=None, exclude=()) -> Path:
    replace = replace or {}
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename in exclude:
                continue
            data = zin.read(info.filename)
            if info.filename in replace:
                data = replace[info.filename]
            zout.writestr(info.filename, data)
    return dst


def read_member(path: Path, name: str) -> bytes:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name)


# ---------------------------------------------------------------------------
# repair/xml.py
# ---------------------------------------------------------------------------


def test_has_illegal_control_chars():
    assert has_illegal_control_chars(b"<a>\x00</a>") is True
    assert has_illegal_control_chars(b"<a>\x0b</a>") is True
    assert has_illegal_control_chars(b"<a>\t\r\n</a>") is False
    assert has_illegal_control_chars(b"<a>ok</a>") is False


def test_sanitize_removes_illegal_and_keeps_whitespace():
    data = b"\xef\xbb\xbf<a>\tkeep\x01drop\nkeep\r</a>"
    cleaned, rules = sanitize_xml_bytes(data)
    assert cleaned == b"<a>\tkeepdrop\nkeep\r</a>"
    assert any("removed_utf8_bom" in r for r in rules)
    assert any("removed_illegal_control_chars:1" in r for r in rules)
    assert is_well_formed_xml(cleaned)


def test_sanitize_removes_doctype_with_internal_subset():
    data = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe "boom"> <!ELEMENT foo ANY>]>'
        b"<foo>bar</foo>"
    )
    cleaned, rules = sanitize_xml_bytes(data)
    assert b"DOCTYPE" not in cleaned
    assert any("removed_doctype" in r for r in rules)
    assert is_well_formed_xml(cleaned)


def test_sanitize_normalizes_ascii_declaration_encoding():
    data = b'<?xml version="1.0" encoding="iso-8859-1"?><root>ascii</root>'
    cleaned, rules = sanitize_xml_bytes(data)
    assert b'encoding="utf-8"' in cleaned
    assert any("normalized_xml_declaration_encoding" in r for r in rules)
    assert is_well_formed_xml(cleaned)


def test_is_well_formed_xml_strict():
    assert is_well_formed_xml(b"<root><a/></root>") is True
    assert is_well_formed_xml(b"<root><a></root>") is False
    assert is_well_formed_xml(b"<root>\x01</root>") is False


# ---------------------------------------------------------------------------
# repair/archive.py
# ---------------------------------------------------------------------------


def test_read_zip_entries_and_rebuild_roundtrip(tmp_path):
    src = tmp_path / "sample.docx"
    make_docx(src, "roundtrip")
    entries = read_zip_entries_safely(src, ConvertOptions())
    assert "word/document.xml" in entries
    out = tmp_path / "out.docx"
    rebuild_zip(entries, out)
    with zipfile.ZipFile(out) as zf:
        assert zf.testzip() is None
        assert set(zf.namelist()) == set(entries)
    assert Document(str(out)).paragraphs[0].text == "roundtrip"


def test_scan_zip_local_headers_recovers_without_central_directory(tmp_path):
    src = make_docx(tmp_path / "good.docx")
    raw = src.read_bytes()
    eocd = raw.rfind(b"PK\x05\x06")
    cd_offset = struct.unpack_from("<I", raw, eocd + 16)[0]
    truncated = raw[:cd_offset]
    entries = scan_zip_local_headers(truncated)
    assert "word/document.xml" in entries
    assert "word/document.xml" in read_zip_entries_safely(src, ConvertOptions())


# ---------------------------------------------------------------------------
# repair/ooxml.py
# ---------------------------------------------------------------------------


def test_healthy_docx_is_not_rewritten(tmp_path):
    src = make_docx(tmp_path / "good.docx", "healthy")
    before = sha256(src)
    workdir = tmp_path / "work"
    outcome = repair_input(src, detect_format(src), workdir, ConvertOptions())
    assert outcome.repaired is False
    assert outcome.healthy is True
    assert outcome.path == src
    assert outcome.records == []
    assert sha256(src) == before
    assert not (workdir / "repaired.docx").exists()


def test_illegal_control_chars_sanitized_and_content_preserved(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Hello")
    original_xml = read_member(src, "word/document.xml")
    assert b"Hello" in original_xml
    bad_xml = original_xml.replace(b"Hello", b"He\x01ll\x0bo")
    bad = copy_zip(src, tmp_path / "bad.docx", replace={"word/document.xml": bad_xml})
    before = sha256(bad)

    workdir = tmp_path / "work"
    outcome = repair_input(bad, detect_format(bad), workdir, ConvertOptions())
    assert outcome.repaired is True
    assert outcome.healthy is False
    assert outcome.path != bad
    assert outcome.path.exists()
    assert sha256(bad) == before

    rules = [r.rule for r in outcome.records]
    assert "xml_sanitize" in rules
    sanitize_record = next(r for r in outcome.records if r.rule == "xml_sanitize")
    assert "word/document.xml" in sanitize_record.members

    repaired_xml = read_member(outcome.path, "word/document.xml")
    assert b"\x01" not in repaired_xml
    assert b"\x0b" not in repaired_xml
    assert is_well_formed_xml(repaired_xml)
    assert Document(str(outcome.path)).paragraphs[0].text == "Hello"


def test_bom_and_doctype_removed(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Keep Me")
    original_xml = read_member(src, "word/document.xml")
    decl_end = original_xml.find(b"?>") + 2
    doctype = b'\n<!DOCTYPE foo [<!ENTITY xxe "boom">]>'
    bad_xml = b"\xef\xbb\xbf" + original_xml[:decl_end] + doctype + original_xml[decl_end:]
    bad = copy_zip(src, tmp_path / "bom_doctype.docx", replace={"word/document.xml": bad_xml})

    outcome = repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert outcome.repaired is True
    repaired_xml = read_member(outcome.path, "word/document.xml")
    assert not repaired_xml.startswith(b"\xef\xbb\xbf")
    assert b"DOCTYPE" not in repaired_xml
    assert b"ENTITY" not in repaired_xml
    assert is_well_formed_xml(repaired_xml)
    assert Document(str(outcome.path)).paragraphs[0].text == "Keep Me"


def test_truncated_central_directory_recovered(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Recovered Text")
    raw = src.read_bytes()
    eocd = raw.rfind(b"PK\x05\x06")
    assert eocd != -1
    cd_offset = struct.unpack_from("<I", raw, eocd + 16)[0]
    bad = tmp_path / "bad.docx"
    bad.write_bytes(raw[:cd_offset])
    with pytest.raises(zipfile.BadZipFile):
        zipfile.ZipFile(bad)

    outcome = repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert outcome.repaired is True
    assert outcome.healthy is False
    assert any(r.rule == "zip_rebuild" for r in outcome.records)
    with zipfile.ZipFile(outcome.path) as zf:
        assert zf.testzip() is None
        assert "word/document.xml" in zf.namelist()
    assert Document(str(outcome.path)).paragraphs[0].text == "Recovered Text"


def test_missing_body_part_raises(tmp_path):
    src = make_docx(tmp_path / "src.docx")
    bad = copy_zip(src, tmp_path / "missing_body.docx", exclude=("word/document.xml",))
    with pytest.raises(RepairFailedError) as exc_info:
        repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert "word/document.xml" in str(exc_info.value)


def test_missing_content_types_raises(tmp_path):
    src = make_docx(tmp_path / "src.docx")
    bad = copy_zip(src, tmp_path / "missing_ct.docx", exclude=("[Content_Types].xml",))
    with pytest.raises(RepairFailedError) as exc_info:
        repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert "[Content_Types].xml" in str(exc_info.value)


def test_unfixable_malformed_xml_raises(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Broken")
    original_xml = read_member(src, "word/document.xml")
    bad_xml = original_xml[: len(original_xml) // 2]
    bad = copy_zip(src, tmp_path / "malformed.docx", replace={"word/document.xml": bad_xml})
    with pytest.raises(RepairFailedError):
        repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())


def test_repair_off_does_not_modify(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Hello")
    original_xml = read_member(src, "word/document.xml")
    bad_xml = original_xml.replace(b"Hello", b"He\x01llo")
    bad = copy_zip(src, tmp_path / "bad.docx", replace={"word/document.xml": bad_xml})
    before = sha256(bad)

    options = ConvertOptions(repair=RepairLevel.OFF)
    outcome = repair_input(bad, detect_format(bad), tmp_path / "work", options)
    assert outcome.repaired is False
    assert outcome.path == bad
    assert outcome.records == []
    assert "repair_disabled" in outcome.notes
    assert sha256(bad) == before
    assert not (tmp_path / "work" / "repaired.docx").exists()


def test_repair_off_reports_healthy_docx(tmp_path):
    src = make_docx(tmp_path / "good.docx")
    options = ConvertOptions(repair=RepairLevel.OFF)
    outcome = repair_input(src, detect_format(src), tmp_path / "work", options)
    assert outcome.repaired is False
    assert outcome.healthy is True
    assert outcome.path == src


def test_duplicate_members_keep_last_and_record(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Duplicate")
    bad = tmp_path / "dup.docx"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info.filename, zin.read(info.filename))
        zout.writestr("word/document.xml", zin.read("word/document.xml"))

    outcome = repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert outcome.repaired is True
    assert any(r.rule == "duplicate_members" for r in outcome.records)
    with zipfile.ZipFile(outcome.path) as zf:
        names = zf.namelist()
        assert names.count("word/document.xml") == 1
    assert Document(str(outcome.path)).paragraphs[0].text == "Duplicate"


def test_non_repairable_format_returns_healthy_unchanged(tmp_path):
    src = tmp_path / "doc.pdf"
    src.write_bytes(b"%PDF-1.4\n%%EOF\n")
    outcome = repair_input(src, detect_format(src), tmp_path / "work", ConvertOptions())
    assert outcome.path == src
    assert outcome.repaired is False
    assert outcome.healthy is True
    assert outcome.records == []


def test_backslash_member_name_normalized(tmp_path):
    src = make_docx(tmp_path / "src.docx", "Names")
    bad = tmp_path / "backslash.docx"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            name = info.filename
            if name == "word/document.xml":
                name = "word\\document.xml"
            zout.writestr(name, zin.read(info.filename))

    outcome = repair_input(bad, detect_format(bad), tmp_path / "work", ConvertOptions())
    assert outcome.repaired is True
    assert any(r.rule == "member_name_normalize" for r in outcome.records)
    with zipfile.ZipFile(outcome.path) as zf:
        assert "word/document.xml" in zf.namelist()
        assert "word\\document.xml" not in zf.namelist()
    assert Document(str(outcome.path)).paragraphs[0].text == "Names"
