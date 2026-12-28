"""Unit tests for opendocflow.detect."""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from opendocflow.detect import detect_format
from opendocflow.errors import InputNotFoundError


def build_cfb(streams):
    """Build a minimal v3 CFB file with the given (name, bytes) streams."""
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
    fat[0] = 0xFFFFFFFD  # FAT sector
    fat[1] = 0xFFFFFFFE  # directory chain end
    for _name, _data, sids in stream_layout:
        for i, sid in enumerate(sids):
            fat[sid] = sids[i + 1] if i + 1 < len(sids) else 0xFFFFFFFE

    header = bytearray(512)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HH", header, 0x18, 0x3E, 3)  # minor, major
    struct.pack_into("<H", header, 0x1C, 0xFFFE)
    struct.pack_into("<HH", header, 0x1E, 9, 6)
    struct.pack_into("<I", header, 0x2C, 1)  # num FAT sectors
    struct.pack_into("<I", header, 0x30, 1)  # first directory sector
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

    write_entry(
        0,
        "Root Entry",
        5,
        0xFFFFFFFE,
        0,
        child=1 if stream_layout else 0xFFFFFFFF,
    )
    for i, (name, data, sids) in enumerate(stream_layout):
        idx = 1 + i
        right = idx + 1 if i + 1 < len(stream_layout) else 0xFFFFFFFF
        write_entry(idx, name, 2, sids[0], len(data), right=right)

    body = bytearray()
    body += struct.pack("<128I", *fat)
    body += dir_sec
    for _name, data, sids in stream_layout:
        pad_len = len(sids) * sector_size - len(data)
        body += data + b"\x00" * pad_len
    return bytes(header) + bytes(body)


def make_zip(path: Path, entries, stored=()):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            compress = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
            zf.writestr(name, data, compress_type=compress)
    return path


def test_missing_file_raises_input_not_found(tmp_path):
    with pytest.raises(InputNotFoundError):
        detect_format(tmp_path / "nope.pdf")


@pytest.mark.parametrize(
    "data, expected_fmt, expected_family, expected_mime",
    [
        (b"%PDF-1.7\n%test\n", "pdf", "pdf", "application/pdf"),
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, "png", "image", "image/png"),
        (b"\xff\xd8\xff\xe0" + b"\x00" * 16, "jpg", "image", "image/jpeg"),
        (b"GIF89a" + b"\x00" * 16, "gif", "image", "image/gif"),
        (b"BM" + b"\x00" * 30, "bmp", "image", "image/bmp"),
        (b"II*\x00" + b"\x00" * 16, "tif", "image", "image/tiff"),
        (b"MM\x00*" + b"\x00" * 16, "tif", "image", "image/tiff"),
        (b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16, "webp", "image", "image/webp"),
        (b"{\\rtf1\\ansi Hello}", "rtf", "word", "application/rtf"),
    ],
)
def test_magic_formats(tmp_path, data, expected_fmt, expected_family, expected_mime):
    path = tmp_path / "sample.bin"
    path.write_bytes(data)
    detected = detect_format(path)
    assert detected.fmt == expected_fmt
    assert detected.family == expected_family
    assert detected.mime == expected_mime
    assert detected.confidence >= 0.9
    assert detected.container == "raw"


def test_magic_overrides_wrong_extension(tmp_path):
    path = tmp_path / "note.txt"
    path.write_bytes(b"%PDF-1.4\nhello")
    detected = detect_format(path)
    assert detected.fmt == "pdf"
    assert detected.family == "pdf"
    assert detected.extension_hint == "txt"
    assert any("extension_mismatch" in note for note in detected.notes)


def test_html_sniffed_from_txt_extension(tmp_path):
    path = tmp_path / "page.txt"
    path.write_text("<!DOCTYPE html><html><body>hi</body></html>", encoding="utf-8")
    detected = detect_format(path)
    assert detected.fmt == "html"
    assert detected.family == "html"
    assert detected.mime == "text/html"


def test_html_sniffed_from_html_tag(tmp_path):
    path = tmp_path / "page.dat"
    path.write_text("<html><body>x</body></html>", encoding="utf-8")
    detected = detect_format(path)
    assert detected.fmt == "html"


