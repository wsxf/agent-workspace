"""Local font discovery and glyph coverage catalog.

Scanning is lazy and cached: font directories may hold hundreds of files, so
nothing is opened until a caller asks for files, families or coverage.
Set ``ODFLOW_DISABLE_FONT_SCAN=1`` to disable directory scanning entirely.
"""
from __future__ import annotations

import logging
import os
import struct
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Set

from .. import config
from .coverage import visible_codepoints

try:  # pragma: no cover - fontTools is expected in the supported runtime
    from fontTools.ttLib import TTFont

    _FONTTOOLS_AVAILABLE = True
except Exception:  # pragma: no cover
    TTFont = None  # type: ignore[assignment]
    _FONTTOOLS_AVAILABLE = False

# Some system fonts (e.g. macOS AquaKana.ttc) trigger noisy fontTools warnings
# while decompiling tables; coverage parsing below also avoids this path.
_fonttools_logger = logging.getLogger("fontTools")
if _fonttools_logger.level == logging.NOTSET:
    _fonttools_logger.setLevel(logging.ERROR)

FONT_EXTENSIONS = frozenset({".ttf", ".otf", ".ttc", ".otc"})
# Cap faces inspected per TrueType collection to avoid pathological fonts.
MAX_TTC_FACES = 8
_QUOTE_CHARS = "\"'“”‘’"
_DISABLE_ENV = "ODFLOW_DISABLE_FONT_SCAN"


def default_font_dirs() -> List[Path]:
    """Return existing system/user font directories for the current platform."""
    candidates: List[Path] = []
    home = Path.home()
    if sys.platform == "darwin":
        candidates.extend(
            [
                home / "Library" / "Fonts",
                Path("/Library/Fonts"),
                Path("/System/Library/Fonts"),
                Path("/System/Library/Fonts/Supplemental"),
            ]
        )
    elif os.name == "nt":  # Windows
        windir = os.environ.get("WINDIR") or "C:\\Windows"
        local_app_data = os.environ.get("LOCALAPPDATA")
        candidates.append(Path(windir) / "Fonts")
        if local_app_data:
            candidates.append(Path(local_app_data) / "Microsoft" / "Windows" / "Fonts")
    else:  # Linux and other POSIX
        candidates.extend(
            [
                Path("/usr/share/fonts"),
                Path("/usr/local/share/fonts"),
                home / ".local" / "share" / "fonts",
                home / ".fonts",
            ]
        )

    seen: Set[str] = set()
    result: List[Path] = []
    for path in candidates:
        expanded = path.expanduser()
        try:
            key = str(expanded.resolve(strict=False))
            if key in seen:
                continue
            seen.add(key)
            if expanded.is_dir():
                result.append(expanded)
        except OSError:
            continue
    return result


def _normalize_family(name: str) -> str:
    """Normalise family names for case/space/quote-insensitive matching."""
    if not name:
        return ""
    cleaned = str(name).strip().strip(_QUOTE_CHARS).strip()
    return "".join(cleaned.split()).lower()


def _iter_font_faces(path: Path) -> Iterator["TTFont"]:
    """Yield up to ``MAX_TTC_FACES`` faces from a font file, skipping errors."""
    if not _FONTTOOLS_AVAILABLE:
        return
    is_collection = path.suffix.lower() in {".ttc", ".otc"}
    max_faces = MAX_TTC_FACES if is_collection else 1
    for index in range(max_faces):
        font = None
        try:
            font = TTFont(str(path), fontNumber=index, lazy=True)
        except Exception:
            # Index out of range for collections, or unreadable font file.
            break
        try:
            yield font
        finally:
            try:
                font.close()
            except Exception:
                pass


