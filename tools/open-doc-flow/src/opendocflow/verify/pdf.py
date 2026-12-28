"""PDF structural verification.

pypdf is the primary inspector; ``pdfinfo`` (if installed) is used as an
auxiliary cross-check. Tool absence or failure is never fatal.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from pypdf import PdfReader

from ..models import CheckStatus

_PDF_MAGIC = b"%PDF-"
_MAX_PAGE_DIMENSION_PT = 20000.0
_PDFINFO_TIMEOUT_SECONDS = 15.0
_TAIL_BYTES = 2048

_PDFINFO_PAGES_RE = re.compile(r"^Pages:\s*(\d+)", re.MULTILINE)
_PDFINFO_SIZE_RE = re.compile(
    r"^Page size:\s*([0-9.]+)\s*x\s*([0-9.]+)\s*pts", re.MULTILINE
)


@dataclass
class StructureCheck:
    ok: bool = False
    status: str = CheckStatus.SKIPPED.value
    pages: int = 0
    encrypted: bool = False
    page_sizes: List[Tuple[float, float]] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


class _ListLogHandler(logging.Handler):
    """Capture pypdf warnings without letting them pollute stdout/stderr."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: List[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.messages.append(record.getMessage())
        except Exception:  # pragma: no cover - defensive
            pass


def _read_header(pdf: Path) -> Optional[bytes]:
    try:
        with pdf.open("rb") as handle:
            return handle.read(8)
    except OSError:
        return None


def _read_tail(pdf: Path, size: int) -> Optional[bytes]:
    try:
        with pdf.open("rb") as handle:
            handle.seek(max(0, size - _TAIL_BYTES))
            return handle.read()
    except OSError:
        return None


def _read_pdfinfo(
    pdf: Path,
) -> Tuple[Optional[int], Optional[Tuple[float, float]], List[str]]:
    """Run pdfinfo if available. Returns (pages, first_page_size, notes)."""
    exe = shutil.which("pdfinfo")
    if not exe:
        return None, None, ["pdfinfo not available"]
    try:
        proc = subprocess.run(
            [exe, str(pdf)],
            capture_output=True,
            timeout=_PDFINFO_TIMEOUT_SECONDS,
            shell=False,
        )
    except Exception as exc:  # noqa: BLE001 - auxiliary tool must not be fatal
        return None, None, [f"pdfinfo failed: {type(exc).__name__}: {exc}"]
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return None, None, [f"pdfinfo exited {proc.returncode}: {err[:200]}"]

    output = proc.stdout.decode("utf-8", errors="replace")
    pages: Optional[int] = None
    size: Optional[Tuple[float, float]] = None
    pages_match = _PDFINFO_PAGES_RE.search(output)
    if pages_match:
        try:
            pages = int(pages_match.group(1))
        except ValueError:
            pages = None
    size_match = _PDFINFO_SIZE_RE.search(output)
    if size_match:
        try:
            size = (float(size_match.group(1)), float(size_match.group(2)))
        except ValueError:
            size = None
    notes: List[str] = []
    if pages is None and size is None:
        notes.append("pdfinfo output not parseable")
    return pages, size, notes


