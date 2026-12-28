"""OOXML/ODF container repair: safe, bounded and strictly validated."""
from __future__ import annotations

import hashlib
import stat
import time
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..errors import RepairFailedError
from ..models import ConvertOptions, DetectedFormat, RepairLevel, RepairOutcome, RepairRecord
from .archive import (
    ArchiveError,
    ArchiveLimitError,
    normalize_member_name,
    read_zip_entries_safely,
    rebuild_zip,
    scan_zip_local_headers,
)
from .xml import has_illegal_control_chars, is_well_formed_xml, sanitize_xml_bytes

OOXML_FMTS = {"docx", "xlsx", "pptx"}
ODF_FMTS = {"odt", "ods", "odp"}
REPAIRABLE_FMTS = OOXML_FMTS | ODF_FMTS

BODY_PART = {
    "docx": "word/document.xml",
    "xlsx": "xl/workbook.xml",
    "pptx": "ppt/presentation.xml",
    "odt": "content.xml",
    "ods": "content.xml",
    "odp": "content.xml",
}

REPAIR_TIME_BUDGET = 10.0


def _is_xml_member(name: str) -> bool:
    return name == "[Content_Types].xml" or name.endswith(".xml") or name.endswith(".rels")


def _is_critical_xml(name: str, fmt: str) -> bool:
    """Return True for XML parts whose well-formedness affects conversion.

    Non-essential configuration/theme/chart parts may legally contain vendor
    extensions or odd XML; flagging them would reject healthy documents (for
    example ODF ``Configurations2/accelerator/current.xml``).
    """
    n = name.replace("\\", "/").lstrip("/")
    low = n.lower()
    if low in ("[content_types].xml", "_rels/.rels"):
        return True
    if fmt == "docx":
        return n == "word/document.xml" or (
            n.startswith("word/") and n.endswith((".xml", ".rels"))
        )
    if fmt == "xlsx":
        return (
            n
            in (
                "xl/workbook.xml",
                "xl/sharedStrings.xml",
                "xl/styles.xml",
                "xl/_rels/workbook.xml.rels",
            )
            or (n.startswith("xl/worksheets/") and n.endswith(".xml"))
            or (n.startswith("xl/worksheets/_rels/") and n.endswith(".rels"))
        )
    if fmt == "pptx":
        return (
            n in ("ppt/presentation.xml", "ppt/_rels/presentation.xml.rels")
            or (
                n.startswith(
                    (
                        "ppt/slides/",
                        "ppt/slideLayouts/",
                        "ppt/slideMasters/",
                        "ppt/theme/",
                    )
                )
                and n.endswith(".xml")
            )
            or (n.startswith("ppt/slides/_rels/") and n.endswith(".rels"))
            or (n.startswith("ppt/_rels/") and n.endswith(".rels"))
        )
    if fmt in ODF_FMTS:
        return low in (
            "content.xml",
            "styles.xml",
            "meta.xml",
            "settings.xml",
            "meta-inf/manifest.xml",
        )
    return _is_xml_member(name)


def _missing_critical(fmt: str, entries: Dict[str, bytes]) -> List[str]:
    missing: List[str] = []
    if fmt in OOXML_FMTS and "[Content_Types].xml" not in entries:
        missing.append("[Content_Types].xml")
    body = BODY_PART.get(fmt)
    if body and body not in entries:
        missing.append(body)
    return missing


def _fingerprint(path: Path) -> Tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise RepairFailedError("repair exceeded 10s time budget")


def _xml_needs_repair(data: bytes) -> bool:
    if has_illegal_control_chars(data):
        return True
    if data.startswith(b"\xef\xbb\xbf"):
        return True
    _cleaned, rules = sanitize_xml_bytes(data)
    return bool(rules)


