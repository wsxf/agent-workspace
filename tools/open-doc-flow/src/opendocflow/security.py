"""Security inspection: input limits, archive abuse and encryption detection."""
from __future__ import annotations

import re
import stat
import struct
import tarfile
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .detect import CfbReader, scan_ole_stream_names
from .errors import InputTooLargeError, UnsafeInputError
from .models import ConvertOptions, DetectedFormat, SecurityReport, WarningRecord

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_PDF_NEEDLE = b"/Encrypt"
_PPT_MARKERS = (
    b"CryptSession",
    b"EncryptedSummary",
    b"EncryptedInfo",
)


def _unsafe_member_path(name: str) -> Optional[str]:
    if not name:
        return "empty member name"
    if "\x00" in name:
        return "contains NUL byte"
    if name.startswith("/") or name.startswith("\\"):
        return "absolute path"
    if _DRIVE_RE.match(name):
        return "drive-letter path"
    if "\\" in name:
        return "backslash in member name"
    normalized = name.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return "path traversal (..)"
    return None


def _check_zip(path: Path, options: ConvertOptions, warnings: List[WarningRecord], notes: List[str]) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
    except Exception as exc:
        warnings.append(
            WarningRecord(
                code="ZIP_UNREADABLE",
                stage="security",
                message=f"zip archive cannot be listed: {type(exc).__name__}: {exc}",
            )
        )
        notes.append("zip_unreadable")
        return

    violations: List[str] = []
    if len(infos) > options.max_zip_entries:
        violations.append(
            f"entry count {len(infos)} exceeds max_zip_entries {options.max_zip_entries}"
        )

    total_uncompressed = 0
    for info in infos:
        name = info.filename
        bad_path = _unsafe_member_path(name)
        if bad_path:
            violations.append(f"member {name!r}: {bad_path}")
        mode = (info.external_attr >> 16) & 0xFFFF
        if mode and stat.S_ISLNK(mode):
            violations.append(f"member {name!r}: symlink entry is not allowed")
        total_uncompressed += int(info.file_size)
        if info.file_size > 0:
            if info.compress_size <= 0:
                ratio_text = "inf"
                ratio_exceeded = True
            else:
                ratio = info.file_size / info.compress_size
                ratio_text = f"{ratio:.1f}"
                ratio_exceeded = ratio > options.max_compression_ratio
            if ratio_exceeded:
                violations.append(
                    f"member {name!r}: compression ratio {ratio_text} exceeds "
                    f"max_compression_ratio {options.max_compression_ratio}"
                )

    if total_uncompressed > options.max_uncompressed_bytes:
        violations.append(
            f"total uncompressed size {total_uncompressed} exceeds "
            f"max_uncompressed_bytes {options.max_uncompressed_bytes}"
        )

    if violations:
        raise UnsafeInputError(
            "unsafe zip archive: " + "; ".join(violations),
            details={"violations": violations},
        )


def _check_tar(path: Path, options: ConvertOptions, warnings: List[WarningRecord], notes: List[str]) -> None:
    try:
        with tarfile.open(path) as tf:
            members = tf.getmembers()
    except Exception as exc:
        warnings.append(
            WarningRecord(
                code="TAR_UNREADABLE",
                stage="security",
                message=f"tar archive cannot be listed: {type(exc).__name__}: {exc}",
            )
        )
        notes.append("tar_unreadable")
        return

    violations: List[str] = []
    if len(members) > options.max_zip_entries:
        violations.append(
            f"entry count {len(members)} exceeds max_zip_entries {options.max_zip_entries}"
        )
    total = 0
    for member in members:
        bad_path = _unsafe_member_path(member.name)
        if bad_path:
            violations.append(f"member {member.name!r}: {bad_path}")
        if member.issym() or member.islnk():
            violations.append(f"member {member.name!r}: link entry is not allowed")
        if member.ischr() or member.isblk() or member.isfifo():
            violations.append(f"member {member.name!r}: special device entry is not allowed")
        total += int(member.size)
    if total > options.max_uncompressed_bytes:
        violations.append(
            f"total uncompressed size {total} exceeds max_uncompressed_bytes {options.max_uncompressed_bytes}"
        )
    if violations:
        raise UnsafeInputError(
            "unsafe tar archive: " + "; ".join(violations),
            details={"violations": violations},
        )


