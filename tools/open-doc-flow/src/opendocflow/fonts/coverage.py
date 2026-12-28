"""Text coverage analysis against the local font catalog.

The functions here normalise text, extract the codepoints that actually need
glyphs, and report which of them no installed font can render.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List, Optional, Sequence, Set

from .. import config

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .catalog import FontCatalog

# Zero-width / invisible characters stripped while normalising text.
_ZERO_WIDTH_CHARS = frozenset(
    {
        "\u200b",  # ZERO WIDTH SPACE
        "\u200c",  # ZERO WIDTH NON-JOINER
        "\u200d",  # ZERO WIDTH JOINER
        "\u2060",  # WORD JOINER
        "\ufeff",  # ZERO WIDTH NO-BREAK SPACE (BOM)
    }
)

# Default-ignorable codepoints that never require a glyph.
DEFAULT_IGNORABLE_CODEPOINTS = frozenset(
    {
        0x200B,
        0x200C,
        0x200D,
        0xFE0E,
        0xFE0F,
        0xFEFF,
    }
)


@dataclass
class FontCoverageReport:
    """Result of checking a batch of texts against available fonts."""

    missing_codepoints: List[int] = field(default_factory=list)
    missing_chars: List[str] = field(default_factory=list)
    checked_codepoints: int = 0
    fallback_families: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def normalize_visible_text(text: str) -> str:
    """NFC-normalise text and drop zero-width characters.

    Newlines and regular whitespace are intentionally preserved so callers can
    still use the normalised text for layout or content comparisons.
    """
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    normalized = unicodedata.normalize("NFC", text)
    if not any(ch in _ZERO_WIDTH_CHARS for ch in normalized):
        return normalized
    return "".join(ch for ch in normalized if ch not in _ZERO_WIDTH_CHARS)


def _is_visible_codepoint(ch: str) -> bool:
    cp = ord(ch)
    if cp in DEFAULT_IGNORABLE_CODEPOINTS:
        return False
    if ch.isspace():
        return False
    category = unicodedata.category(ch)
    # Cc: control, Cf: format, Cs: surrogate. None of these render glyphs.
    if category in ("Cc", "Cf", "Cs"):
        return False
    return True


def visible_codepoints(text: str) -> Set[int]:
    """Return codepoints that need glyph coverage for ``text``.

    Whitespace, control/format characters and default-ignorable codepoints are
    skipped. Combining marks are *not* skipped: they need glyphs too, and a
    missing base character is reported independently.
    """
    normalized = normalize_visible_text(text)
    result: Set[int] = set()
    for ch in normalized:
        if _is_visible_codepoint(ch):
            result.add(ord(ch))
    return result


def _combining_count(chars: Sequence[str]) -> int:
    count = 0
    for ch in chars:
        if unicodedata.combining(ch) != 0:
            count += 1
    return count


def _normalize_family_key(name: str) -> str:
    cleaned = str(name or "").strip().strip("\"'“”‘’").strip()
    return "".join(cleaned.split()).lower()


def _find_fallback_families(
    catalog: "FontCatalog",
    preferred: Sequence[str],
    missing_codepoints: Sequence[int],
) -> List[str]:
    """Find catalog families (outside preferred) covering preferred-missing cps."""
    if not missing_codepoints:
        return []
    preferred_keys = {_normalize_family_key(name) for name in preferred if name}
    preferred_cov: Set[int] = set()
    for name in preferred:
        paths = catalog.find_family(name)
        for path in paths:
            try:
                preferred_cov |= catalog.coverage(path)
            except Exception:
                continue
    uncovered = set(missing_codepoints) - preferred_cov
    if not uncovered:
        return []

    fallbacks: List[str] = []
    try:
        family_names = catalog.families()
    except Exception:
        return []
    for family in family_names:
        if _normalize_family_key(family) in preferred_keys:
            continue
        try:
            paths = catalog.find_family(family)
        except Exception:
            continue
        family_cov: Set[int] = set()
        for path in paths:
            try:
                family_cov |= catalog.coverage(path)
            except Exception:
                continue
        if family_cov & uncovered:
            fallbacks.append(family)
            uncovered -= family_cov
            if not uncovered:
                break
    return fallbacks


def analyze_text_coverage(
    texts: Sequence[str],
    catalog: "FontCatalog",
    preferred_families: Optional[Sequence[str]] = None,
) -> FontCoverageReport:
    """Aggregate glyph coverage for ``texts``.

    Never raises because of font-scanning problems: failures are recorded in
    ``notes`` and the report degrades to "no missing codepoints detected".
    """
    report = FontCoverageReport()
    if not texts:
        return report

    codepoints: Set[int] = set()
    for text in texts:
        if not text:
            continue
        codepoints |= visible_codepoints(text)

    if not codepoints:
        return report
    report.checked_codepoints = len(codepoints)

    if not getattr(catalog, "enabled", True):
        report.notes.append("字体扫描已禁用，跳过缺失字形检查")
        return report

    try:
        font_files = catalog.font_files()
    except Exception as exc:  # pragma: no cover - defensive
        report.notes.append(f"字体扫描失败，已跳过缺失字形检查: {exc}")
        return report
    if not font_files:
        report.notes.append("未发现可扫描的字体文件，跳过缺失字形检查")
        return report

    visible_text = "".join(chr(cp) for cp in sorted(codepoints))
    try:
        missing = set(catalog.missing_codepoints(visible_text))
    except Exception as exc:  # pragma: no cover - defensive
        report.notes.append(f"字形覆盖检查失败，已忽略结果: {exc}")
        return report

    preferred: List[str]
    if preferred_families is not None:
        preferred = [str(name) for name in preferred_families if str(name).strip()]
    else:
        preferred = list(config.PREFERRED_CJK_FONTS) + list(config.PREFERRED_LATIN_FONTS)

    # Fallback families are only meaningful when at least one preferred
    # family exists locally; otherwise we cannot tell which glyphs are
    # "preferred-missing" versus simply unused.
    try:
        has_preferred = any(catalog.find_family(name) for name in preferred)
        if has_preferred:
            report.fallback_families = _find_fallback_families(
                catalog, preferred, sorted(codepoints)
            )
    except Exception:  # pragma: no cover - defensive
        report.fallback_families = []

    if not missing:
        return report

    ordered_missing = sorted(missing)
    report.missing_codepoints = ordered_missing
    report.missing_chars = [chr(cp) for cp in ordered_missing]

    combining_missing = _combining_count(report.missing_chars)
    if combining_missing:
        report.notes.append(
            f"缺失码点包含 {combining_missing} 个组合字符，已一并统计；"
            "通常是基础字符缺失或字体不完整导致"
        )
    return report
