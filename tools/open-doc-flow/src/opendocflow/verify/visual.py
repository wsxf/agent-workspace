"""Visual rendering sanity checks via pdftoppm and Pillow."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from PIL import Image
from pypdf import PdfReader

from ..models import CheckStatus, VerifyLevel

_PDFTOPPM_TIMEOUT_SECONDS = 60.0
_PDFINFO_TIMEOUT_SECONDS = 15.0
_RENDER_DPI = 36
_STRICT_MAX_PAGES = 5
_BLANK_RANGE_THRESHOLD = 3
_BLANK_WHITE_THRESHOLD = 250
_BLANK_BLACK_THRESHOLD = 5

_PDFINFO_PAGES_RE = re.compile(r"^Pages:\s*(\d+)", re.MULTILINE)


@dataclass
class VisualCheck:
    status: str = CheckStatus.SKIPPED.value
    issues: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    rendered_pages: int = 0


def _page_count(pdf: Path) -> Optional[int]:
    try:
        reader = PdfReader(str(pdf), strict=False)
        if not bool(reader.is_encrypted):
            return len(reader.pages)
    except Exception:  # noqa: BLE001 - fall back to pdfinfo
        pass
    exe = shutil.which("pdfinfo")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, str(pdf)],
            capture_output=True,
            timeout=_PDFINFO_TIMEOUT_SECONDS,
            shell=False,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None
    match = _PDFINFO_PAGES_RE.search(
        proc.stdout.decode("utf-8", errors="replace")
    )
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def verify_visual(
    pdf: Path,
    level: VerifyLevel,
    expected_pages: Optional[int] = None,
    workdir: Optional[Path] = None,
) -> VisualCheck:
    """Render selected pages and flag blank or mismatched output."""
    pdf = Path(pdf)
    if not isinstance(level, VerifyLevel):
        level = VerifyLevel(level)
    check = VisualCheck()

    if level == VerifyLevel.BASIC:
        check.status = CheckStatus.SKIPPED.value
        check.notes.append("basic level: visual check skipped")
        return check

    exe = shutil.which("pdftoppm")
    if not exe:
        check.status = CheckStatus.SKIPPED.value
        check.notes.append("pdftoppm not available")
        return check

    total_pages = _page_count(pdf)
    if total_pages is None:
        check.notes.append("page count unavailable")
    else:
        check.notes.append(f"page count: {total_pages}")
        if expected_pages is not None and expected_pages != total_pages:
            check.issues.append(
                f"expected {expected_pages} pages, got {total_pages}"
            )
        if total_pages <= 0:
            check.status = CheckStatus.SKIPPED.value
            check.notes.append("pdf has no pages to render")
            return check

    if level == VerifyLevel.STRICT:
        last_page = (
            min(_STRICT_MAX_PAGES, total_pages)
            if total_pages is not None
            else _STRICT_MAX_PAGES
        )
        pages_to_render = list(range(1, last_page + 1))
    else:
        pages_to_render = [1]
    check.notes.append(
        "pages to render: " + ", ".join(str(page) for page in pages_to_render)
    )

    if workdir is not None:
        base_dir = Path(workdir)
        base_dir.mkdir(parents=True, exist_ok=True)
        render_dir = Path(
            tempfile.mkdtemp(prefix="odf-visual-", dir=str(base_dir))
        )
    else:
        render_dir = Path(tempfile.mkdtemp(prefix="odf-visual-"))

    render_errors = 0
    try:
        for page_no in pages_to_render:
            prefix = render_dir / f"page-{page_no}"
            command = [
                exe,
                "-png",
                "-r",
                str(_RENDER_DPI),
                "-f",
                str(page_no),
                "-l",
                str(page_no),
                str(pdf),
                str(prefix),
            ]
            try:
                proc = subprocess.run(
                    command,
                    capture_output=True,
                    timeout=_PDFTOPPM_TIMEOUT_SECONDS,
                    shell=False,
                )
            except Exception as exc:  # noqa: BLE001 - tool failure is partial
                render_errors += 1
                check.notes.append(
                    f"pdftoppm failed for page {page_no}: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue
            if proc.returncode != 0:
                render_errors += 1
                err = proc.stderr.decode("utf-8", errors="replace").strip()
                check.notes.append(
                    f"pdftoppm page {page_no} exited {proc.returncode}: {err[:200]}"
                )
                continue

            pngs = sorted(render_dir.glob(f"{prefix.name}*.png"))
            if not pngs:
                render_errors += 1
                check.notes.append(
                    f"pdftoppm page {page_no}: no image produced"
                )
                continue

            try:
                with Image.open(pngs[0]) as image:
                    gray = image.convert("L")
                    size = gray.size
                    low, high = gray.getextrema()
            except Exception as exc:  # noqa: BLE001
                render_errors += 1
                check.notes.append(
                    f"cannot read rendered page {page_no}: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue

            check.rendered_pages += 1
            if (
                high - low < _BLANK_RANGE_THRESHOLD
                or low > _BLANK_WHITE_THRESHOLD
                or high < _BLANK_BLACK_THRESHOLD
            ):
                check.issues.append(f"page {page_no} appears blank")
                check.notes.append(
                    f"page {page_no}: pixel range {low}-{high} ({size[0]}x{size[1]})"
                )
            else:
                check.notes.append(
                    f"page {page_no} rendered: {size[0]}x{size[1]}, "
                    f"pixel range {low}-{high}"
                )
    finally:
        shutil.rmtree(str(render_dir), ignore_errors=True)

    if check.rendered_pages == 0:
        if render_errors:
            check.status = CheckStatus.PARTIAL.value
            check.notes.append("pdftoppm failed to render any page")
        else:
            check.status = CheckStatus.SKIPPED.value
            check.notes.append("no pages rendered")
        return check

    if check.issues or render_errors:
        check.status = CheckStatus.PARTIAL.value
    else:
        check.status = CheckStatus.PASS.value
    return check
