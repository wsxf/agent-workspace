"""Unit tests for opendocflow.security."""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from opendocflow.detect import detect_format
from opendocflow.errors import InputTooLargeError, UnsafeInputError
from opendocflow.models import ConvertOptions
from opendocflow.security import inspect_input


def build_cfb(streams):
    sector_size = 512
    stream_layout = []
    next_sid = 2
    for name, data in streams:
        count = max(1, (len(data) + sector_size - 1) // sector_size)
        sids = list(range(next_sid, next_sid + count))
        next_sid += count
        stream_layout.append((name, data, sids))
    if next_sid > sector_size // 4:
        raise ValueError("test CFB too large for single FAT sector")

    fat = [0xFFFFFFFF] * (sector_size // 4)
    fat[0] = 0xFFFFFFFD
    fat[1] = 0xFFFFFFFE
    for _name, _data, sids in stream_layout:
        for i, sid in enumerate(sids):
            fat[sid] = sids[i + 1] if i + 1 < len(sids) else 0xFFFFFFFE

    header = bytearray(512)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HH", header, 0x18, 0x3E, 3)
    struct.pack_into("<H", header, 0x1C, 0xFFFE)
    struct.pack_into("<HH", header, 0x1E, 9, 6)
    struct.pack_into("<I", header, 0x2C, 1)
    struct.pack_into("<I", header, 0x30, 1)
    struct.pack_into("<I", header, 0x38, 4096)
    struct.pack_into("<I", header, 0x3C, 0xFFFFFFFE)
    struct.pack_into("<I", header, 0x44, 0xFFFFFFFE)
    difat = [0xFFFFFFFF] * 109
    difat[0] = 0
    struct.pack_into("<109I", header, 0x4C, *difat)

    dir_sec = bytearray(512)

    def write_entry(idx, name, obj_type, start_sector, size, right=0xFFFFFFFF, child=0xFFFFFFFF):
        base = idx * 128
        enc = name.encode("utf-16-le")
        dir_sec[base : base + len(enc)] = enc
        struct.pack_into("<H", dir_sec, base + 0x40, len(enc) + 2)
        dir_sec[base + 0x42] = obj_type
        dir_sec[base + 0x43] = 1
        struct.pack_into("<I", dir_sec, base + 0x44, 0xFFFFFFFF)
        struct.pack_into("<I", dir_sec, base + 0x48, right)
        struct.pack_into("<I", dir_sec, base + 0x4C, child)
        struct.pack_into("<I", dir_sec, base + 0x74, start_sector)
        struct.pack_into("<Q", dir_sec, base + 0x78, size)

    write_entry(0, "Root Entry", 5, 0xFFFFFFFE, 0, child=1 if stream_layout else 0xFFFFFFFF)
    for i, (name, data, sids) in enumerate(stream_layout):
        idx = 1 + i
        right = idx + 1 if i + 1 < len(stream_layout) else 0xFFFFFFFF
        write_entry(idx, name, 2, sids[0], len(data), right=right)

    body = bytearray()
    body += struct.pack("<128I", *fat)
    body += dir_sec
    for _name, data, sids in stream_layout:
        body += data + b"\x00" * (len(sids) * sector_size - len(data))
    return bytes(header) + bytes(body)


def make_zip(path: Path, entries, stored=()):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            compress = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
            zf.writestr(name, data, compress_type=compress)
    return path


def inspect(path: Path, options: ConvertOptions = None):
    options = options or ConvertOptions()
    detected = detect_format(path)
    return detected, inspect_input(path, detected, options)


def test_input_too_large_raises(tmp_path):
    path = tmp_path / "big.bin"
    path.write_bytes(b"hello world")
    detected = detect_format(path)
    with pytest.raises(InputTooLargeError):
        inspect_input(path, detected, ConvertOptions(max_input_bytes=5))


def test_normal_docx_zip_is_safe(tmp_path):
    path = make_zip(
        tmp_path / "normal.docx",
        {
            "[Content_Types].xml": b"<Types/>",
            "word/document.xml": b"<w:document/>",
            "_rels/.rels": b"<Relationships/>",
        },
    )
    detected, report = inspect(path)
    assert detected.fmt == "docx"
    assert report.encrypted is False
    assert report.encryption_kind is None
    assert report.warnings == []


@pytest.mark.parametrize(
    "bad_name",
    [
        "../evil.txt",
        "/etc/passwd",
        "C:/evil.txt",
        "C:\\evil.txt",
        "dir\\..\\evil.txt",
        "a/../../b.txt",
        "back\\slash.txt",
    ],
)
def test_unsafe_member_paths_raise(tmp_path, bad_name):
    path = make_zip(tmp_path / "bad.docx", {"word/document.xml": b"<w:document/>", bad_name: b"x"})
    with pytest.raises(UnsafeInputError) as exc_info:
        inspect(path)
    assert "unsafe zip archive" in str(exc_info.value)


def test_too_many_entries_raises(tmp_path):
    entries = {f"word/part{i}.xml": b"<x/>" for i in range(4)}
    entries["word/document.xml"] = b"<w:document/>"
    path = make_zip(tmp_path / "many.docx", entries)
    with pytest.raises(UnsafeInputError) as exc_info:
        inspect(path, ConvertOptions(max_zip_entries=2))
    assert "max_zip_entries" in str(exc_info.value)


def test_uncompressed_size_limit_raises(tmp_path):
    path = make_zip(
        tmp_path / "large.docx",
        {"word/document.xml": b"<w:document>" + b"a" * 2000 + b"</w:document>"},
    )
    with pytest.raises(UnsafeInputError) as exc_info:
        inspect(path, ConvertOptions(max_uncompressed_bytes=100))
    assert "uncompressed" in str(exc_info.value)


def test_zip_bomb_compression_ratio_raises(tmp_path):
    path = make_zip(
        tmp_path / "bomb.docx",
        {"word/document.xml": b"0" * (1024 * 1024)},
    )
    with pytest.raises(UnsafeInputError) as exc_info:
        inspect(path, ConvertOptions(max_compression_ratio=10.0))
    assert "compression ratio" in str(exc_info.value)


def test_symlink_member_raises(tmp_path):
    path = tmp_path / "link.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", b"<w:document/>")
        info = zipfile.ZipInfo("evil_link")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(UnsafeInputError) as exc_info:
        inspect(path)
    assert "symlink" in str(exc_info.value)


def test_encrypted_odf_manifest_detected(tmp_path):
    manifest = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
        b'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
        b"<manifest:encryption-data/>"
        b"</manifest:file-entry></manifest:manifest>"
    )
    path = make_zip(
        tmp_path / "secret.odt",
        {
            "mimetype": b"application/vnd.oasis.opendocument.text",
            "content.xml": b"<office:document/>",
            "META-INF/manifest.xml": manifest,
        },
        stored=("mimetype",),
    )
    detected, report = inspect(path)
    assert detected.fmt == "odt"
    assert report.encrypted is True
    assert report.encryption_kind == "odf_encrypted"


