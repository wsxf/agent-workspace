"""Font embedding and Unicode mapping verification.

pypdf is the primary inspector (structured font objects). ``pdffonts`` is
used as an auxiliary cross-check and as a fallback when pypdf yields no
font resources.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pypdf import PdfReader

from ..models import CheckStatus

_PDFFONTS_TIMEOUT_SECONDS = 15.0
_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")

_STANDARD_14_FONTS = {
    "Helvetica",
    "Helvetica-Bold",
    "Helvetica-Oblique",
    "Helvetica-BoldOblique",
    "Courier",
    "Courier-Bold",
    "Courier-Oblique",
    "Courier-BoldOblique",
    "Times-Roman",
    "Times-Bold",
    "Times-Italic",
    "Times-BoldItalic",
    "Symbol",
    "ZapfDingbats",
}
_FONT_FILE_KEYS = ("/FontFile", "/FontFile2", "/FontFile3")


@dataclass
class FontCheck:
    status: str = CheckStatus.SKIPPED.value
    issues: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    fonts: List[Dict[str, str]] = field(default_factory=list)


def _resolve(obj: Any) -> Any:
    get_object = getattr(obj, "get_object", None)
    if callable(get_object):
        try:
            return get_object()
        except Exception:  # noqa: BLE001 - keep raw object on failure
            return obj
    return obj


def _as_name(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.startswith("/"):
        text = text[1:]
    return text


def _encoding_name(value: Any) -> str:
    if value is None:
        return ""
    resolved = _resolve(value)
    if isinstance(resolved, str):
        return _as_name(resolved)
    return "custom"


def _has_font_file(descriptor: Any) -> bool:
    desc = _resolve(descriptor)
    if desc is None or not hasattr(desc, "get"):
        return False
    for key in _FONT_FILE_KEYS:
        try:
            if desc.get(key) is not None:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _has_to_unicode(font: Any) -> bool:
    try:
        return font.get("/ToUnicode") is not None
    except Exception:  # noqa: BLE001
        return False


def _iter_array(value: Any) -> List[Any]:
    resolved = _resolve(value)
    if resolved is None or isinstance(resolved, (str, bytes, bytearray)):
        return []
    if hasattr(resolved, "keys"):
        return []
    try:
        return list(resolved)
    except Exception:  # noqa: BLE001
        return []


def _strip_subset_prefix(name: str) -> str:
    return _SUBSET_PREFIX_RE.sub("", name)


def _is_standard_14(base_font: str) -> bool:
    return _strip_subset_prefix(base_font) in _STANDARD_14_FONTS


def _normalize_subtype(subtype: str) -> str:
    return subtype.replace(" ", "")


def _inspect_font(res_name: str, font: Any) -> Dict[str, str]:
    base_font = _as_name(font.get("/BaseFont"))
    subtype = _as_name(font.get("/Subtype"))
    encoding = _encoding_name(font.get("/Encoding"))
    embedded = _has_font_file(font.get("/FontDescriptor"))
    to_unicode = _has_to_unicode(font)

    for descendant_ref in _iter_array(font.get("/DescendantFonts")):
        descendant = _resolve(descendant_ref)
        if descendant is None or not hasattr(descendant, "get"):
            continue
        if not base_font:
            base_font = _as_name(descendant.get("/BaseFont"))
        if _has_font_file(descendant.get("/FontDescriptor")):
            embedded = True
        if _has_to_unicode(descendant):
            to_unicode = True

    if _normalize_subtype(subtype) == "Type3":
        # Type3 glyph procedures live inside the PDF content streams.
        embedded = True

    return {
        "name": res_name,
        "base_font": base_font or res_name or "unknown",
        "subtype": subtype,
        "encoding": encoding,
        "embedded": "yes" if embedded else "no",
        "to_unicode": "yes" if to_unicode else "no",
    }


def _page_resources(page: Any) -> Any:
    """Resolve /Resources on a page, walking /Parent for inherited values."""
    node = page
    seen: Set[int] = set()
    while node is not None and hasattr(node, "get"):
        marker = id(node)
        if marker in seen:
            break
        seen.add(marker)
        try:
            resources = node.get("/Resources")
        except Exception:  # noqa: BLE001
            resources = None
        if resources is not None:
            return _resolve(resources)
        try:
            parent = node.get("/Parent")
        except Exception:  # noqa: BLE001
            parent = None
        if parent is None:
            break
        node = _resolve(parent)
    return None


def _collect_fonts_from_resources(
    resources: Any,
    fonts: List[Dict[str, str]],
    seen_keys: Set[Tuple[str, str, str, str]],
    seen_objects: Set[int],
    errors: List[str],
) -> None:
    if resources is None or not hasattr(resources, "get"):
        return
    marker = id(resources)
    if marker in seen_objects:
        return
    seen_objects.add(marker)

    font_dict = _resolve(resources.get("/Font"))
    if font_dict is not None and hasattr(font_dict, "items"):
        try:
            items = list(font_dict.items())
        except Exception as exc:  # noqa: BLE001
            errors.append(
                f"cannot read font resource dictionary: {type(exc).__name__}: {exc}"
            )
            items = []
        for res_name, ref in items:
            font = _resolve(ref)
            if font is None or not hasattr(font, "get"):
                errors.append(f"font resource {res_name} is not a dictionary")
                continue
            try:
                info = _inspect_font(str(res_name), font)
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    f"cannot inspect font {res_name}: {type(exc).__name__}: {exc}"
                )
                continue
            key = (
                info["base_font"],
                info["subtype"],
                info["embedded"],
                info["to_unicode"],
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            fonts.append(info)

    # Fonts may also live inside Form XObject resources.
    xobjects = _resolve(resources.get("/XObject"))
    if xobjects is not None and hasattr(xobjects, "items"):
        try:
            xobject_items = list(xobjects.items())
        except Exception:  # noqa: BLE001
            xobject_items = []
        for _name, ref in xobject_items:
            xobj = _resolve(ref)
            if xobj is None or not hasattr(xobj, "get"):
                continue
            try:
                is_form = _as_name(xobj.get("/Subtype")) == "Form"
            except Exception:  # noqa: BLE001
                is_form = False
            if not is_form:
                continue
            try:
                nested = xobj.get("/Resources")
            except Exception:  # noqa: BLE001
                nested = None
            if nested is not None:
                _collect_fonts_from_resources(
                    _resolve(nested),
                    fonts,
                    seen_keys,
                    seen_objects,
                    errors,
                )


def _collect_fonts_pypdf(
    reader: Any,
) -> Tuple[List[Dict[str, str]], List[str]]:
    fonts: List[Dict[str, str]] = []
    errors: List[str] = []
    seen_keys: Set[Tuple[str, str, str, str]] = set()
    seen_objects: Set[int] = set()
    try:
        pages = list(reader.pages)
    except Exception as exc:  # noqa: BLE001
        return fonts, [f"cannot read page tree: {type(exc).__name__}: {exc}"]
    for page in pages:
        try:
            resources = _page_resources(page)
        except Exception as exc:  # noqa: BLE001
            errors.append(
                f"cannot resolve page resources: {type(exc).__name__}: {exc}"
            )
            continue
        if resources is not None:
            _collect_fonts_from_resources(
                resources, fonts, seen_keys, seen_objects, errors
            )
    return fonts, errors


def _parse_pdffonts(output: str) -> List[Dict[str, str]]:
    lines = output.splitlines()
    header_index: Optional[int] = None
    for index, line in enumerate(lines):
        if line.strip().startswith("name") and "emb" in line and "object ID" in line:
            header_index = index
            break
    if header_index is None:
        return []

    header = lines[header_index]
    columns = ["name", "type", "encoding", "emb", "sub", "uni", "object ID"]
    positions: List[int] = []
    search_from = 0
    for column in columns:
        position = header.find(column, search_from)
        if position < 0:
            return []
        positions.append(position)
        search_from = position + len(column)

    rows: List[Dict[str, str]] = []
    for line in lines[header_index + 2 :]:
        if not line.strip():
            continue
        row: Dict[str, str] = {}
        for index, column in enumerate(columns):
            start = positions[index]
            end = positions[index + 1] if index + 1 < len(positions) else len(line)
            row[column] = line[start:end].strip()
        rows.append(row)
    return rows


def _read_pdffonts(
    pdf: Path,
) -> Tuple[Optional[List[Dict[str, str]]], List[str]]:
    exe = shutil.which("pdffonts")
    if not exe:
        return None, ["pdffonts not available"]
    try:
        proc = subprocess.run(
            [exe, str(pdf)],
            capture_output=True,
            timeout=_PDFFONTS_TIMEOUT_SECONDS,
            shell=False,
        )
    except Exception as exc:  # noqa: BLE001 - auxiliary tool
        return None, [f"pdffonts failed: {type(exc).__name__}: {exc}"]
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return None, [f"pdffonts exited {proc.returncode}: {err[:200]}"]
    rows = _parse_pdffonts(proc.stdout.decode("utf-8", errors="replace"))
    if not rows:
        return [], ["pdffonts reported no fonts"]
    names = [row.get("name") or "?" for row in rows]
    return rows, [f"pdffonts: {len(rows)} font(s): {', '.join(names)}"]


def _fonts_from_pdffonts(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    fonts: List[Dict[str, str]] = []
    for row in rows:
        name = row.get("name") or "unknown"
        fonts.append(
            {
                "name": name,
                "base_font": name,
                "subtype": row.get("type") or "",
                "encoding": row.get("encoding") or "",
                "embedded": "yes" if row.get("emb", "no").lower() == "yes" else "no",
                "to_unicode": "yes" if row.get("uni", "no").lower() == "yes" else "no",
            }
        )
    return fonts


def verify_fonts(pdf: Path) -> FontCheck:
    """Check font embedding and ToUnicode presence for a PDF."""
    pdf = Path(pdf)
    check = FontCheck()

    if not pdf.exists():
        check.status = CheckStatus.FAIL.value
        check.issues.append(f"file not found: {pdf}")
        return check

    pdffonts_rows, pdffonts_notes = _read_pdffonts(pdf)
    check.notes.extend(pdffonts_notes)

    try:
        reader = PdfReader(str(pdf), strict=False)
    except Exception as exc:  # noqa: BLE001
        check.issues.append(
            f"cannot open pdf for font inspection: {type(exc).__name__}: {exc}"
        )
        check.status = CheckStatus.FAIL.value
        return check

    try:
        if bool(reader.is_encrypted):
            check.issues.append("pdf is encrypted")
            check.status = CheckStatus.FAIL.value
            return check
    except Exception:  # noqa: BLE001
        pass

    check.notes.append("font inspection source: pypdf")
    fonts, inspect_errors = _collect_fonts_pypdf(reader)
    for error in inspect_errors:
        check.notes.append(error)

    if not fonts:
        if pdffonts_rows:
            fonts = _fonts_from_pdffonts(pdffonts_rows)
            check.notes.append(
                "pypdf found no fonts; using pdffonts rows as fallback"
            )
        else:
            check.status = CheckStatus.SKIPPED.value
            check.notes.append("no fonts")
            return check
    elif pdffonts_rows is not None and len(pdffonts_rows) != len(fonts):
        check.notes.append(
            f"font count differs: pdffonts={len(pdffonts_rows)}, pypdf={len(fonts)}"
        )

    check.fonts = fonts

    for font in fonts:
        name = font.get("base_font") or font.get("name") or "unknown"
        subtype = font.get("subtype", "")
        embedded = font.get("embedded") == "yes"
        to_unicode = font.get("to_unicode") == "yes"
        standard = _is_standard_14(name)

        if not embedded:
            if standard:
                check.notes.append(f"standard font {name} not embedded")
            else:
                check.issues.append(f"font {name} not embedded")

        if not to_unicode:
            if _normalize_subtype(subtype) == "Type3":
                check.notes.append(f"Type3 font {name} has no ToUnicode")
            elif standard and not embedded:
                check.notes.append(
                    f"standard font {name} has no ToUnicode (not required)"
                )
            else:
                check.issues.append(f"font {name} missing ToUnicode")

    unique_names = sorted(
        {font.get("base_font") or font.get("name") or "unknown" for font in fonts}
    )
    check.notes.append(
        f"fonts: {len(fonts)} unique resource(s), names={', '.join(unique_names)}"
    )

    if check.issues:
        check.status = CheckStatus.PARTIAL.value
    else:
        check.status = CheckStatus.PASS.value
    return check
