"""Safe ZIP reading, local-header recovery and ZIP rebuilding."""
from __future__ import annotations

import re
import stat
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import (
    DEFAULT_MAX_COMPRESSION_RATIO,
    DEFAULT_MAX_UNCOMPRESSED_BYTES,
    DEFAULT_MAX_ZIP_ENTRIES,
)

_LOCAL_SIG = b"PK\x03\x04"
_NEXT_SIGS = (b"PK\x03\x04", b"PK\x01\x02", b"PK\x05\x06", b"PK\x07\x08")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class ArchiveError(ValueError):
    """Base error for archive parsing failures."""


class ArchiveLimitError(ArchiveError):
    """Raised when archive limits or path safety checks fail."""


def _limit(limits: Any, name: str, default: Any) -> Any:
    if limits is None:
        return default
    if isinstance(limits, dict):
        value = limits.get(name, default)
    else:
        value = getattr(limits, name, default)
    return default if value is None else value


def normalize_member_name(name: str) -> Optional[str]:
    """Normalise a ZIP member name to forward slashes.

    Returns None for absolute paths, drive letters, NUL bytes or traversal
    segments. Backslashes are converted to forward slashes.
    """
    if not name or "\x00" in name:
        return None
    normalized = name.replace("\\", "/")
    if normalized.startswith("/"):
        return None
    if _DRIVE_RE.match(normalized):
        return None
    parts = []
    for segment in normalized.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            return None
        parts.append(segment)
    if not parts:
        return None
    return "/".join(parts)