def _inspect_raw_infos(
    infos: List[zipfile.ZipInfo],
) -> Tuple[List[str], List[str], List[str]]:
    """Return (normalized-name-changes, duplicates, symlinks)."""
    name_changes: List[str] = []
    duplicates: List[str] = []
    symlinks: List[str] = []
    seen: set = set()
    for info in infos:
        if info.is_dir():
            continue
        raw = info.filename
        mode = (info.external_attr >> 16) & 0xFFFF
        if mode and stat.S_ISLNK(mode):
            symlinks.append(raw)
            continue
        normalized = normalize_member_name(raw)
        if normalized is None:
            raise RepairFailedError(f"unsafe member path cannot be repaired: {raw!r}")
        if normalized != raw:
            name_changes.append(f"{raw}->{normalized}")
        if normalized in seen:
            duplicates.append(normalized)
        else:
            seen.add(normalized)
    return name_changes, duplicates, symlinks


def _is_healthy(path: Path, fmt: str, options: ConvertOptions) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            if zf.testzip() is not None:
                return False
            infos = zf.infolist()
        name_changes, duplicates, symlinks = _inspect_raw_infos(infos)
        if name_changes or duplicates or symlinks:
            return False
        entries = read_zip_entries_safely(path, options)
        if _missing_critical(fmt, entries):
            return False
        for name, data in entries.items():
            if not _is_critical_xml(name, fmt):
                continue
            if _xml_needs_repair(data):
                return False
            if not is_well_formed_xml(data):
                return False
        return True
    except Exception:
        return False


def _verify_rebuilt(
    out_path: Path,
    fmt: str,
    options: ConvertOptions,
    deadline: float,
) -> None:
    _check_deadline(deadline)
    try:
        with zipfile.ZipFile(out_path) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise RepairFailedError(f"rebuilt zip has bad CRC in {bad}")
        entries = read_zip_entries_safely(out_path, options)
    except RepairFailedError:
        raise
    except Exception as exc:
        raise RepairFailedError(f"rebuilt zip is unreadable: {type(exc).__name__}: {exc}") from exc
    missing = _missing_critical(fmt, entries)
    if missing:
        raise RepairFailedError(f"rebuilt zip missing critical parts: {', '.join(missing)}")
    for name, data in entries.items():
        _check_deadline(deadline)
        if _is_critical_xml(name, fmt) and not is_well_formed_xml(data):
            raise RepairFailedError(f"rebuilt zip still has invalid XML part: {name}")