def _iter_raw_cmaps(path: Path) -> Iterator[bytes]:
    """Yield raw ``cmap`` table bytes per face without decompiling glyph names.

    Decompiling cmap via fontTools resolves every glyph name through the glyph
    order, which can take tens of seconds for a few large system fonts. We only
    need codepoints, so parse the raw cmap subtables directly.
    """
    if not _FONTTOOLS_AVAILABLE:
        return
    is_collection = path.suffix.lower() in {".ttc", ".otc"}
    max_faces = MAX_TTC_FACES if is_collection else 1
    for index in range(max_faces):
        font = None
        raw = None
        try:
            font = TTFont(str(path), fontNumber=index, lazy=True)
            try:
                raw = font.reader["cmap"]
            except Exception:
                raw = None
        except Exception:
            break
        finally:
            if font is not None:
                try:
                    font.close()
                except Exception:
                    pass
        if raw:
            yield raw


def _parse_cmap_format4(data: bytes, offset: int, result: Set[int]) -> None:
    if offset + 14 > len(data):
        return
    _fmt, length, _language, seg_count_x2 = struct.unpack_from(">HHHH", data, offset)
    seg_count = seg_count_x2 // 2
    if seg_count <= 0:
        return
    limit = min(len(data), offset + length) if length else len(data)
    end_codes_off = offset + 14
    start_codes_off = end_codes_off + seg_count * 2 + 2  # skip reservedPad
    id_delta_off = start_codes_off + seg_count * 2
    id_range_off = id_delta_off + seg_count * 2
    for index in range(seg_count):
        pos_end = end_codes_off + index * 2
        pos_start = start_codes_off + index * 2
        pos_delta = id_delta_off + index * 2
        pos_range = id_range_off + index * 2
        if pos_range + 2 > limit:
            break
        end_code = struct.unpack_from(">H", data, pos_end)[0]
        start_code = struct.unpack_from(">H", data, pos_start)[0]
        id_delta = struct.unpack_from(">h", data, pos_delta)[0]
        id_range = struct.unpack_from(">H", data, pos_range)[0]
        if start_code == 0xFFFF and end_code == 0xFFFF:
            break
        if start_code > end_code:
            continue
        for codepoint in range(start_code, end_code + 1):
            if id_range == 0:
                glyph_id = (codepoint + id_delta) & 0xFFFF
            else:
                glyph_pos = pos_range + id_range + 2 * (codepoint - start_code)
                if glyph_pos + 2 > limit:
                    continue
                glyph_id = struct.unpack_from(">H", data, glyph_pos)[0]
                if glyph_id != 0:
                    glyph_id = (glyph_id + id_delta) & 0xFFFF
            if glyph_id:
                result.add(codepoint)


def _parse_cmap_table(data: bytes) -> Set[int]:
    """Extract unicode codepoints from raw cmap table bytes."""
    result: Set[int] = set()
    if len(data) < 4:
        return result
    try:
        _version, num_tables = struct.unpack_from(">HH", data, 0)
    except struct.error:
        return result
    subtable_offsets: List[int] = []
    pos = 4
    for _ in range(num_tables):
        if pos + 8 > len(data):
            break
        platform_id, encoding_id, sub_offset = struct.unpack_from(">HHI", data, pos)
        pos += 8
        if platform_id == 0 or (platform_id == 3 and encoding_id in (1, 10)):
            subtable_offsets.append(sub_offset)

    seen: Set[int] = set()
    for offset in subtable_offsets:
        if offset in seen or offset + 4 > len(data):
            continue
        seen.add(offset)
        fmt = struct.unpack_from(">H", data, offset)[0]
        try:
            if fmt == 0:
                if offset + 6 + 256 <= len(data):
                    glyph_ids = data[offset + 6 : offset + 6 + 256]
                    for cp, glyph_id in enumerate(glyph_ids):
                        if glyph_id:
                            result.add(cp)
            elif fmt == 4:
                _parse_cmap_format4(data, offset, result)
            elif fmt == 6:
                if offset + 10 <= len(data):
                    first_code, entry_count = struct.unpack_from(">HH", data, offset + 6)
                    base = offset + 10
                    for index in range(entry_count):
                        entry_pos = base + 2 * index
                        if entry_pos + 2 > len(data):
                            break
                        glyph_id = struct.unpack_from(">H", data, entry_pos)[0]
                        if glyph_id:
                            result.add(first_code + index)
            elif fmt in (12, 13):
                if offset + 16 <= len(data):
                    num_groups = struct.unpack_from(">I", data, offset + 12)[0]
                    group_pos = offset + 16
                    for _group in range(num_groups):
                        if group_pos + 12 > len(data):
                            break
                        start, end, start_gid = struct.unpack_from(">III", data, group_pos)
                        group_pos += 12
                        if end < start:
                            continue
                        if end > 0x10FFFF:
                            end = 0x10FFFF
                        if fmt == 12:
                            if start_gid == 0:
                                start += 1
                            if start <= end:
                                result.update(range(start, end + 1))
                        elif start_gid:
                            result.update(range(start, end + 1))
        except (struct.error, ValueError):
            continue
    return result