def _find_name(names: List[str], target: str) -> Optional[str]:
    lower = target.lower()
    for name in names:
        if name.lower() == lower:
            return name
    return None


def _has_biff_filepass(data: bytes) -> bool:
    pos = 0
    n = len(data)
    guard = 0
    while pos + 4 <= n and guard < 200000:
        rec_id, rec_len = struct.unpack_from("<HH", data, pos)
        if rec_id == 0x002F:  # BIFF FILEPASS
            return True
        if rec_id == 0x000A:  # EOF after workbook globals
            break
        pos += 4 + rec_len
        guard += 1
    return False


def _contains_ppt_markers(data: bytes) -> bool:
    lowered = data.lower()
    for marker in _PPT_MARKERS:
        if marker.lower() in lowered:
            return True
        if marker.decode("ascii").encode("utf-16-le").lower() in lowered:
            return True
    return False


def _inspect_ole(
    path: Path,
    detected: DetectedFormat,
    warnings: List[WarningRecord],
    notes: List[str],
) -> Tuple[bool, Optional[str]]:
    cfb: Optional[CfbReader] = None
    names: List[str] = []
    try:
        cfb = CfbReader(path)
        names = cfb.stream_names()
    except Exception as exc:
        warnings.append(
            WarningRecord(
                code="OLE_UNREADABLE",
                stage="security",
                message=f"cannot parse OLE directory: {type(exc).__name__}: {exc}",
            )
        )
        notes.append("ole_directory_unreadable")
        names = scan_ole_stream_names(path)

    try:
        lower = {n.lower() for n in names}
        if "encryptedpackage" in lower or "encryptioninfo" in lower:
            notes.append("encrypted_ooxml")
            return True, "ooxml_encrypted"

        fmt = detected.fmt
        if fmt in ("doc", "xls", "ppt"):
            pass
        elif "encrypted_ooxml" in detected.notes:
            notes.append("encrypted_ooxml_from_detection")
            return True, "ooxml_encrypted"

        if fmt == "doc":
            stream_name = _find_name(names, "WordDocument")
            if stream_name is None:
                warnings.append(
                    WarningRecord(
                        code="OLE_STREAM_MISSING",
                        stage="security",
                        message="WordDocument stream not found in OLE container",
                    )
                )
                return False, None
            if cfb is None:
                notes.append("word_encryption_not_checked")
                return False, None
            try:
                head = cfb.read_stream(stream_name, max_bytes=64)
            except Exception as exc:
                warnings.append(
                    WarningRecord(
                        code="OLE_STREAM_UNREADABLE",
                        stage="security",
                        message=f"cannot read WordDocument stream: {type(exc).__name__}: {exc}",
                    )
                )
                return False, None
            if len(head) >= 0x0C:
                flags = struct.unpack_from("<H", head, 0x0A)[0]
                if flags & 0x0100:
                    notes.append("word_fib_fEncrypted")
                    return True, "doc_encrypted"
            else:
                notes.append("word_fib_truncated")
            return False, None

        if fmt == "xls":
            stream_name = _find_name(names, "Workbook") or _find_name(names, "Book")
            if stream_name is None:
                warnings.append(
                    WarningRecord(
                        code="OLE_STREAM_MISSING",
                        stage="security",
                        message="Workbook/Book stream not found in OLE container",
                    )
                )
                return False, None
            if cfb is None:
                notes.append("xls_encryption_not_checked")
                return False, None
            try:
                data = cfb.read_stream(stream_name, max_bytes=16 * 1024 * 1024)
            except Exception as exc:
                warnings.append(
                    WarningRecord(
                        code="OLE_STREAM_UNREADABLE",
                        stage="security",
                        message=f"cannot read Workbook stream: {type(exc).__name__}: {exc}",
                    )
                )
                return False, None
            if _has_biff_filepass(data):
                notes.append("biff_filepass_record")
                return True, "xls_encrypted"
            return False, None

        if fmt == "ppt":
            if "encryptedsummary" in lower or any("cryptsession" in n for n in lower):
                return True, "ppt_encrypted"
            stream_name = _find_name(names, "PowerPoint Document")
            if stream_name is None:
                notes.append("ppt_document_stream_missing;conservative_encrypted")
                return True, "ppt_encrypted"
            if cfb is None:
                notes.append("ppt_encryption_not_checked")
                return False, None
            try:
                data = cfb.read_stream(stream_name, max_bytes=32 * 1024 * 1024)
            except Exception as exc:
                warnings.append(
                    WarningRecord(
                        code="OLE_STREAM_UNREADABLE",
                        stage="security",
                        message=f"cannot read PowerPoint Document stream: {type(exc).__name__}: {exc}",
                    )
                )
                return False, None
            if _contains_ppt_markers(data):
                notes.append("ppt_encryption_marker")
                return True, "ppt_encrypted"
            return False, None
    finally:
        if cfb is not None:
            cfb.close()
    return False, None