def repair_input(
    path: Path,
    detected: DetectedFormat,
    workdir: Path,
    options: ConvertOptions,
) -> RepairOutcome:
    """Repair a damaged OOXML/ODF container into ``workdir`` without touching input."""
    path = Path(path)
    workdir = Path(workdir)
    fmt = detected.fmt

    if fmt not in REPAIRABLE_FMTS:
        return RepairOutcome(path=path, repaired=False, healthy=True)

    if options.repair == RepairLevel.OFF:
        healthy = _is_healthy(path, fmt, options)
        return RepairOutcome(
            path=path,
            repaired=False,
            healthy=healthy,
            records=[],
            notes=["repair_disabled"],
        )

    deadline = time.monotonic() + REPAIR_TIME_BUDGET
    before_sha, before_size = _fingerprint(path)
    notes: List[str] = []
    zip_notes: List[str] = []

    infos: Optional[List[zipfile.ZipInfo]] = None
    entries: Optional[Dict[str, bytes]] = None
    zip_error: Optional[Exception] = None
    recovered = False

    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise zipfile.BadZipFile(f"CRC failure in {bad}")
            infos = zf.infolist()
        entries = read_zip_entries_safely(path, options, notes=zip_notes)
    except ArchiveLimitError as exc:
        raise RepairFailedError(f"archive limits/safety rejected input: {exc}") from exc
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, ArchiveError, zlib.error) as exc:
        zip_error = exc
        entries = None
        infos = None
    except OSError as exc:
        raise RepairFailedError(f"cannot read input: {exc}") from exc

    if entries is None:
        _check_deadline(deadline)
        try:
            raw_bytes = path.read_bytes()
        except OSError as exc:
            raise RepairFailedError(f"cannot read input for recovery: {exc}") from exc
        scan_notes: List[str] = []
        recovered_entries = scan_zip_local_headers(
            raw_bytes,
            max_entries=options.max_zip_entries,
            max_uncompressed=options.max_uncompressed_bytes,
            notes=scan_notes,
        )
        zip_notes.extend(scan_notes)
        if not recovered_entries:
            raise RepairFailedError(
                f"unable to recover zip container: {type(zip_error).__name__ if zip_error else 'unknown'}: {zip_error}"
            )
        entries = recovered_entries
        recovered = True

    _check_deadline(deadline)

    missing = _missing_critical(fmt, entries)
    if missing:
        raise RepairFailedError(f"missing critical parts: {', '.join(missing)}")

    # XML sanitisation of recoverable issues only.
    sanitized_members: List[str] = []
    sanitizer_rules: List[str] = []
    for name in sorted(entries):
        _check_deadline(deadline)
        if not _is_critical_xml(name, fmt):
            continue
        new_data, rules = sanitize_xml_bytes(entries[name])
        if rules:
            entries[name] = new_data
            sanitized_members.append(name)
            sanitizer_rules.append(f"{name}:{'|'.join(rules)}")

    # Strict re-validation of critical XML parts after sanitisation.
    invalid: List[str] = []
    for name in sorted(entries):
        _check_deadline(deadline)
        if _is_critical_xml(name, fmt) and not is_well_formed_xml(entries[name]):
            invalid.append(name)
    if invalid:
        shown = ", ".join(invalid[:10])
        raise RepairFailedError(f"XML parts not well-formed after repair: {shown}")

    name_changes: List[str] = []
    duplicates: List[str] = []
    symlinks: List[str] = []
    if infos is not None:
        name_changes, duplicates, symlinks = _inspect_raw_infos(infos)

    needs_rebuild = recovered or bool(sanitized_members) or bool(name_changes) or bool(duplicates) or bool(symlinks)
    if not needs_rebuild:
        return RepairOutcome(path=path, repaired=False, healthy=True, records=[], notes=[])

    records: List[RepairRecord] = []
    if recovered:
        detail = (
            f"recovered {len(entries)} members from local headers after zip error "
            f"({type(zip_error).__name__ if zip_error else 'unknown'}: {zip_error})"
        )
        records.append(
            RepairRecord(rule="zip_rebuild", detail=detail, members=sorted(entries))
        )
    if sanitized_members:
        records.append(
            RepairRecord(
                rule="xml_sanitize",
                detail="; ".join(sanitizer_rules)[:4000],
                members=sanitized_members,
            )
        )
    if name_changes:
        records.append(
            RepairRecord(
                rule="member_name_normalize",
                detail="; ".join(name_changes)[:2000],
                members=[item.split("->", 1)[-1] for item in name_changes][:100],
            )
        )
    if duplicates:
        records.append(
            RepairRecord(
                rule="duplicate_members",
                detail="kept last occurrence for: " + ", ".join(duplicates[:50]),
                members=duplicates[:100],
            )
        )
    if symlinks:
        records.append(
            RepairRecord(
                rule="dropped_symlink",
                detail="dropped symlink entries: " + ", ".join(symlinks[:50]),
                members=symlinks[:100],
            )
        )

    if zip_notes:
        notes.extend(zip_notes[:100])

    out_path = workdir / f"repaired{path.suffix or ('.' + fmt)}"
    _check_deadline(deadline)
    try:
        rebuild_zip(entries, out_path)
    except OSError as exc:
        raise RepairFailedError(f"cannot write repaired zip: {exc}") from exc

    _verify_rebuilt(out_path, fmt, options, deadline)

    after_sha, after_size = _fingerprint(out_path)
    notes.append(f"before_sha256={before_sha};before_bytes={before_size}")
    notes.append(f"after_sha256={after_sha};after_bytes={after_size}")

    return RepairOutcome(
        path=out_path,
        repaired=True,
        healthy=False,
        records=records,
        notes=notes,
    )