def test_plain_odf_not_encrypted(tmp_path):
    path = make_zip(
        tmp_path / "plain.odt",
        {
            "mimetype": b"application/vnd.oasis.opendocument.text",
            "content.xml": b"<office:document/>",
            "META-INF/manifest.xml": b"<manifest:manifest/>",
        },
        stored=("mimetype",),
    )
    detected, report = inspect(path)
    assert detected.fmt == "odt"
    assert report.encrypted is False


def test_encrypted_pdf_detected_by_marker(tmp_path):
    path = tmp_path / "secret.pdf"
    path.write_bytes(
        b"%PDF-1.4\n1 0 obj\n<< /Filter /Standard /V 2 >>\nendobj\n"
        b"trailer\n<< /Encrypt 2 0 R >>\n%%EOF\n"
    )
    detected, report = inspect(path)
    assert detected.fmt == "pdf"
    assert report.encrypted is True
    assert report.encryption_kind == "pdf_encrypted"


def test_plain_pdf_not_encrypted(tmp_path):
    path = tmp_path / "plain.pdf"
    path.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
    detected, report = inspect(path)
    assert detected.fmt == "pdf"
    assert report.encrypted is False


def test_encrypted_ooxml_in_cfb_detected(tmp_path):
    path = tmp_path / "secret.docx"
    path.write_bytes(
        build_cfb(
            [
                ("EncryptionInfo", b"info" * 128),
                ("EncryptedPackage", b"pkg" * 128),
            ]
        )
    )
    detected, report = inspect(path)
    assert detected.fmt == "ole"
    assert "encrypted_ooxml" in detected.notes
    assert report.encrypted is True
    assert report.encryption_kind == "ooxml_encrypted"


