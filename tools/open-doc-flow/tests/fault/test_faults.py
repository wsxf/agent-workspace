"""Fault and security boundary tests for the pipeline."""
from __future__ import annotations

import zipfile
from pathlib import Path

from opendocflow import Converter, ConvertOptions
from opendocflow.models import Status


pytestmark = __import__("pytest").mark.fault


def test_missing_input_fails_structurally(tmp_path):
    result = Converter().convert(tmp_path / "missing.docx", tmp_path / "out.pdf")
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "INPUT_NOT_FOUND"
    assert result.target is None


def test_unsupported_input(tmp_path):
    src = tmp_path / "random.bin"
    src.write_bytes(bytes(range(32)) * 10)
    result = Converter().convert(src, tmp_path / "out.pdf")
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "UNSUPPORTED_FORMAT"


def test_pdf_input_is_reserved(tmp_path):
    src = tmp_path / "input.pdf"
    src.write_bytes(b"%PDF-1.4\n%%EOF\n")
    result = Converter().convert(src, tmp_path / "out.pdf")
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "UNSUPPORTED_FORMAT"


def test_output_exists_without_overwrite(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("abc", encoding="utf-8")
    out = tmp_path / "a.pdf"
    out.write_bytes(b"existing")
    result = Converter().convert(src, out, options=ConvertOptions(overwrite=False))
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "OUTPUT_EXISTS"
    assert out.read_bytes() == b"existing"


def test_encrypted_odf_detected(tmp_path):
    src = tmp_path / "secret.odt"
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        zf.writestr("content.xml", "<office:document-content/>")
        zf.writestr(
            "META-INF/manifest.xml",
            '<manifest:manifest><manifest:file-entry manifest:full-path="content.xml">'
            "<manifest:encryption-data/></manifest:file-entry></manifest:manifest>",
        )
    result = Converter().convert(src, tmp_path / "out.pdf")
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "ENCRYPTED_DOCUMENT"


def test_unsafe_zip_path_traversal(tmp_path):
    src = tmp_path / "evil.xlsx"
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("../escape.txt", "bad")
    result = Converter().convert(src, tmp_path / "out.pdf")
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "UNSAFE_ARCHIVE"


def test_input_size_limit(tmp_path):
    src = tmp_path / "big.txt"
    src.write_text("x" * 2048, encoding="utf-8")
    result = Converter().convert(
        src, tmp_path / "out.pdf", options=ConvertOptions(max_input_bytes=1024)
    )
    assert result.status == Status.FAILED
    assert result.error and result.error.code == "INPUT_TOO_LARGE"


def test_empty_file(tmp_path):
    src = tmp_path / "empty.txt"
    src.write_bytes(b"")
    result = Converter().convert(src, tmp_path / "out.pdf")
    # Empty txt has no markers but should either convert or fail clearly; never crash.
    assert result.status in {Status.SUCCESS, Status.DEGRADED, Status.FAILED}
    assert result.status != Status.FAILED or result.error is not None
