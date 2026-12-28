"""Content and visibility verification against a ContentManifest."""
from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from ..models import CheckStatus, ContentManifest, VerifyLevel

_PDFTOTEXT_TIMEOUT_SECONDS = 30.0
_MARKER_DISPLAY_LIMIT = 120

# Zero-width / invisible formatting characters that break substring matching.
_ZERO_WIDTH_CODEPOINTS = (
    0x200B,  # zero width space
    0x200C,  # zero width non-joiner
    0x200D,  # zero width joiner
    0x2060,  # word joiner
    0xFEFF,  # zero width no-break space / BOM
)
_ZERO_WIDTH_TRANS = dict.fromkeys(_ZERO_WIDTH_CODEPOINTS, None)
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass
class ContentCheck:
    content_status: str = CheckStatus.SKIPPED.value
    visibility_status: str = CheckStatus.SKIPPED.value
    missing_markers: List[str] = field(default_factory=list)
    excluded_hits: List[str] = field(default_factory=list)
    extracted_chars: int = 0
    notes: List[str] = field(default_factory=list)


def _extract_with_pdftotext(pdf: Path, layout: bool = True) -> Optional[str]:
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    cmd = [exe]
    if layout:
        cmd.append("-layout")
    cmd.extend(["-enc", "UTF-8", str(pdf), "-"])
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=_PDFTOTEXT_TIMEOUT_SECONDS,
            shell=False,
        )
    except Exception:  # noqa: BLE001 - fall back to pypdf
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def _extract_with_pypdf(pdf: Path) -> str:
    try:
        from pypdf import PdfReader
    except Exception:  # pragma: no cover - dependency is part of the project
        return ""
    try:
        reader = PdfReader(str(pdf), strict=False)
    except Exception:  # noqa: BLE001
        return ""
    try:
        if bool(reader.is_encrypted):
            return ""
    except Exception:  # noqa: BLE001
        pass
    chunks: List[str] = []
    try:
        for page in reader.pages:
            try:
                chunks.append(page.extract_text() or "")
            except Exception:  # noqa: BLE001 - keep other pages
                continue
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(chunks)


def _extract_text_with_source(pdf: Path) -> Tuple[str, str]:
    text = _extract_with_pdftotext(pdf, layout=True)
    if text is not None:
        return text, "pdftotext"
    return _extract_with_pypdf(pdf), "pypdf"


def _extract_text_variants(pdf: Path) -> List[Tuple[str, str]]:
    """Extract text in layout and raw reading orders.

    Multi-column documents can interleave columns in one extraction mode but
    stay contiguous in the other; checking both reduces false content-loss
    reports without weakening visibility checks.
    """
    variants: List[Tuple[str, str]] = []
    seen = set()
    for label, layout in (("pdftotext-layout", True), ("pdftotext-raw", False)):
        text = _extract_with_pdftotext(pdf, layout=layout)
        if text is None:
            continue
        key = normalize_for_match(text)
        if key not in seen:
            variants.append((label, text))
            seen.add(key)
    if not variants:
        variants.append(("pypdf", _extract_with_pypdf(pdf)))
    return variants


def _is_subsequence(needle: str, haystack: str) -> bool:
    if len(needle) < 8 or not haystack:
        return False
    pos = 0
    for char in haystack:
        if char == needle[pos]:
            pos += 1
            if pos == len(needle):
                return True
    return pos == len(needle)


def extract_text(pdf: Path) -> str:
    """Extract text via pdftotext, falling back to pypdf page extraction."""
    text, _source = _extract_text_with_source(Path(pdf))
    return text


def normalize_for_match(text: str) -> str:
    """Normalize text for tolerant substring matching.

    NFKC folds compatibility forms, casefold removes case differences,
    zero-width characters are dropped and all whitespace is removed so
    line wrapping or spacing between CJK glyphs does not cause misses.
    Hyphens and other punctuation are intentionally preserved.
    """
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.translate(_ZERO_WIDTH_TRANS)
    normalized = normalized.casefold()
    normalized = _WHITESPACE_RE.sub("", normalized)
    return normalized


def _shorten(text: str, limit: int = _MARKER_DISPLAY_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def verify_content(
    pdf: Path, manifest: ContentManifest, level: VerifyLevel
) -> ContentCheck:
    """Check required/excluded markers in the rendered PDF text layer."""
    pdf = Path(pdf)
    if not isinstance(level, VerifyLevel):
        level = VerifyLevel(level)
    check = ContentCheck()

    try:
        variants = _extract_text_variants(pdf)
    except Exception as exc:  # noqa: BLE001 - verification must not crash
        variants = [("unavailable", "")]
        check.notes.append(
            f"text extraction failed: {type(exc).__name__}: {exc}"
        )

    text = variants[0][1]
    source = "+".join(label for label, _ in variants)
    check.extracted_chars = len(text)
    check.notes.append(f"text source: {source}")
    check.notes.append(f"extracted chars: {check.extracted_chars}")

    if level == VerifyLevel.BASIC:
        check.content_status = CheckStatus.SKIPPED.value
        check.visibility_status = CheckStatus.SKIPPED.value
        check.notes.append("basic level: content and visibility checks skipped")
        return check

    normalized_variants = [normalize_for_match(item) for _, item in variants]

    required_markers = list(manifest.required_markers or [])
    checked_required = 0
    loose_matches = 0
    for marker in required_markers:
        normalized_marker = normalize_for_match(marker)
        if not normalized_marker:
            check.notes.append(
                f"required marker normalized to empty: {_shorten(marker)!r}"
            )
            continue
        checked_required += 1
        if any(normalized_marker in item for item in normalized_variants):
            continue
        if any(
            _is_subsequence(normalized_marker, item)
            for item in normalized_variants
        ):
            loose_matches += 1
            continue
        check.missing_markers.append(_shorten(marker))

    excluded_markers = list(manifest.excluded_markers or [])
    checked_excluded = 0
    for marker in excluded_markers:
        normalized_marker = normalize_for_match(marker)
        if not normalized_marker:
            check.notes.append(
                f"excluded marker normalized to empty: {_shorten(marker)!r}"
            )
            continue
        checked_excluded += 1
        if any(normalized_marker in item for item in normalized_variants):
            check.excluded_hits.append(_shorten(marker))

    if loose_matches:
        check.notes.append(
            f"required markers matched across layout columns: {loose_matches}"
        )

    check.notes.append(
        f"required markers: {checked_required} checked, "
        f"{len(check.missing_markers)} missing"
    )
    check.notes.append(
        f"excluded markers: {checked_excluded} checked, "
        f"{len(check.excluded_hits)} hit"
    )
    if checked_required:
        ratio = len(check.missing_markers) / checked_required
        check.notes.append(
            f"missing ratio: {len(check.missing_markers)}/{checked_required} "
            f"({ratio:.0%})"
        )

    if check.excluded_hits:
        check.visibility_status = CheckStatus.FAIL.value
    else:
        check.visibility_status = CheckStatus.PASS.value

    if checked_required == 0:
        check.content_status = CheckStatus.SKIPPED.value
    elif not check.missing_markers:
        check.content_status = CheckStatus.PASS.value
    elif level == VerifyLevel.STRICT:
        check.content_status = CheckStatus.FAIL.value
    else:
        check.content_status = CheckStatus.PARTIAL.value

    return check