def test_encrypted_doc_fib_flag_detected(tmp_path):
    stream = bytearray(512)
    struct.pack_into("<H", stream, 0x0A, 0x0100)
    path = tmp_path / "password.doc"
    path.write_bytes(build_cfb([("WordDocument", bytes(stream))]))
    detected, report = inspect(path)
    assert detected.fmt == "doc"
    assert report.encrypted is True
    assert report.encryption_kind == "doc_encrypted"


def test_plain_doc_not_encrypted(tmp_path):
    path = tmp_path / "plain.doc"
    path.write_bytes(build_cfb([("WordDocument", b"\x00" * 512)]))
    detected, report = inspect(path)
    assert detected.fmt == "doc"
    assert report.encrypted is False


def test_encrypted_xls_biff_filepass_detected(tmp_path):
    stream = struct.pack("<HH", 0x0809, 4) + b"\x00" * 4
    stream += struct.pack("<HH", 0x002F, 2) + b"\x00\x00"
    path = tmp_path / "password.xls"
    path.write_bytes(build_cfb([("Workbook", stream)]))
    detected, report = inspect(path)
    assert detected.fmt == "xls"
    assert report.encrypted is True
    assert report.encryption_kind == "xls_encrypted"


def test_plain_xls_not_encrypted(tmp_path):
    stream = struct.pack("<HH", 0x0809, 4) + b"\x00" * 4
    stream += struct.pack("<HH", 0x000A, 0)
    path = tmp_path / "plain.xls"
    path.write_bytes(build_cfb([("Workbook", stream)]))
    detected, report = inspect(path)
    assert detected.fmt == "xls"
    assert report.encrypted is False


def test_encrypted_ppt_marker_detected(tmp_path):
    path = tmp_path / "protected.ppt"
    path.write_bytes(
        build_cfb([("PowerPoint Document", b"junk CryptSession10Container junk")])
    )
    detected, report = inspect(path)
    assert detected.fmt == "ppt"
    assert report.encrypted is True
    assert report.encryption_kind == "ppt_encrypted"


def test_ppt_missing_document_stream_conservatively_encrypted(tmp_path):
    path = tmp_path / "odd.ppt"
    path.write_bytes(build_cfb([("OtherStream", b"data" * 100)]))
    detected, report = inspect(path)
    assert detected.fmt == "ppt"
    assert report.encrypted is True
    assert report.encryption_kind == "ppt_encrypted"


def test_plain_ppt_not_encrypted(tmp_path):
    path = tmp_path / "plain.ppt"
    path.write_bytes(build_cfb([("PowerPoint Document", b"normal presentation content")]))
    detected, report = inspect(path)
    assert detected.fmt == "ppt"
    assert report.encrypted is False


def test_corrupt_container_records_warning_without_raising(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"PK\x03\x04" + b"this is not a zip archive" * 4)
    detected, report = inspect(path)
    assert detected.container == "zip"
    assert report.encrypted is False
    assert report.warnings
    assert "zip_unreadable" in report.notes