@pytest.mark.parametrize(
    "filename, expected_fmt, expected_family, expected_mime",
    [
        ("readme.md", "md", "markdown", "text/markdown"),
        ("readme.markdown", "md", "markdown", "text/markdown"),
        ("data.csv", "csv", "csv", "text/csv"),
        ("data.tsv", "tsv", "csv", "text/tab-separated-values"),
        ("plain.txt", "txt", "text", "text/plain"),
    ],
)
def test_text_formats_by_extension(tmp_path, filename, expected_fmt, expected_family, expected_mime):
    path = tmp_path / filename
    path.write_text("just some plain text\nline two\n", encoding="utf-8")
    detected = detect_format(path)
    assert detected.fmt == expected_fmt
    assert detected.family == expected_family
    assert detected.mime == expected_mime
    assert detected.confidence >= 0.8


@pytest.mark.parametrize(
    "member, expected_fmt, expected_family",
    [
        ("word/document.xml", "docx", "word"),
        ("xl/workbook.xml", "xlsx", "excel"),
        ("ppt/presentation.xml", "pptx", "slides"),
    ],
)
def test_zip_ooxml_detection(tmp_path, member, expected_fmt, expected_family):
    path = make_zip(tmp_path / "sample.bin", {member: b"<x/>"})
    detected = detect_format(path)
    assert detected.fmt == expected_fmt
    assert detected.family == expected_family
    assert detected.container == "zip"
    assert detected.confidence >= 0.9
    assert detected.mime is not None


@pytest.mark.parametrize(
    "mimetype, expected_fmt, expected_family",
    [
        ("application/vnd.oasis.opendocument.text", "odt", "word"),
        ("application/vnd.oasis.opendocument.spreadsheet", "ods", "excel"),
        ("application/vnd.oasis.opendocument.presentation", "odp", "slides"),
    ],
)
def test_zip_odf_detection(tmp_path, mimetype, expected_fmt, expected_family):
    path = make_zip(
        tmp_path / "doc.bin",
        {"mimetype": mimetype.encode("ascii"), "content.xml": b"<office:document/>"},
        stored=("mimetype",),
    )
    detected = detect_format(path)
    assert detected.fmt == expected_fmt
    assert detected.family == expected_family
    assert detected.container == "zip"
    assert detected.confidence >= 0.9


def test_damaged_zip_falls_back_to_extension(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"PK\x03\x04" + b"\x00" * 100)
    detected = detect_format(path)
    assert detected.fmt == "docx"
    assert detected.container == "zip"
    assert detected.confidence < 0.5
    assert any("zip_unreadable" in note for note in detected.notes)


def test_unknown_binary_returns_unknown_with_zero_confidence(tmp_path):
    path = tmp_path / "mystery.bin"
    path.write_bytes(b"\x00\x01\x02\x03\x04\x05" * 20)
    detected = detect_format(path)
    assert detected.fmt == "unknown"
    assert detected.family == "unknown"
    assert detected.confidence == 0.0
    assert detected.extension_hint == "bin"


@pytest.mark.parametrize(
    "stream_name, expected_fmt, expected_family",
    [
        ("WordDocument", "doc", "word"),
        ("Workbook", "xls", "excel"),
        ("Book", "xls", "excel"),
        ("PowerPoint Document", "ppt", "slides"),
    ],
)
def test_ole_detection(tmp_path, stream_name, expected_fmt, expected_family):
    path = tmp_path / "legacy.bin"
    path.write_bytes(build_cfb([(stream_name, b"\x00" * 512)]))
    detected = detect_format(path)
    assert detected.fmt == expected_fmt
    assert detected.family == expected_family
    assert detected.container == "ole"
    assert detected.confidence >= 0.9


def test_ole_encrypted_ooxml_detection(tmp_path):
    path = tmp_path / "secret.docx"
    path.write_bytes(
        build_cfb(
            [
                ("EncryptedPackage", b"x" * 512),
                ("EncryptionInfo", b"y" * 512),
            ]
        )
    )
    detected = detect_format(path)
    assert detected.fmt == "ole"
    assert detected.container == "ole"
    assert "encrypted_ooxml" in detected.notes


def test_ole_unknown_streams(tmp_path):
    path = tmp_path / "unknown.ole"
    path.write_bytes(build_cfb([("SomethingElse", b"z" * 512)]))
    detected = detect_format(path)
    assert detected.fmt == "ole"
    assert detected.family == "ole"
    assert detected.confidence < 0.9
    assert any("unrecognized" in note for note in detected.notes)


def test_text_without_known_extension_is_low_confidence_text(tmp_path):
    path = tmp_path / "notes.log"
    path.write_text("plain log line\n", encoding="utf-8")
    detected = detect_format(path)
    assert detected.fmt == "txt"
    assert detected.family == "text"
    assert detected.confidence < 0.5