def _is_symlink_info(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return bool(mode) and stat.S_ISLNK(mode)


def _check_limits_and_ratio(
    info: zipfile.ZipInfo,
    max_uncompressed: int,
    max_ratio: float,
) -> Optional[str]:
    if info.file_size > max_uncompressed:
        return f"member {info.filename!r} declared size {info.file_size} exceeds limit {max_uncompressed}"
    if info.file_size > 0:
        if info.compress_size <= 0:
            return f"member {info.filename!r} has invalid compress_size 0 for {info.file_size} bytes"
        ratio = info.file_size / info.compress_size
        if ratio > max_ratio:
            return (
                f"member {info.filename!r} compression ratio {ratio:.1f} "
                f"exceeds limit {max_ratio}"
            )
    return None


def read_zip_entries_safely(
    path: Path,
    limits: Any = None,
    *,
    notes: Optional[List[str]] = None,
) -> Dict[str, bytes]:
    """Read all regular members from a ZIP file with CRC and limit checks."""
    path = Path(path)
    max_entries = int(_limit(limits, "max_zip_entries", DEFAULT_MAX_ZIP_ENTRIES))
    max_uncompressed = int(_limit(limits, "max_uncompressed_bytes", DEFAULT_MAX_UNCOMPRESSED_BYTES))
    max_ratio = float(_limit(limits, "max_compression_ratio", DEFAULT_MAX_COMPRESSION_RATIO))

    entries: Dict[str, bytes] = {}
    total = 0
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise ArchiveLimitError(
                f"zip entry count {len(infos)} exceeds max_zip_entries {max_entries}"
            )
        for info in infos:
            if info.is_dir() or info.filename.replace("\\", "/").endswith("/"):
                continue
            if _is_symlink_info(info):
                if notes is not None:
                    notes.append(f"skipped_symlink_member:{info.filename}")
                continue
            normalized = normalize_member_name(info.filename)
            if normalized is None:
                raise ArchiveLimitError(f"unsafe member path: {info.filename!r}")
            problem = _check_limits_and_ratio(info, max_uncompressed, max_ratio)
            if problem:
                raise ArchiveLimitError(problem)
            if total + info.file_size > max_uncompressed:
                raise ArchiveLimitError(
                    f"total uncompressed size exceeds max_uncompressed_bytes {max_uncompressed}"
                )
            remaining = max_uncompressed - total
            try:
                with zf.open(info) as fp:
                    data = fp.read(remaining + 1)
            except zipfile.BadZipFile as exc:
                raise ArchiveError(f"member {info.filename!r} is corrupt: {exc}") from exc
            if len(data) > remaining:
                raise ArchiveLimitError(
                    f"total uncompressed size exceeds max_uncompressed_bytes {max_uncompressed}"
                )
            if (zlib.crc32(data) & 0xFFFFFFFF) != info.CRC:
                raise ArchiveError(f"CRC mismatch for member {info.filename!r}")
            total += len(data)
            if normalized in entries and notes is not None:
                notes.append(f"duplicate_member:{normalized}")
            entries[normalized] = data
    return entries


def _find_next_zip_signature(data: bytes, start: int) -> int:
    best = len(data)
    for sig in _NEXT_SIGS:
        idx = data.find(sig, start)
        if idx != -1 and idx < best:
            best = idx
    return best


def _decompress_bytes(comp: bytes, method: int, max_output: int) -> tuple:
    if method == 0:
        if len(comp) > max_output:
            return None, "size_limit"
        return comp, None
    if method == 8:
        obj = zlib.decompressobj(-15)
        try:
            out = obj.decompress(comp, max_output + 1)
        except zlib.error as exc:
            return None, f"deflate_error:{exc}"
        if len(out) > max_output:
            return None, "size_limit"
        if not obj.eof:
            return None, "incomplete_deflate_stream"
        return out, None
    return None, f"unsupported_method:{method}"


def scan_zip_local_headers(
    data: bytes,
    max_entries: int = 2000,
    max_uncompressed: Optional[int] = None,
    notes: Optional[List[str]] = None,
) -> Dict[str, bytes]:
    """Recover ZIP members by scanning local file headers.

    Used when the central directory is missing or damaged. Members that fail
    CRC, size, or decompression checks are skipped and recorded in ``notes``.
    """
    limit = DEFAULT_MAX_UNCOMPRESSED_BYTES if max_uncompressed is None else int(max_uncompressed)
    entries: Dict[str, bytes] = {}
    total = 0
    pos = 0
    n = len(data)
    header_count = 0

    while True:
        idx = data.find(_LOCAL_SIG, pos)
        if idx == -1 or idx + 30 > n:
            break
        pos = idx + 4
        header_count += 1
        if header_count > max_entries:
            if notes is not None:
                notes.append(f"local_header_scan_limit:{max_entries}")
            break
        try:
            (
                _sig,
                _ver,
                flags,
                method,
                _mtime,
                _mdate,
                crc,
                csize,
                usize,
                fn_len,
                ex_len,
            ) = struct.unpack_from("<IHHHHHIIIHH", data, idx)
        except struct.error:
            break
        header_end = idx + 30 + fn_len + ex_len
        if header_end > n:
            if notes is not None:
                notes.append(f"truncated_local_header_at:{idx}")
            break
        name_bytes = data[idx + 30 : idx + 30 + fn_len]
        if flags & 0x800:
            raw_name = name_bytes.decode("utf-8", errors="replace")
        else:
            try:
                raw_name = name_bytes.decode("utf-8")
            except UnicodeDecodeError:
                raw_name = name_bytes.decode("cp437", errors="replace")

        if raw_name.replace("\\", "/").endswith("/"):
            pos = header_end
            continue

        data_start = header_end
        remaining = limit - total
        if remaining <= 0:
            if notes is not None:
                notes.append(f"local_header_scan_budget_exhausted:{raw_name}")
            break

        streaming = bool(flags & 0x08) and (csize == 0 or crc == 0)
        out: Optional[bytes] = None
        reason: Optional[str] = None
        consumed = 0

        if streaming:
            if usize > remaining:
                reason = "size_limit"
            else:
                next_sig = _find_next_zip_signature(data, data_start)
                if next_sig <= data_start:
                    reason = "no_boundary_for_data_descriptor"
                else:
                    comp_range = data[data_start:next_sig]
                    if method == 8:
                        obj = zlib.decompressobj(-15)
                        try:
                            candidate = obj.decompress(comp_range, remaining + 1)
                        except zlib.error as exc:
                            candidate = None
                            reason = f"deflate_error:{exc}"
                        if candidate is not None:
                            if len(candidate) > remaining:
                                reason = "size_limit"
                            elif not obj.eof:
                                reason = "incomplete_deflate_stream"
                            else:
                                consumed = len(comp_range) - len(obj.unused_data)
                                trailing = obj.unused_data
                                expected_crc = crc
                                if expected_crc == 0:
                                    if trailing.startswith(b"PK\x07\x08") and len(trailing) >= 16:
                                        expected_crc = struct.unpack_from("<I", trailing, 4)[0]
                                    elif len(trailing) >= 4:
                                        expected_crc = struct.unpack_from("<I", trailing, 0)[0]
                                if expected_crc == 0 and candidate:
                                    reason = "missing_crc"
                                elif (zlib.crc32(candidate) & 0xFFFFFFFF) != expected_crc:
                                    reason = "crc_mismatch"
                                else:
                                    out = candidate
                    elif method == 0:
                        if usize <= 0 or data_start + usize > n:
                            reason = "invalid_stored_data_descriptor_length"
                        else:
                            candidate = data[data_start : data_start + usize]
                            expected_crc = crc
                            if expected_crc == 0:
                                trailing = data[data_start + usize : next_sig]
                                if trailing.startswith(b"PK\x07\x08") and len(trailing) >= 16:
                                    expected_crc = struct.unpack_from("<I", trailing, 4)[0]
                                elif len(trailing) >= 4:
                                    expected_crc = struct.unpack_from("<I", trailing, 0)[0]
                            if expected_crc == 0 and candidate:
                                reason = "missing_crc"
                            elif (zlib.crc32(candidate) & 0xFFFFFFFF) != expected_crc:
                                reason = "crc_mismatch"
                            else:
                                out = candidate
                                consumed = usize
                    else:
                        reason = f"unsupported_method:{method}"
        else:
            if data_start + csize > n:
                reason = "truncated_compressed_data"
            else:
                comp = data[data_start : data_start + csize]
                if usize > remaining:
                    reason = "size_limit"
                else:
                    candidate, reason = _decompress_bytes(comp, method, remaining)
                    if candidate is not None:
                        if usize and len(candidate) != usize:
                            reason = f"size_mismatch:{len(candidate)}!={usize}"
                        elif crc == 0 and candidate:
                            reason = "missing_crc"
                        elif (zlib.crc32(candidate) & 0xFFFFFFFF) != crc:
                            reason = "crc_mismatch"
                        else:
                            out = candidate
                            consumed = csize

        if out is None:
            if notes is not None:
                notes.append(f"skipped_member:{raw_name}:{reason or 'unknown'}")
            pos = max(pos, header_end)
            continue

        normalized = normalize_member_name(raw_name)
        if normalized is None:
            if notes is not None:
                notes.append(f"skipped_member:{raw_name}:unsafe_path")
            pos = max(data_start + consumed, header_end)
            continue

        if normalized in entries and notes is not None:
            notes.append(f"duplicate_member:{normalized}")
        entries[normalized] = out
        total += len(out)
        pos = max(data_start + consumed, header_end)

    return entries


def rebuild_zip(entries: Dict[str, bytes], out_path: Path) -> None:
    """Write members to a fresh ZIP using deflate (stored for special parts)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    priority = [name for name in ("mimetype", "[Content_Types].xml") if name in entries]
    ordered = priority + sorted(name for name in entries if name not in priority)
    with zipfile.ZipFile(out_path, "w") as zf:
        for name in ordered:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            if name in ("mimetype", "[Content_Types].xml"):
                info.compress_type = zipfile.ZIP_STORED
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zf.writestr(info, entries[name])