def _inspect_odf(
    path: Path,
    warnings: List[WarningRecord],
    notes: List[str],
) -> Tuple[bool, Optional[str]]:
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            manifest_name = None
            for name in names:
                if name.replace("\\", "/").lower() == "meta-inf/manifest.xml":
                    manifest_name = name
                    break
            if manifest_name is None:
                notes.append("odf_manifest_missing")
                return False, None
            with zf.open(manifest_name) as fp:
                data = fp.read(2 * 1024 * 1024)
            if b"encryption-data" in data:
                notes.append("odf_manifest_encryption_data")
                return True, "odf_encrypted"
    except Exception as exc:
        warnings.append(
            WarningRecord(
                code="ODF_UNREADABLE",
                stage="security",
                message=f"cannot inspect ODF manifest: {type(exc).__name__}: {exc}",
            )
        )
        notes.append("odf_unreadable")
    return False, None


def _chunked_search(path: Path, needle: bytes, chunk_size: int = 1024 * 1024) -> bool:
    overlap = max(len(needle) - 1, 0)
    try:
        with path.open("rb") as fp:
            tail = b""
            while True:
                chunk = fp.read(chunk_size)
                if not chunk:
                    return False
                window = tail + chunk
                if needle in window:
                    return True
                tail = window[-overlap:] if overlap else b""
    except OSError:
        return False


def _inspect_pdf(path: Path, notes: List[str]) -> Tuple[bool, Optional[str]]:
    if _chunked_search(path, _PDF_NEEDLE):
        notes.append("pdf_encrypt_marker")
        return True, "pdf_encrypted"
    try:
        from pypdf import PdfReader  # type: ignore

        try:
            reader = PdfReader(str(path))
            if bool(reader.is_encrypted):
                notes.append("pdf_pypdf_encrypted")
                return True, "pdf_encrypted"
        except Exception as exc:
            notes.append(f"pypdf_encryption_check_failed:{type(exc).__name__}")
    except ImportError:
        pass
    return False, None


def inspect_input(path: Path, detected: DetectedFormat, options: ConvertOptions) -> SecurityReport:
    """Inspect an input for size limits, archive abuse and encryption."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    if size > options.max_input_bytes:
        raise InputTooLargeError(
            f"input size {size} bytes exceeds max_input_bytes {options.max_input_bytes}",
            details={"size": size, "max_input_bytes": options.max_input_bytes},
        )

    warnings: List[WarningRecord] = []
    notes: List[str] = []

    if detected.container == "zip":
        _check_zip(path, options, warnings, notes)
    elif detected.container == "tar":
        _check_tar(path, options, warnings, notes)

    encrypted = False
    encryption_kind: Optional[str] = None

    if detected.container == "ole" or detected.fmt in ("doc", "xls", "ppt", "ole"):
        encrypted, encryption_kind = _inspect_ole(path, detected, warnings, notes)
    elif detected.fmt in ("odt", "ods", "odp"):
        encrypted, encryption_kind = _inspect_odf(path, warnings, notes)
    elif detected.fmt == "pdf":
        encrypted, encryption_kind = _inspect_pdf(path, notes)

    return SecurityReport(
        encrypted=encrypted,
        encryption_kind=encryption_kind,
        warnings=warnings,
        notes=notes,
    )