class FontCatalog:
    """Lazy, cached view of fonts available on the local machine."""

    def __init__(self, extra_dirs: Optional[Sequence[Path]] = None, enabled: bool = True) -> None:
        self._extra_dirs: List[Path] = []
        for item in extra_dirs or []:
            if not item:
                continue
            try:
                path = Path(item).expanduser()
                if path.is_dir():
                    self._extra_dirs.append(path)
            except (OSError, TypeError, ValueError):
                continue
        self.enabled = bool(enabled) and os.environ.get(_DISABLE_ENV, "").strip().lower() not in {
            "1",
            "true",
            "yes",
            "on",
        }
        self._files_cache: Optional[List[Path]] = None
        self._family_paths: Optional[Dict[str, List[Path]]] = None
        self._canonical_names: Dict[str, str] = {}
        self._path_families: Dict[Path, List[str]] = {}
        self._path_coverage: Dict[Path, Set[int]] = {}
        self._all_coverage: Optional[Set[int]] = None

    # ------------------------------------------------------------------ files
    def _roots(self) -> List[Path]:
        roots: List[Path] = []
        seen: Set[str] = set()
        for directory in list(default_font_dirs()) + self._extra_dirs:
            try:
                path = Path(directory).expanduser()
                key = str(path.resolve(strict=False))
            except OSError:
                continue
            if key in seen or not path.is_dir():
                continue
            seen.add(key)
            roots.append(path)
        return roots

    def font_files(self) -> List[Path]:
        """Return all scanned font files (.ttf/.otf/.ttc/.otc)."""
        if not self.enabled:
            return []
        if self._files_cache is not None:
            return list(self._files_cache)

        found: List[Path] = []
        seen: Set[str] = set()
        for root in self._roots():
            for dirpath, dirnames, filenames in os.walk(str(root), onerror=lambda _err: None):
                dirnames.sort()
                for filename in sorted(filenames):
                    suffix = os.path.splitext(filename)[1].lower()
                    if suffix not in FONT_EXTENSIONS:
                        continue
                    candidate = Path(dirpath) / filename
                    try:
                        key = str(candidate.resolve(strict=False))
                    except OSError:
                        key = str(candidate)
                    if key in seen:
                        continue
                    seen.add(key)
                    found.append(candidate)
        self._files_cache = found
        return list(found)

    # --------------------------------------------------------------- families
    def _read_families(self, path: Path) -> List[str]:
        if path in self._path_families:
            return self._path_families[path]
        names: List[str] = []
        if _FONTTOOLS_AVAILABLE:
            for font in _iter_font_faces(path):
                try:
                    name_table = font["name"]
                except Exception:
                    continue
                try:
                    best = name_table.getBestFamilyName()
                except Exception:
                    best = None
                if best and best.strip() and best.strip() not in names:
                    names.append(best.strip())
                for record in getattr(name_table, "names", []) or []:
                    if getattr(record, "nameID", None) not in (1, 16):
                        continue
                    try:
                        value = record.toUnicode()
                    except Exception:
                        continue
                    if value and value.strip() and value.strip() not in names:
                        names.append(value.strip())
        self._path_families[path] = names
        return names

    def _ensure_family_index(self) -> Dict[str, List[Path]]:
        if not self.enabled:
            return {}
        if self._family_paths is not None:
            return self._family_paths
        index: Dict[str, List[Path]] = {}
        for path in self.font_files():
            for family in self._read_families(path):
                key = _normalize_family(family)
                if not key:
                    continue
                paths = index.setdefault(key, [])
                if path not in paths:
                    paths.append(path)
                # Keep a stable human-readable spelling for the family.
                self._canonical_names.setdefault(key, family)
        for key in index:
            index[key].sort(key=lambda p: str(p))
        self._family_paths = index
        return index

    def families(self) -> List[str]:
        """Return sorted, unique family names discovered from scanned fonts."""
        if not self.enabled:
            return []
        if not _FONTTOOLS_AVAILABLE:
            return []
        index = self._ensure_family_index()
        names: List[str] = []
        for key in sorted(index):
            names.append(self._canonical_names.get(key, key))
        return sorted(set(names), key=lambda s: s.lower())

    def find_family(self, family: str) -> List[Path]:
        """Return font files matching ``family`` (case/space/quote insensitive)."""
        if not self.enabled or not family:
            return []
        key = _normalize_family(family)
        if not key:
            return []
        index = self._ensure_family_index()
        return list(index.get(key, []))

    def _canonical_family(self, family: str) -> str:
        key = _normalize_family(family)
        return self._canonical_names.get(key, str(family).strip().strip(_QUOTE_CHARS).strip())

    # --------------------------------------------------------------- coverage
    def coverage(self, path: Path) -> Set[int]:
        """Return codepoints covered by ``path`` (all faces for collections)."""
        path = Path(path)
        cached = self._path_coverage.get(path)
        if cached is not None:
            return cached
        result: Set[int] = set()
        if _FONTTOOLS_AVAILABLE:
            try:
                for raw_cmap in _iter_raw_cmaps(path):
                    result |= _parse_cmap_table(raw_cmap)
            except Exception:
                # Unreadable/corrupt font: cache an empty coverage set.
                result = set()
        self._path_coverage[path] = result
        return result

    def _coverage_for_paths(self, paths: Sequence[Path]) -> Set[int]:
        covered: Set[int] = set()
        for path in paths:
            try:
                covered |= self.coverage(path)
            except Exception:
                continue
        return covered

    def best_font_for(
        self,
        text: str,
        preferred_families: Optional[Sequence[str]] = None,
    ) -> Optional[str]:
        """Return the first preferred family that covers every visible cp in ``text``."""
        if not self.enabled:
            return None
        codepoints = visible_codepoints(text)
        if preferred_families is None:
            preferred = list(config.PREFERRED_CJK_FONTS) + list(config.PREFERRED_LATIN_FONTS)
        else:
            preferred = [str(name) for name in preferred_families if str(name).strip()]
        for family in preferred:
            paths = self.find_family(family)
            if not paths:
                continue
            if codepoints.issubset(self._coverage_for_paths(paths)):
                return self._canonical_family(family)
        return None

    def missing_codepoints(self, text: str, family: Optional[str] = None) -> Set[int]:
        """Return visible codepoints of ``text`` not covered by the given scope.

        ``family`` restricts the check to that family (union of all matching
        files); otherwise the union of the whole catalog is used. Combining
        marks are counted as regular codepoints.
        """
        codepoints = visible_codepoints(text)
        if not codepoints:
            return set()
        if not self.enabled:
            return set(codepoints)
        if family is not None:
            paths = self.find_family(family)
            covered = self._coverage_for_paths(paths)
            return codepoints - covered

        if self._all_coverage is not None:
            return codepoints - self._all_coverage

        remaining = set(codepoints)
        accumulated: Set[int] = set()
        files = self.font_files()
        for index, path in enumerate(files):
            try:
                cov = self.coverage(path)
            except Exception:
                continue
            accumulated |= cov
            remaining -= cov
            if not remaining:
                return set()
            if index == len(files) - 1:
                break
        self._all_coverage = accumulated
        return remaining