def verify_structure(pdf: Path) -> StructureCheck:
    """Validate PDF container structure, page tree and page geometry."""
    pdf = Path(pdf)
    check = StructureCheck()

    if not pdf.exists():
        check.issues.append(f"file not found: {pdf}")
        check.status = CheckStatus.FAIL.value
        return check
    if not pdf.is_file():
        check.issues.append(f"not a regular file: {pdf}")
        check.status = CheckStatus.FAIL.value
        return check

    try:
        size = pdf.stat().st_size
    except OSError as exc:
        check.issues.append(f"cannot stat file: {type(exc).__name__}: {exc}")
        check.status = CheckStatus.FAIL.value
        return check
    if size <= 0:
        check.issues.append("file is empty")
        check.status = CheckStatus.FAIL.value
        return check

    header = _read_header(pdf)
    if header is None:
        check.issues.append("cannot read file header")
    elif not header.startswith(_PDF_MAGIC):
        check.issues.append(f"missing %PDF- header (got {header!r})")

    tail = _read_tail(pdf, size)
    if tail is not None and b"%%EOF" not in tail:
        # Truncated files sometimes still open in lenient parsers; keep as a
        # note unless pypdf actually refuses them.
        check.notes.append("missing %%EOF marker (possibly truncated)")

    handler = _ListLogHandler()
    pypdf_logger = logging.getLogger("pypdf")
    previous_level = pypdf_logger.level
    pypdf_logger.addHandler(handler)
    if previous_level == logging.NOTSET or previous_level > logging.WARNING:
        pypdf_logger.setLevel(logging.WARNING)

    reader = None
    try:
        try:
            reader = PdfReader(str(pdf), strict=False)
        except Exception as exc:  # noqa: BLE001 - structural failure expected
            check.issues.append(
                f"cannot open pdf: {type(exc).__name__}: {exc}"
            )

        if reader is not None:
            try:
                check.encrypted = bool(reader.is_encrypted)
            except Exception as exc:  # noqa: BLE001
                check.notes.append(
                    f"cannot determine encryption state: {type(exc).__name__}: {exc}"
                )

            if check.encrypted:
                check.issues.append("pdf is encrypted")
            else:
                pages = 0
                try:
                    pages = len(reader.pages)
                except Exception as exc:  # noqa: BLE001
                    check.issues.append(
                        f"cannot read page tree: {type(exc).__name__}: {exc}"
                    )
                check.pages = pages
                if pages <= 0 and not check.issues:
                    check.issues.append("pdf has no pages")
                elif pages <= 0:
                    check.issues.append("pdf has no readable pages")

                for index in range(pages):
                    page_no = index + 1
                    try:
                        page = reader.pages[index]
                    except Exception as exc:  # noqa: BLE001
                        check.issues.append(
                            f"page {page_no}: unreadable: {type(exc).__name__}: {exc}"
                        )
                        continue

                    try:
                        box = page.mediabox
                        width = float(box.width)
                        height = float(box.height)
                    except Exception as exc:  # noqa: BLE001
                        check.issues.append(
                            f"page {page_no}: missing mediabox: {type(exc).__name__}: {exc}"
                        )
                        width = 0.0
                        height = 0.0

                    rounded = (round(width, 2), round(height, 2))
                    check.page_sizes.append(rounded)
                    if not (
                        0.0 < width < _MAX_PAGE_DIMENSION_PT
                        and 0.0 < height < _MAX_PAGE_DIMENSION_PT
                    ):
                        check.issues.append(
                            f"page {page_no}: invalid page size {width}x{height} pt"
                        )

                    try:
                        # Touching the content stream catches broken streams.
                        # None (blank page) is valid.
                        page.get_contents()
                    except Exception as exc:  # noqa: BLE001
                        check.issues.append(
                            f"page {page_no}: unreadable content stream: "
                            f"{type(exc).__name__}: {exc}"
                        )
    finally:
        pypdf_logger.removeHandler(handler)
        pypdf_logger.setLevel(previous_level)

    for message in handler.messages:
        note = f"pypdf: {message}"
        if note not in check.notes:
            check.notes.append(note)

    if check.encrypted:
        check.notes.append("pdfinfo skipped: encrypted pdf")
    else:
        info_pages, info_size, info_notes = _read_pdfinfo(pdf)
        check.notes.extend(info_notes)
        if info_pages is not None:
            check.notes.append(f"pdfinfo reports {info_pages} page(s)")
            if check.pages > 0 and info_pages != check.pages:
                check.issues.append(
                    f"page count mismatch: pypdf={check.pages}, pdfinfo={info_pages}"
                )
        if info_size is not None and check.page_sizes:
            first = check.page_sizes[0]
            if (
                abs(first[0] - info_size[0]) > 1.0
                or abs(first[1] - info_size[1]) > 1.0
            ):
                check.notes.append(
                    f"page 1 size differs from pdfinfo: pypdf={first}, pdfinfo={info_size}"
                )

    if check.issues:
        check.ok = False
        check.status = CheckStatus.FAIL.value
    else:
        check.ok = True
        check.status = CheckStatus.PASS.value
    return check
