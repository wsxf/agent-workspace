"""Format detection based on magic numbers and container contents.

Detection never trusts the file extension alone: it inspects the header
bytes, ZIP/ODF members and a minimal OLE(CFB) directory parser, then falls
back to the extension only for damaged containers or plain text formats.
"""
from __future__ import annotations

import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .errors import InputNotFoundError
from .models import DetectedFormat

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_LOCAL_SIG = b"PK\x03\x04"
ZIP_EOCD_SIG = b"PK\x05\x06"
ZIP_DESCRIPTOR_SIG = b"PK\x07\x08"

_HEAD_BYTES = 65536

# canonical fmt -> (family, mime)
_FMT_INFO: Dict[str, Tuple[str, Optional[str]]] = {
    "docx": ("word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "doc": ("word", "application/msword"),
    "odt": ("word", "application/vnd.oasis.opendocument.text"),
    "rtf": ("word", "application/rtf"),
    "xlsx": ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "xls": ("excel", "application/vnd.ms-excel"),
    "ods": ("excel", "application/vnd.oasis.opendocument.spreadsheet"),
    "pptx": ("slides", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "ppt": ("slides", "application/vnd.ms-powerpoint"),
    "odp": ("slides", "application/vnd.oasis.opendocument.presentation"),
    "jpg": ("image", "image/jpeg"),
    "png": ("image", "image/png"),
    "gif": ("image", "image/gif"),
    "bmp": ("image", "image/bmp"),
    "tif": ("image", "image/tiff"),
    "webp": ("image", "image/webp"),
    "pdf": ("pdf", "application/pdf"),
    "txt": ("text", "text/plain"),
    "md": ("markdown", "text/markdown"),
    "html": ("html", "text/html"),
    "csv": ("csv", "text/csv"),
    "tsv": ("csv", "text/tab-separated-values"),
    "ole": ("ole", None),
}

# Non-canonical extensions mapped to canonical fmt.
_EXT_ALIAS = {
    "jpeg": "jpg",
    "tif": "tif",
    "tiff": "tif",
    "markdown": "md",
    "htm": "html",
    "book": "xls",
}

_ZIP_DOC_EXTS = {"docx", "xlsx", "pptx", "odt", "ods", "odp"}
_TEXT_EXTS = {"txt", "md", "markdown", "csv", "tsv", "html", "htm"}

_ALLOWED_EXTS_FOR_FMT: Dict[str, set] = {
    "jpg": {"jpg", "jpeg"},
    "tif": {"tif", "tiff"},
    "md": {"md", "markdown"},
    "html": {"html", "htm"},
}


def _ext_matches(fmt: str, ext: str) -> bool:
    allowed = _ALLOWED_EXTS_FOR_FMT.get(fmt)
    if allowed is not None:
        return ext in allowed
    return ext == fmt


def _make_detected(
    fmt: str,
    container: str,
    confidence: float,
    ext: Optional[str],
    notes: List[str],
) -> DetectedFormat:
    family, mime = _FMT_INFO.get(fmt, ("unknown", None))
    all_notes = list(notes)
    if ext and fmt != "unknown" and not _ext_matches(fmt, ext):
        all_notes.append(f"extension_mismatch:{ext}->{fmt}")
    return DetectedFormat(
        fmt=fmt,
        family=family,
        container=container,
        mime=mime,
        confidence=round(float(confidence), 2),
        extension_hint=ext,
        notes=all_notes,
    )


def _unknown(container: str, ext: Optional[str], confidence: float = 0.0, notes: Optional[List[str]] = None) -> DetectedFormat:
    return DetectedFormat(
        fmt="unknown",
        family="unknown",
        container=container,
        mime=None,
        confidence=round(float(confidence), 2),
        extension_hint=ext,
        notes=list(notes or []),
    )


# ---------------------------------------------------------------------------
# Minimal OLE / CFB reader
# ---------------------------------------------------------------------------

ENDOFCHAIN = 0xFFFFFFFE
FREESECT = 0xFFFFFFFF
FATSECT = 0xFFFFFFFD
DIFSECT = 0xFFFFFFFC

_KNOWN_OLE_STREAMS = (
    "EncryptedPackage",
    "EncryptionInfo",
    "WordDocument",
    "Workbook",
    "Book",
    "PowerPoint Document",
)


class CfbError(ValueError):
    """Raised when an OLE(CFB) container cannot be parsed."""


@dataclass
class CfbEntry:
    name: str
    obj_type: int
    start_sector: int
    size: int
    index: int


class CfbReader:
    """Minimal MS-CFB reader supporting FAT and mini-FAT streams."""

    def __init__(self, source: object) -> None:
        self._close_fp = False
        if isinstance(source, (bytes, bytearray)):
            self._data: Optional[bytes] = bytes(source)
            self._fp = None
        else:
            self._fp = open(str(source), "rb")
            self._close_fp = True
            self._data = None
        self.sector_size = 512
        self.mini_sector_size = 64
        self.major_version = 3
        self.mini_cutoff = 4096
        self.fat: List[int] = []
        self.mini_fat: List[int] = []
        self.mini_stream = b""
        self.entries: List[CfbEntry] = []
        try:
            self._parse()
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._fp is not None and self._close_fp:
            try:
                self._fp.close()
            except OSError:
                pass
        self._fp = None

    def __enter__(self) -> "CfbReader":
        return self

    def __exit__(self, *exc: object) -> bool:
        self.close()
        return False

    def _read_at(self, offset: int, size: int) -> bytes:
        if size <= 0 or offset < 0:
            return b""
        if self._data is not None:
            return self._data[offset : offset + size]
        assert self._fp is not None
        self._fp.seek(offset)
        return self._fp.read(size)

    def _sector_bytes(self, sid: int) -> bytes:
        offset = (sid + 1) * self.sector_size
        return self._read_at(offset, self.sector_size)

    def _parse(self) -> None:
        header = self._read_at(0, 512)
        if len(header) < 512 or header[:8] != OLE_SIGNATURE:
            raise CfbError("not a CFB/OLE container")
        self.major_version = struct.unpack_from("<H", header, 0x1A)[0]
        sector_shift = struct.unpack_from("<H", header, 0x1E)[0]
        mini_shift = struct.unpack_from("<H", header, 0x20)[0]
        if sector_shift not in (9, 12):
            raise CfbError(f"unsupported sector shift: {sector_shift}")
        self.sector_size = 1 << sector_shift
        self.mini_sector_size = (1 << mini_shift) if 1 <= mini_shift <= 12 else 64
        num_fat_sectors = struct.unpack_from("<I", header, 0x2C)[0]
        first_dir_sector = struct.unpack_from("<I", header, 0x30)[0]
        self.mini_cutoff = struct.unpack_from("<I", header, 0x38)[0] or 4096
        first_mini_fat_sector = struct.unpack_from("<I", header, 0x3C)[0]
        first_difat_sector = struct.unpack_from("<I", header, 0x44)[0]
        num_difat_sectors = struct.unpack_from("<I", header, 0x48)[0]

        difat: List[int] = list(struct.unpack_from("<109I", header, 0x4C))
        seen: set = set()
        sid = first_difat_sector
        loops = 0
        max_difat = min(int(num_difat_sectors), 1024)
        while sid not in (ENDOFCHAIN, FREESECT, FATSECT, DIFSECT) and loops <= max_difat and sid not in seen:
            if sid >= 0x7FFFFFFF:
                break
            seen.add(sid)
            loops += 1
            sec = self._sector_bytes(sid)
            if len(sec) < self.sector_size:
                break
            vals = struct.unpack_from("<%dI" % (self.sector_size // 4), sec, 0)
            difat.extend(vals[:-1])
            sid = vals[-1]

        fat_sids = [s for s in difat if s not in (FREESECT, ENDOFCHAIN, FATSECT, DIFSECT)]
        if num_fat_sectors > 0:
            fat_sids = fat_sids[: int(num_fat_sectors)]

        fat: List[int] = []
        for fsid in fat_sids[:4096]:
            sec = self._sector_bytes(fsid)
            if len(sec) < self.sector_size:
                continue
            fat.extend(struct.unpack_from("<%dI" % (self.sector_size // 4), sec, 0))
        self.fat = fat

        dir_sectors = self._chain_sectors(first_dir_sector, self.fat)
        dir_data = b"".join(self._sector_bytes(s) for s in dir_sectors)
        entries: List[CfbEntry] = []
        for idx in range(0, len(dir_data), 128):
            chunk = dir_data[idx : idx + 128]
            if len(chunk) < 128:
                break
            obj_type = chunk[0x42]
            name_len = struct.unpack_from("<H", chunk, 0x40)[0]
            if obj_type == 0 or name_len < 2 or name_len > 64:
                name = ""
            else:
                name = chunk[: name_len - 2].decode("utf-16-le", errors="replace")
            start_sector = struct.unpack_from("<I", chunk, 0x74)[0]
            size = struct.unpack_from("<Q", chunk, 0x78)[0]
            if self.major_version == 3:
                size &= 0xFFFFFFFF
            entries.append(
                CfbEntry(
                    name=name,
                    obj_type=obj_type,
                    start_sector=start_sector,
                    size=size,
                    index=idx // 128,
                )
            )
        self.entries = entries

        # Mini stream + mini FAT (best-effort; corrupt parts are tolerated).
        root = next((e for e in entries if e.obj_type == 5), None)
        if root and root.start_sector not in (ENDOFCHAIN, FREESECT) and root.size > 0:
            try:
                sectors = self._chain_sectors(root.start_sector, self.fat)
                self.mini_stream = b"".join(self._sector_bytes(s) for s in sectors)[: root.size]
            except CfbError:
                self.mini_stream = b""
        if first_mini_fat_sector not in (ENDOFCHAIN, FREESECT):
            try:
                mf_sectors = self._chain_sectors(first_mini_fat_sector, self.fat)
                mini_fat: List[int] = []
                for s in mf_sectors:
                    sec = self._sector_bytes(s)
                    if len(sec) >= self.sector_size:
                        mini_fat.extend(struct.unpack_from("<%dI" % (self.sector_size // 4), sec, 0))
                self.mini_fat = mini_fat
            except CfbError:
                self.mini_fat = []

    def _chain_sectors(self, start: int, fat: List[int], max_steps: Optional[int] = None) -> List[int]:
        if start in (ENDOFCHAIN, FREESECT, FATSECT, DIFSECT):
            return []
        result: List[int] = []
        seen: set = set()
        sid = start
        limit = max_steps if max_steps is not None else len(fat) + 16
        while sid not in (ENDOFCHAIN, FREESECT, FATSECT, DIFSECT):
            if sid < 0 or sid >= len(fat):
                raise CfbError(f"FAT chain points outside table: {sid}")
            if sid in seen:
                raise CfbError("FAT chain loop detected")
            if len(result) >= limit:
                raise CfbError("FAT chain too long")
            seen.add(sid)
            result.append(sid)
            sid = fat[sid]
        return result

    def stream_names(self) -> List[str]:
        return [e.name for e in self.entries if e.obj_type == 2 and e.name]

    def has_stream(self, name: str) -> bool:
        lower = name.lower()
        return any(e.obj_type == 2 and e.name.lower() == lower for e in self.entries)

    def _find_entry(self, name: str) -> Optional[CfbEntry]:
        lower = name.lower()
        for e in self.entries:
            if e.obj_type == 2 and e.name.lower() == lower:
                return e
        return None

    def read_stream(self, name: str, max_bytes: Optional[int] = None) -> bytes:
        entry = self._find_entry(name)
        if entry is None:
            raise KeyError(name)
        size = entry.size
        if max_bytes is not None:
            size = min(size, max_bytes)
        if size <= 0:
            return b""
        use_mini = entry.size < self.mini_cutoff and bool(self.mini_fat) and bool(self.mini_stream)
        if use_mini:
            sectors = self._chain_sectors(entry.start_sector, self.mini_fat)
            chunks: List[bytes] = []
            remaining = size
            for sid in sectors:
                off = sid * self.mini_sector_size
                if off < 0 or off >= len(self.mini_stream):
                    break
                chunk = self.mini_stream[off : off + self.mini_sector_size]
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
                if remaining <= 0:
                    break
            return b"".join(chunks)[:size]
        sectors = self._chain_sectors(entry.start_sector, self.fat)
        chunks = []
        remaining = size
        for sid in sectors:
            chunk = self._sector_bytes(sid)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
            if remaining <= 0:
                break
        return b"".join(chunks)[:size]


def scan_ole_stream_names(path: Path) -> List[str]:
    """Byte-scan an OLE file for known UTF-16LE/ASCII stream names.

    Used as a fallback when the CFB directory is unreadable. Only reads the
    head and tail of large files to avoid loading whole inputs.
    """
    try:
        size = Path(path).stat().st_size
        with Path(path).open("rb") as fp:
            if size <= 8 * 1024 * 1024:
                blob = fp.read()
            else:
                chunk_size = 4 * 1024 * 1024
                head = fp.read(chunk_size)
                fp.seek(max(0, size - chunk_size))
                tail = fp.read(chunk_size)
                blob = head + tail
    except OSError:
        return []
    lowered = blob.lower()
    found: List[str] = []
    for name in _KNOWN_OLE_STREAMS:
        if name.encode("utf-16-le").lower() in lowered or name.encode("ascii").lower() in lowered:
            found.append(name)
    return found


# ---------------------------------------------------------------------------
# ZIP / OOXML / ODF detection
# ---------------------------------------------------------------------------


def _detect_zip(path: Path, ext: Optional[str]) -> DetectedFormat:
    try:
        with zipfile.ZipFile(path) as zf:
            names_raw = zf.namelist()
            name_map: Dict[str, str] = {}
            for raw in names_raw:
                key = raw.replace("\\", "/").lstrip("./").lower()
                name_map[key] = raw
            if "word/document.xml" in name_map:
                return _make_detected("docx", "zip", 0.98, ext, ["zip:ooxml_word"])
            if "xl/workbook.xml" in name_map:
                return _make_detected("xlsx", "zip", 0.98, ext, ["zip:ooxml_excel"])
            if "ppt/presentation.xml" in name_map:
                return _make_detected("pptx", "zip", 0.98, ext, ["zip:ooxml_slides"])
            if "mimetype" in name_map:
                with zf.open(name_map["mimetype"]) as fp:
                    mime = fp.read(200).decode("ascii", "ignore").strip()
                if mime.startswith("application/vnd.oasis.opendocument."):
                    kind = mime.rsplit(".", 1)[-1]
                    fmt = {"text": "odt", "spreadsheet": "ods", "presentation": "odp"}.get(kind)
                    if fmt:
                        return _make_detected(fmt, "zip", 0.98, ext, ["zip:odf"])
    except Exception as exc:  # damaged zip must not raise during detection
        if ext in _ZIP_DOC_EXTS:
            return _make_detected(
                ext,
                "zip",
                0.25,
                ext,
                [f"zip_unreadable:{type(exc).__name__}", "zip;extension_fallback"],
            )
        return _unknown("zip", ext, 0.0, [f"zip_unreadable:{type(exc).__name__}"])

    if ext in _ZIP_DOC_EXTS:
        return _make_detected(ext, "zip", 0.35, ext, ["zip_members_unrecognized", "extension_fallback"])
    return _unknown("zip", ext, 0.0, ["zip_members_unrecognized"])


# ---------------------------------------------------------------------------
# OLE detection
# ---------------------------------------------------------------------------


def _detect_ole(path: Path, ext: Optional[str]) -> DetectedFormat:
    notes: List[str] = []
    names: List[str] = []
    try:
        with CfbReader(path) as cfb:
            names = cfb.stream_names()
    except Exception as exc:
        names = scan_ole_stream_names(path)
        notes.append(f"ole_directory_unreadable:{type(exc).__name__}")
    lower = {n.lower() for n in names}
    if "encryptedpackage" in lower or "encryptioninfo" in lower:
        return _make_detected("ole", "ole", 0.9, ext, notes + ["encrypted_ooxml"])
    if "worddocument" in lower:
        return _make_detected("doc", "ole", 0.96, ext, notes)
    if "workbook" in lower or "book" in lower:
        return _make_detected("xls", "ole", 0.96, ext, notes)
    if "powerpoint document" in lower:
        return _make_detected("ppt", "ole", 0.96, ext, notes)
    if ext in ("doc", "xls", "ppt"):
        return _make_detected(
            ext, "ole", 0.4, ext, notes + ["ole_streams_unrecognized", "extension_fallback"]
        )
    return _make_detected("ole", "ole", 0.5, ext, notes + ["ole_streams_unrecognized"])


# ---------------------------------------------------------------------------
# Text sniffing
# ---------------------------------------------------------------------------


def _decode_text_head(head: bytes) -> Optional[str]:
    if not head:
        return ""
    if head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff"):
        try:
            return head.decode("utf-16", errors="ignore")
        except Exception:
            return None
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:]
    if b"\x00" in head:
        return None
    ctrl = sum(1 for b in head if b < 0x09 or 0x0E <= b < 0x20)
    if ctrl and ctrl / max(1, len(head)) > 0.05:
        return None
    try:
        return head.decode("utf-8")
    except UnicodeDecodeError:
        for cut in (1, 2, 3):
            if len(head) > cut:
                try:
                    return head[:-cut].decode("utf-8")
                except UnicodeDecodeError:
                    pass
        try:
            return head.decode("latin-1")
        except Exception:
            return None


def _sniff_html(text: str) -> bool:
    lower = text[:4096].lower()
    stripped = lower.lstrip()
    if stripped.startswith("<!doctype html"):
        return True
    return re.search(r"<html[\s>]", lower) is not None


def _detect_text(path: Path, head: bytes, ext: Optional[str]) -> DetectedFormat:
    text = _decode_text_head(head)
    if text is None:
        return _unknown("unknown", ext, 0.0, ["binary_content_without_magic"])
    if _sniff_html(text):
        return _make_detected("html", "raw", 0.9, ext, ["sniff:html"])
    if ext in ("md", "markdown"):
        return _make_detected("md", "raw", 0.85, ext, ["extension:text"])
    if ext == "csv":
        return _make_detected("csv", "raw", 0.8, ext, ["extension:text"])
    if ext == "tsv":
        return _make_detected("tsv", "raw", 0.8, ext, ["extension:text"])
    if ext in ("html", "htm"):
        return _make_detected("html", "raw", 0.75, ext, ["extension:text"])
    if ext == "txt":
        return _make_detected("txt", "raw", 0.85, ext, ["extension:text"])
    return _make_detected("txt", "raw", 0.35, ext, ["text_content_unrecognized_extension"])


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def detect_format(path: Path) -> DetectedFormat:
    """Detect the document format of ``path`` without trusting its extension."""
    path = Path(path)
    if not path.exists() or not path.is_file():
        raise InputNotFoundError(f"Input file not found: {path}", details={"path": str(path)})

    ext: Optional[str] = path.suffix.lower().lstrip(".") or None
    with path.open("rb") as fp:
        head = fp.read(_HEAD_BYTES)

    # Single-file magic numbers.
    if head.startswith(b"%PDF-"):
        return _make_detected("pdf", "raw", 0.99, ext, ["magic:pdf"])
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return _make_detected("png", "raw", 0.99, ext, ["magic:png"])
    if head.startswith(b"\xff\xd8\xff"):
        return _make_detected("jpg", "raw", 0.99, ext, ["magic:jpeg"])
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return _make_detected("gif", "raw", 0.99, ext, ["magic:gif"])
    if head.startswith(b"BM") and len(head) >= 14:
        return _make_detected("bmp", "raw", 0.9, ext, ["magic:bmp"])
    if head.startswith(b"II*\x00") or head.startswith(b"MM\x00*"):
        return _make_detected("tif", "raw", 0.99, ext, ["magic:tiff"])
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return _make_detected("webp", "raw", 0.99, ext, ["magic:webp"])
    if head.startswith(b"{\\rtf"):
        return _make_detected("rtf", "raw", 0.98, ext, ["magic:rtf"])

    # Container formats.
    if head.startswith(ZIP_LOCAL_SIG) or head.startswith(ZIP_EOCD_SIG):
        return _detect_zip(path, ext)
    if head.startswith(OLE_SIGNATURE):
        return _detect_ole(path, ext)

    # Plain text / markup by content then extension.
    return _detect_text(path, head, ext)
