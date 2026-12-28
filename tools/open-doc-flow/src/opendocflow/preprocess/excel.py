"""Excel (.xlsx) preprocessing, content manifest and row-height unclip repair."""
from __future__ import annotations

import math
import posixpath
import re
import unicodedata
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lxml import etree

from ..errors import CorruptDocumentError
from ..models import (
    ContentManifest,
    ConvertOptions,
    DetectedFormat,
    Mode,
    PreprocessOutcome,
    RepairRecord,
)

MAX_MARKER_LEN = 120
MAX_REQUIRED = 16
MAX_EXCLUDED = 30

DEFAULT_COL_WIDTH = 8.43
DEFAULT_FONT_SIZE = 11.0
DEFAULT_ROW_HEIGHT = 15.0

_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

_WHITESPACE_RE = re.compile(r"\s+")
_CELL_REF_RE = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")
_CHART_REF_RE = re.compile(
    r"(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_.\-]*))!"
    r"\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?"
)
_COL_RE = re.compile(r"^[A-Za-z]{1,3}$")
_TEXTUAL_RE = re.compile(r"[A-Za-z\u4e00-\u9fff]")


def _local(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _attr(elem: etree._Element, name: str) -> Optional[str]:
    value = elem.get(name)
    if value is not None:
        return value
    for key, val in elem.attrib.items():
        if isinstance(key, str) and _local(key) == name:
            return val
    return None


def _bool_val(value: Optional[str]) -> bool:
    if value is None:
        return False
    return value.strip().lower() in ("1", "true", "yes", "on")


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _marker(text: str) -> str:
    value = _normalize_text(text)
    if len(value) > MAX_MARKER_LEN:
        value = value[:MAX_MARKER_LEN].rstrip()
    return value


def _children(elem: Optional[etree._Element], name: str) -> List[etree._Element]:
    if elem is None:
        return []
    return [child for child in elem if _local(child.tag) == name]


def _first_child(elem: Optional[etree._Element], name: str) -> Optional[etree._Element]:
    children = _children(elem, name)
    return children[0] if children else None


def _open_zip(source: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptDocumentError(f"无法打开 Excel 压缩包 {source.name}: {exc}") from exc


def _member_index(zf: zipfile.ZipFile) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        norm = info.filename.replace("\\", "/").lstrip("/")
        index[norm.lower()] = info.filename
    return index


def _read_xml(zf: zipfile.ZipFile, member: str, label: str) -> etree._Element:
    try:
        data = zf.read(member)
    except (KeyError, zipfile.BadZipFile, zlib.error, OSError) as exc:
        raise CorruptDocumentError(f"读取 {label} 失败: {exc}") from exc
    try:
        return etree.fromstring(data)
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise CorruptDocumentError(f"解析 {label} XML 失败: {exc}") from exc


def _rel_id(elem: etree._Element) -> Optional[str]:
    rid = elem.get(f"{{{_REL_NS}}}id")
    if rid:
        return rid
    for key, val in elem.attrib.items():
        if isinstance(key, str) and key.endswith("}id") and "relationships" in key:
            return val
    return elem.get("id")


def _col_to_index(letters: str) -> int:
    value = 0
    for ch in letters.upper():
        if "A" <= ch <= "Z":
            value = value * 26 + (ord(ch) - ord("A") + 1)
    return value


def _cell_ref(ref: str) -> Optional[Tuple[int, int]]:
    match = _CELL_REF_RE.match(ref.strip())
    if not match:
        return None
    col = _col_to_index(match.group(1))
    row = int(match.group(2))
    if col <= 0 or row <= 0:
        return None
    return row, col


def _parse_rect(ref: str) -> Optional[Tuple[int, int, int, int]]:
    text = ref.strip().replace("$", "")
    if ":" in text:
        left, right = text.split(":", 1)
        pos_a = _cell_ref(left)
        pos_b = _cell_ref(right)
        if pos_a and pos_b:
            r1, c1 = pos_a
            r2, c2 = pos_b
            return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)
        if _COL_RE.match(left) and _COL_RE.match(right):
            c1 = _col_to_index(left)
            c2 = _col_to_index(right)
            return 1, min(c1, c2), 1048576, max(c1, c2)
        if left.isdigit() and right.isdigit():
            r1 = int(left)
            r2 = int(right)
            return min(r1, r2), 1, max(r1, r2), 16384
        return None
    pos = _cell_ref(text)
    if not pos:
        return None
    r, c = pos
    return r, c, r, c


def _rect_contains(
    rect: Tuple[int, int, int, int], row: int, col: int
) -> bool:
    return rect[0] <= row <= rect[2] and rect[1] <= col <= rect[3]


def _split_area_refs(text: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    in_quote = False
    for ch in text:
        if ch == "'":
            in_quote = not in_quote
            buf.append(ch)
        elif ch == "," and not in_quote:
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_area_ref(part: str) -> Tuple[Optional[str], Optional[Tuple[int, int, int, int]]]:
    text = part.strip()
    if text.startswith("="):
        text = text[1:].strip()
    sheet_name: Optional[str] = None
    ref_text = text
    if "!" in text:
        sheet_part, ref_part = text.rsplit("!", 1)
        sheet_part = sheet_part.strip()
        if len(sheet_part) >= 2 and sheet_part[0] == "'" and sheet_part[-1] == "'":
            sheet_part = sheet_part[1:-1].replace("''", "'")
        sheet_name = sheet_part
        ref_text = ref_part.strip()
    rect = _parse_rect(ref_text)
    return sheet_name, rect


def _parse_area_refs(text: str) -> List[Tuple[Optional[str], Tuple[int, int, int, int]]]:
    refs: List[Tuple[Optional[str], Tuple[int, int, int, int]]] = []
    for part in _split_area_refs(text):
        sheet_name, rect = _parse_area_ref(part)
        if rect is not None:
            refs.append((sheet_name, rect))
    return refs


def _resolve_target(base_dir: str, target: str) -> str:
    target = target.replace("\\", "/")
    if target.startswith("/"):
        resolved = target.lstrip("/")
    else:
        resolved = posixpath.normpath(posixpath.join(base_dir or "", target))
    return resolved.lstrip("/").lower()


def _find_member(index: Dict[str, str], exact: str) -> Optional[str]:
    key = exact.replace("\\", "/").lstrip("/").lower()
    if key in index:
        return index[key]
    suffix = "/" + key
    for norm in index:
        if norm == key or norm.endswith(suffix):
            return index[norm]
    return None


def _parse_rels(root: Optional[etree._Element]) -> Dict[str, str]:
    rels: Dict[str, str] = {}
    if root is None:
        return rels
    for rel in root:
        if _local(rel.tag) != "Relationship":
            continue
        rid = _attr(rel, "Id")
        target = _attr(rel, "Target")
        if rid and target:
            rels[rid] = target
    return rels


def _parse_workbook(
    zf: zipfile.ZipFile, index: Dict[str, str]
) -> Tuple[Dict[str, Any], etree._Element]:
    workbook_member = _find_member(index, "xl/workbook.xml")
    if not workbook_member:
        workbook_member = _find_member(index, "workbook.xml")
    if not workbook_member:
        raise CorruptDocumentError("Excel 工作簿缺少 workbook.xml")

    norm_member = workbook_member.replace("\\", "/").lstrip("/").lower()
    base_dir = posixpath.dirname(norm_member)
    base_name = posixpath.basename(norm_member)
    rels_norm = posixpath.join(
        base_dir, "_rels", base_name + ".rels"
    ).lower()
    rels_member = index.get(rels_norm)
    rels_root = (
        _read_xml(zf, rels_member, rels_member) if rels_member else None
    )
    rels = _parse_rels(rels_root)

    wb_root = _read_xml(zf, workbook_member, workbook_member)
    sheets_el = _first_child(wb_root, "sheets")
    sheets: List[Dict[str, Any]] = []
    for pos, sheet_el in enumerate(_children(sheets_el, "sheet"), start=1):
        name = _attr(sheet_el, "name") or f"Sheet{pos}"
        state = (_attr(sheet_el, "state") or "visible").strip()
        rid = _rel_id(sheet_el)
        target = rels.get(rid) if rid else None
        member = None
        if target:
            resolved = _resolve_target(base_dir, target)
            member = index.get(resolved)
        if member is None:
            fallback = index.get(
                posixpath.join(
                    base_dir, "worksheets", f"sheet{pos}.xml"
                ).lower()
            )
            member = fallback
        if member is None:
            raise CorruptDocumentError(
                f"工作表 {name} 的 XML 部件缺失"
            )
        sheets.append(
            {
                "name": name,
                "state": state,
                "member": member,
                "hidden": state.lower() in ("hidden", "veryhidden"),
            }
        )

    print_areas: Dict[int, List[Tuple[int, int, int, int]]] = {}
    defined_names = _first_child(wb_root, "definedNames")
    for dn in _children(defined_names, "definedName"):
        name = _attr(dn, "name") or ""
        lower_name = name.lower()
        if "print_area" not in lower_name and "打印区域" not in name:
            continue
        refs = _parse_area_refs(dn.text or "")
        if not refs:
            continue
        local_id_raw = _attr(dn, "localSheetId")
        local_idx: Optional[int] = None
        if local_id_raw is not None:
            try:
                candidate = int(local_id_raw)
                if 0 <= candidate < len(sheets):
                    local_idx = candidate
            except ValueError:
                local_idx = None
        if local_idx is not None:
            for _, rect in refs:
                print_areas.setdefault(local_idx, []).append(rect)
            continue
        for sheet_name, rect in refs:
            if not sheet_name:
                continue
            for idx, sheet in enumerate(sheets):
                if sheet["name"].strip().lower() == sheet_name.strip().lower():
                    print_areas.setdefault(idx, []).append(rect)
                    break

    info = {"base_dir": base_dir, "sheets": sheets, "print_areas": print_areas}
    return info, wb_root


def _rich_text(elem: Optional[etree._Element]) -> str:
    if elem is None:
        return ""
    parts: List[str] = []
    for child in elem:
        name = _local(child.tag)
        if name == "t":
            parts.append(child.text or "")
        elif name == "r":
            for grand in child:
                if _local(grand.tag) == "t":
                    parts.append(grand.text or "")
        elif name == "is":
            parts.append(_rich_text(child))
    return "".join(parts)


def _parse_shared_strings(
    zf: zipfile.ZipFile, index: Dict[str, str]
) -> List[str]:
    member = _find_member(index, "xl/sharedStrings.xml")
    if not member:
        member = _find_member(index, "sharedStrings.xml")
    if not member:
        return []
    root = _read_xml(zf, member, member)
    return [_rich_text(si) for si in _children(root, "si")]


def _parse_styles(zf: zipfile.ZipFile, index: Dict[str, str]) -> List[Dict[str, Any]]:
    member = _find_member(index, "xl/styles.xml")
    if not member:
        member = _find_member(index, "styles.xml")
    if not member:
        return []
    root = _read_xml(zf, member, member)

    fonts_sizes: List[float] = []
    fonts_el = _first_child(root, "fonts")
    for font in _children(fonts_el, "font"):
        size = DEFAULT_FONT_SIZE
        for child in font:
            if _local(child.tag) == "sz":
                raw = _attr(child, "val")
                if raw is not None:
                    try:
                        parsed = float(raw)
                        if parsed > 0:
                            size = parsed
                    except ValueError:
                        pass
        fonts_sizes.append(size)

    cell_xfs: List[Dict[str, Any]] = []
    xfs_el = _first_child(root, "cellXfs")
    for xf in _children(xfs_el, "xf"):
        font_id_raw = _attr(xf, "fontId")
        try:
            font_id = int(font_id_raw) if font_id_raw is not None else 0
        except ValueError:
            font_id = 0
        if 0 <= font_id < len(fonts_sizes):
            font_size = fonts_sizes[font_id]
        elif fonts_sizes:
            font_size = fonts_sizes[0]
        else:
            font_size = DEFAULT_FONT_SIZE
        wrap = False
        for child in xf:
            if _local(child.tag) == "alignment":
                wrap = _bool_val(_attr(child, "wrapText"))
        cell_xfs.append({"font_size": font_size, "wrap": wrap})
    return cell_xfs


def _style_at(styles: Sequence[Dict[str, Any]], style_idx: int) -> Dict[str, Any]:
    if styles and 0 <= style_idx < len(styles):
        return styles[style_idx]
    if styles:
        return styles[0]
    return {"font_size": DEFAULT_FONT_SIZE, "wrap": False}


def _cell_text(cell_el: etree._Element, shared: Sequence[str]) -> str:
    cell_type = (_attr(cell_el, "t") or "n").strip()
    if cell_type == "s":
        v_el = _first_child(cell_el, "v")
        raw = (v_el.text or "").strip() if v_el is not None else ""
        try:
            idx = int(raw)
        except ValueError:
            return ""
        return shared[idx] if 0 <= idx < len(shared) else ""
    if cell_type == "inlineStr":
        is_el = _first_child(cell_el, "is")
        return _rich_text(is_el)
    v_el = _first_child(cell_el, "v")
    raw = v_el.text if v_el is not None and v_el.text is not None else ""
    if cell_type == "b":
        lowered = raw.strip().lower()
        if lowered in ("1", "true"):
            return "TRUE"
        if lowered in ("0", "false"):
            return "FALSE"
        return raw
    return raw


def _parse_sheet(
    root: etree._Element,
    shared: Sequence[str],
    styles: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    col_ranges: List[Tuple[int, int, Optional[float], bool]] = []
    for cols_el in _children(root, "cols"):
        for col_el in _children(cols_el, "col"):
            min_raw = _attr(col_el, "min")
            max_raw = _attr(col_el, "max")
            try:
                min_col = int(min_raw) if min_raw is not None else 0
                max_col = int(max_raw) if max_raw is not None else min_col
            except ValueError:
                continue
            if min_col <= 0 or max_col < min_col:
                continue
            width_raw = _attr(col_el, "width")
            width: Optional[float] = None
            if width_raw is not None:
                try:
                    parsed_width = float(width_raw)
                    if parsed_width > 0:
                        width = parsed_width
                except ValueError:
                    width = None
            hidden = _bool_val(_attr(col_el, "hidden"))
            col_ranges.append((min_col, max_col, width, hidden))

    rows: Dict[int, Dict[str, Any]] = {}
    cells: List[Dict[str, Any]] = []
    sheet_data = _first_child(root, "sheetData")
    prev_row = 0
    for row_el in _children(sheet_data, "row"):
        row_raw = _attr(row_el, "r")
        try:
            row_idx = int(row_raw) if row_raw is not None else prev_row + 1
        except ValueError:
            row_idx = prev_row + 1
        prev_row = row_idx
        ht_raw = _attr(row_el, "ht")
        ht: Optional[float] = None
        if ht_raw is not None:
            try:
                ht = float(ht_raw)
            except ValueError:
                ht = None
        hidden = _bool_val(_attr(row_el, "hidden"))
        custom_height = _bool_val(_attr(row_el, "customHeight"))
        rows[row_idx] = {
            "hidden": hidden,
            "ht": ht,
            "custom_height": custom_height,
            "element": row_el,
        }
        prev_col = 0
        for cell_el in _children(row_el, "c"):
            ref = _attr(cell_el, "r")
            pos = _cell_ref(ref) if ref else None
            if pos:
                cell_row, col = pos
            else:
                cell_row, col = row_idx, prev_col + 1
            prev_col = col
            s_raw = _attr(cell_el, "s")
            try:
                style_idx = int(s_raw) if s_raw is not None else 0
            except ValueError:
                style_idx = 0
            text = _cell_text(cell_el, shared)
            if text is not None and text != "":
                cells.append(
                    {
                        "row": cell_row,
                        "col": col,
                        "text": text,
                        "style": style_idx,
                    }
                )

    merges: List[Tuple[int, int, int, int]] = []
    for merges_el in _children(root, "mergeCells"):
        for merge_el in _children(merges_el, "mergeCell"):
            ref = _attr(merge_el, "ref")
            if not ref:
                continue
            rect = _parse_rect(ref)
            if rect:
                merges.append(rect)

    row_breaks = 0
    for rb in _children(root, "rowBreaks"):
        row_breaks += sum(1 for child in rb if _local(child.tag) == "brk")
    col_breaks = 0
    for cb in _children(root, "colBreaks"):
        col_breaks += sum(1 for child in cb if _local(child.tag) == "brk")

    fit_to_page = False
    for sheet_pr in _children(root, "sheetPr"):
        for page_setup_pr in _children(sheet_pr, "pageSetUpPr"):
            if _bool_val(_attr(page_setup_pr, "fitToPage")):
                fit_to_page = True
    for page_setup in _children(root, "pageSetup"):
        if _bool_val(_attr(page_setup, "fitToPage")):
            fit_to_page = True

    return {
        "col_ranges": col_ranges,
        "rows": rows,
        "cells": cells,
        "merges": merges,
        "row_breaks": row_breaks,
        "col_breaks": col_breaks,
        "fit_to_page": fit_to_page,
    }


def _column_info(
    col_ranges: Sequence[Tuple[int, int, Optional[float], bool]], col: int
) -> Tuple[float, bool]:
    width = DEFAULT_COL_WIDTH
    hidden = False
    for min_col, max_col, col_width, col_hidden in col_ranges:
        if min_col <= col <= max_col:
            if col_width is not None:
                width = col_width
            hidden = bool(col_hidden)
    return width, hidden


def _row_hidden(rows: Dict[int, Dict[str, Any]], row: int) -> bool:
    info = rows.get(row)
    return bool(info and info.get("hidden"))


def _looks_textual(text: str) -> bool:
    return bool(_TEXTUAL_RE.search(text))


def _overlaps_hidden(value: str, hidden_markers: Sequence[str]) -> bool:
    for other in hidden_markers:
        if not other:
            continue
        if value == other:
            return True
        # Avoid single-character hidden fragments suppressing most markers.
        if len(value) >= 2 and len(other) >= 2 and (
            value in other or other in value
        ):
            return True
    return False


def _select_excel_required(
    candidates: List[str], excluded_preview: Optional[Sequence[str]] = None
) -> List[str]:
    if not candidates:
        return []
    preview = excluded_preview or []
    filtered = [
        text for text in candidates if not _overlaps_hidden(_marker(text), preview)
    ]
    if filtered:
        candidates = filtered
    textual = [text for text in candidates if _looks_textual(text)]
    pool = textual if textual else candidates

    selected: List[str] = []

    def add(raw: str) -> None:
        if len(selected) >= MAX_REQUIRED:
            return
        value = _marker(raw)
        if not value:
            return
        if _overlaps_hidden(value, preview):
            return
        for existing in selected:
            if value == existing or value in existing or existing in value:
                return
        selected.append(value)

    total = len(pool)
    if total == 0:
        return selected

    index_order: List[int] = []
    for idx in (0, 1, 2):
        if idx < total:
            index_order.append(idx)
    for idx in (total // 3, (2 * total) // 3):
        if 0 <= idx < total:
            index_order.append(idx)
    for offset in (1, 2, 3):
        idx = total - offset
        if idx >= 0:
            index_order.append(idx)

    for idx in index_order:
        add(pool[idx])

    longest = sorted(
        range(total), key=lambda i: len(pool[i]), reverse=True
    )[:2]
    for idx in longest:
        add(pool[idx])

    for text in pool:
        if len(selected) >= MAX_REQUIRED:
            break
        add(text)
    return selected


def _select_excluded(
    candidates: List[str], required: List[str], limit: int
) -> List[str]:
    excluded: List[str] = []
    for raw in candidates:
        value = _marker(raw)
        if not value:
            continue
        if any(
            value == req or value in req or req in value for req in required
        ):
            continue
        if any(value == existing for existing in excluded):
            continue
        excluded.append(value)
        if len(excluded) >= limit:
            break
    return excluded


def _collect_chart_visible(
    zf: zipfile.ZipFile,
    index: Dict[str, str],
    sheet_cells: Dict[str, Dict[Tuple[int, int], str]],
) -> set:
    """Collect text values rendered by charts (labels, titles, cached values).

    Hidden sheets are used as chart data sources; their labels legitimately
    appear in a visible chart, so they must not be treated as leaked hidden
    content.
    """
    visible: set = set()
    for norm_name in sorted(index.keys()):
        if not (
            norm_name.startswith("xl/charts/")
            or norm_name.startswith("xl/drawings/")
        ):
            continue
        if not norm_name.endswith(".xml"):
            continue
        member = index[norm_name]
        try:
            root = _read_xml(zf, member, member)
        except CorruptDocumentError:
            continue
        for el in root.iter():
            if _local(el.tag) in ("t", "v") and el.text:
                value = _normalize_text(el.text)
                if value:
                    visible.add(value)
        try:
            raw = etree.tostring(root, encoding="unicode")
        except Exception:  # noqa: BLE001
            continue
        for match in _CHART_REF_RE.finditer(raw):
            sheet_name = (match.group(1) or match.group(2) or "").replace("''", "'")
            cells = sheet_cells.get(sheet_name) or sheet_cells.get(
                sheet_name.lower()
            )
            if not cells:
                continue
            c1 = _col_to_index(match.group(3))
            r1 = int(match.group(4))
            if match.group(5) and match.group(6):
                c2 = _col_to_index(match.group(5))
                r2 = int(match.group(6))
            else:
                c2, r2 = c1, r1
            if c1 > c2:
                c1, c2 = c2, c1
            if r1 > r2:
                r1, r2 = r2, r1
            if (c2 - c1 + 1) * (r2 - r1 + 1) > 20000:
                continue
            for (row, col), value in cells.items():
                if r1 <= row <= r2 and c1 <= col <= c2:
                    visible.add(value)
    return visible


def build_excel_manifest(source: Path) -> ContentManifest:
    source = Path(source)
    with _open_zip(source) as zf:
        index = _member_index(zf)
        workbook_info, _ = _parse_workbook(zf, index)
        sheets = workbook_info["sheets"]
        print_areas = workbook_info["print_areas"]
        shared = _parse_shared_strings(zf, index)
        styles = _parse_styles(zf, index)

        parsed_sheets: List[Tuple[int, Dict[str, Any], Dict[str, Any]]] = []
        sheet_cells: Dict[str, Dict[Tuple[int, int], str]] = {}
        text_chars = 0
        hidden_sheet_count = 0
        hidden_sheet_names: List[str] = []
        has_print_area = False
        total_row_breaks = 0
        total_col_breaks = 0
        fit_to_page_sheets = 0

        for idx, sheet in enumerate(sheets):
            root = _read_xml(zf, sheet["member"], sheet["member"])
            parsed = _parse_sheet(root, shared, styles)
            parsed_sheets.append((idx, sheet, parsed))
            areas = print_areas.get(idx, [])
            if areas:
                has_print_area = True
            total_row_breaks += parsed["row_breaks"]
            total_col_breaks += parsed["col_breaks"]
            if parsed["fit_to_page"]:
                fit_to_page_sheets += 1
            if sheet["hidden"]:
                hidden_sheet_count += 1
                hidden_sheet_names.append(sheet["name"])
            cell_map: Dict[Tuple[int, int], str] = {}
            for cell in parsed["cells"]:
                normalized = _normalize_text(cell["text"])
                if normalized:
                    cell_map[(cell["row"], cell["col"])] = normalized
            sheet_cells[sheet["name"]] = cell_map
            sheet_cells.setdefault(sheet["name"].lower(), cell_map)

        chart_visible = _collect_chart_visible(zf, index, sheet_cells)

        visible_candidates: List[str] = []
        excluded_candidates: List[str] = []
        chart_visible_hidden_cells = 0

        for idx, sheet, parsed in parsed_sheets:
            areas = print_areas.get(idx, [])
            rows = parsed["rows"]
            col_ranges = parsed["col_ranges"]
            for cell in parsed["cells"]:
                normalized = _normalize_text(cell["text"])
                if not normalized:
                    continue
                _, col_hidden = _column_info(col_ranges, cell["col"])
                row_hidden = _row_hidden(rows, cell["row"])
                in_area = True
                if areas:
                    in_area = any(
                        _rect_contains(rect, cell["row"], cell["col"])
                        for rect in areas
                    )
                if sheet["hidden"] or row_hidden or col_hidden or not in_area:
                    if normalized in chart_visible:
                        chart_visible_hidden_cells += 1
                    else:
                        excluded_candidates.append(normalized)
                else:
                    visible_candidates.append(normalized)
                    text_chars += len(normalized)

        excluded_preview: List[str] = []
        for raw in excluded_candidates:
            marker = _marker(raw)
            if marker and marker not in excluded_preview:
                excluded_preview.append(marker)
            if len(excluded_preview) >= 300:
                break
        required = _select_excel_required(visible_candidates, excluded_preview)
        excluded = _select_excluded(excluded_candidates, required, MAX_EXCLUDED)

        layout_hints: Dict[str, Any] = {
            "sheet_count": len(sheets),
            "hidden_sheets": hidden_sheet_count,
            "hidden_sheet_count": hidden_sheet_count,
            "hidden_sheet_names": hidden_sheet_names,
            "has_print_area": has_print_area,
            "manual_row_breaks": total_row_breaks,
            "manual_col_breaks": total_col_breaks,
            "row_breaks": total_row_breaks,
            "col_breaks": total_col_breaks,
            "manual_breaks": total_row_breaks + total_col_breaks,
            "fit_to_page_sheets": fit_to_page_sheets,
            "fit_to_page": fit_to_page_sheets > 0,
            "chart_visible_values": len(chart_visible),
            "chart_visible_hidden_cells": chart_visible_hidden_cells,
        }
        notes: List[str] = []
        if chart_visible_hidden_cells:
            notes.append(
                f"{chart_visible_hidden_cells} hidden-sheet cell(s) are displayed via charts"
            )
        if not required:
            notes.append("未发现可见且打印区内的文本标记")
        return ContentManifest(
            kind="excel",
            required_markers=required,
            excluded_markers=excluded,
            layout_hints=layout_hints,
            text_chars=text_chars,
            notes=notes,
        )


def _char_units(ch: str) -> float:
    if ord(ch) < 128:
        return 1.0
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2.0
    return 1.0


def _estimate_lines(text: str, width_units: float) -> int:
    available = max(float(width_units or 0.0), 1.0)
    total_lines = 0
    for segment in text.split("\n"):
        units = sum(_char_units(ch) for ch in segment)
        if units <= 0:
            total_lines += 1
        else:
            total_lines += max(1, int(math.ceil(units / available)))
    return max(1, total_lines)


def _format_number(value: float) -> str:
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _remove_attr(elem: etree._Element, name: str) -> None:
    for key in list(elem.attrib.keys()):
        if isinstance(key, str) and _local(key) == name:
            del elem.attrib[key]


def _write_modified_zip(
    source: Path, target: Path, modified: Dict[str, bytes]
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    try:
        zin = zipfile.ZipFile(source, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptDocumentError(
            f"无法打开 Excel 压缩包 {source.name}: {exc}"
        ) from exc
    try:
        with zin, zipfile.ZipFile(
            tmp, "w", compression=zipfile.ZIP_DEFLATED
        ) as zout:
            for info in zin.infolist():
                if info.filename in modified:
                    data = modified[info.filename]
                elif info.is_dir():
                    data = b""
                else:
                    try:
                        data = zin.read(info.filename)
                    except (KeyError, zipfile.BadZipFile, zlib.error, OSError) as exc:
                        raise CorruptDocumentError(
                            f"读取压缩包成员 {info.filename} 失败: {exc}"
                        ) from exc
                zout.writestr(
                    info.filename, data, compress_type=zipfile.ZIP_DEFLATED
                )
        tmp.replace(target)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _qname_like(root: etree._Element, local: str) -> str:
    tag = root.tag if isinstance(root.tag, str) else ""
    if tag.startswith("{") and "}" in tag:
        return tag.split("}", 1)[0] + "}" + local
    return local


def _ensure_cols_element(root: etree._Element) -> etree._Element:
    cols_el = _first_child(root, "cols")
    if cols_el is not None:
        return cols_el
    cols_el = etree.Element(_qname_like(root, "cols"))
    sheet_data = _first_child(root, "sheetData")
    if sheet_data is not None and sheet_data.getparent() is root:
        root.insert(list(root).index(sheet_data), cols_el)
    else:
        root.append(cols_el)
    return cols_el


def _apply_column_widths(root: etree._Element, col_widths: Dict[int, float]) -> None:
    if not col_widths:
        return
    cols_el = _ensure_cols_element(root)
    existing: List[Tuple[int, int, Dict[str, str]]] = []
    for col_el in list(_children(cols_el, "col")):
        attrs = dict(col_el.attrib)
        try:
            mn = int(_attr(col_el, "min") or 1)
            mx = int(_attr(col_el, "max") or mn)
        except ValueError:
            cols_el.remove(col_el)
            continue
        existing.append((mn, mx, attrs))
        cols_el.remove(col_el)

    result: List[Tuple[int, int, Dict[str, str]]] = []
    covered = set()
    for mn, mx, attrs in existing:
        cuts = sorted(c for c in col_widths if mn <= c <= mx)
        if not cuts:
            result.append((mn, mx, attrs))
            continue
        start = mn
        old_raw = attrs.get("width")
        try:
            old_width = float(old_raw) if old_raw else DEFAULT_COL_WIDTH
        except (TypeError, ValueError):
            old_width = DEFAULT_COL_WIDTH
        for c in cuts:
            if start <= c - 1:
                result.append((start, c - 1, attrs))
            new_attrs = dict(attrs)
            new_attrs["min"] = str(c)
            new_attrs["max"] = str(c)
            new_attrs["width"] = _format_number(
                max(old_width, float(col_widths[c]))
            )
            new_attrs["bestFit"] = "1"
            new_attrs["customWidth"] = "1"
            result.append((c, c, new_attrs))
            covered.add(c)
            start = c + 1
        if start <= mx:
            result.append((start, mx, attrs))
    for c, width in sorted(col_widths.items()):
        if c in covered:
            continue
        result.append(
            (
                c,
                c,
                {
                    "min": str(c),
                    "max": str(c),
                    "width": _format_number(max(DEFAULT_COL_WIDTH, float(width))),
                    "bestFit": "1",
                    "customWidth": "1",
                },
            )
        )
    result.sort(key=lambda item: item[0])
    col_tag = _qname_like(root, "col")
    for mn, mx, attrs in result:
        el = etree.Element(col_tag)
        for key, value in attrs.items():
            el.set(key, value)
        el.set("min", str(mn))
        el.set("max", str(mx))
        cols_el.append(el)


def _repair_unclip(
    source: Path, workdir: Path
) -> Tuple[Optional[Path], List[RepairRecord], List[str]]:
    records: List[RepairRecord] = []
    modified: Dict[str, bytes] = {}

    with _open_zip(source) as zf:
        index = _member_index(zf)
        workbook_info, _ = _parse_workbook(zf, index)
        sheets = workbook_info["sheets"]
        shared = _parse_shared_strings(zf, index)
        styles = _parse_styles(zf, index)

        for sheet in sheets:
            if sheet["hidden"]:
                continue
            root = _read_xml(zf, sheet["member"], sheet["member"])
            parsed = _parse_sheet(root, shared, styles)
            rows = parsed["rows"]
            col_ranges = parsed["col_ranges"]
            merges = parsed["merges"]

            row_plans: Dict[int, Dict[str, Any]] = {}
            col_plans: Dict[int, float] = {}
            row_cols: Dict[int, List[int]] = {}
            for item in parsed["cells"]:
                if item["text"] and item["text"].strip():
                    row_cols.setdefault(item["row"], []).append(item["col"])
            for cols in row_cols.values():
                cols.sort()

            def plan_for(row_idx: int) -> Dict[str, Any]:
                if row_idx not in row_plans:
                    info = rows.get(row_idx, {})
                    ht = info.get("ht")
                    row_plans[row_idx] = {
                        "row_info": info,
                        "row_element": info.get("element"),
                        "old_ht": ht if ht is not None else DEFAULT_ROW_HEIGHT,
                        "merged": False,
                        "normal": False,
                        "merged_required": 0.0,
                        "normal_required": 0.0,
                    }
                return row_plans[row_idx]

            for cell in parsed["cells"]:
                row_idx = cell["row"]
                col_idx = cell["col"]
                if _row_hidden(rows, row_idx):
                    continue
                text = cell["text"]
                if not text or not text.strip():
                    continue

                rect = None
                for merge in merges:
                    if _rect_contains(merge, row_idx, col_idx):
                        rect = merge
                        break
                is_merged = bool(
                    rect and (rect[0] != rect[2] or rect[1] != rect[3])
                )
                if rect and not is_merged:
                    rect = None
                if is_merged and rect is not None:
                    if (row_idx, col_idx) != (rect[0], rect[1]):
                        continue
                    c1, c2 = rect[1], rect[3]
                    col_hidden = any(
                        _column_info(col_ranges, c)[1]
                        for c in range(c1, c2 + 1)
                    )
                    if col_hidden:
                        continue
                    width_units = sum(
                        _column_info(col_ranges, c)[0]
                        for c in range(c1, c2 + 1)
                    )
                else:
                    _, col_hidden = _column_info(col_ranges, col_idx)
                    if col_hidden:
                        continue
                    width_units = _column_info(col_ranges, col_idx)[0]

                style_info = _style_at(styles, cell["style"])
                font_size = float(style_info["font_size"] or DEFAULT_FONT_SIZE)
                if not style_info["wrap"]:
                    if is_merged:
                        continue
                    lines = text.splitlines() or [text]
                    longest_units = max(
                        sum(_char_units(ch) for ch in line) for line in lines
                    )
                    font_scale = font_size / DEFAULT_FONT_SIZE
                    needed_width = longest_units * font_scale + 1.5
                    if needed_width <= width_units + 0.5 or needed_width > 80.0:
                        continue
                    # Overflow into empty columns to the right is fine; only
                    # widen when a non-empty cell blocks the overflow.
                    occupied_cols = row_cols.get(row_idx, [])
                    right_cols = [c for c in occupied_cols if c > col_idx]
                    if not right_cols:
                        continue
                    next_col = right_cols[0]
                    capacity = width_units
                    for gap_col in range(col_idx + 1, next_col):
                        gap_width, gap_hidden = _column_info(
                            col_ranges, gap_col
                        )
                        if not gap_hidden:
                            capacity += gap_width
                    if needed_width > capacity + 0.5:
                        col_plans[col_idx] = max(
                            col_plans.get(col_idx, 0.0), needed_width
                        )
                    continue
                lines = _estimate_lines(text, width_units)
                required_height = lines * font_size * 1.35 + 2.0

                info = rows.get(row_idx)
                if not info:
                    continue
                if is_merged:
                    current_ht = info.get("ht")
                    old_ht = (
                        current_ht if current_ht is not None else DEFAULT_ROW_HEIGHT
                    )
                    if required_height <= old_ht + 0.5:
                        continue
                    plan = plan_for(row_idx)
                    plan["merged"] = True
                    plan["merged_required"] = max(
                        plan["merged_required"], required_height
                    )
                    if current_ht is not None:
                        plan["old_ht"] = current_ht
                else:
                    ht = info.get("ht")
                    if ht is None or not info.get("custom_height"):
                        continue
                    if required_height <= ht + 0.5:
                        continue
                    plan = plan_for(row_idx)
                    plan["normal"] = True
                    plan["normal_required"] = max(
                        plan["normal_required"], required_height
                    )
                    plan["old_ht"] = ht

            changed = False
            for row_idx in sorted(row_plans):
                plan = row_plans[row_idx]
                row_element = plan["row_element"]
                if row_element is None:
                    continue
                if plan["merged"]:
                    new_ht = max(
                        plan["merged_required"], plan["normal_required"]
                    )
                    old_ht = plan["old_ht"]
                    if new_ht <= old_ht + 0.5:
                        continue
                    row_element.set("ht", _format_number(new_ht))
                    row_element.set("customHeight", "1")
                    detail = (
                        f"sheet={sheet['name']!r} row={row_idx} "
                        f"old_ht={_format_number(old_ht)} "
                        f"new_ht={_format_number(new_ht)}"
                    )
                    records.append(
                        RepairRecord(
                            rule="excel_unclip_row_height",
                            detail=detail,
                            members=[sheet["member"]],
                        )
                    )
                    changed = True
                elif plan["normal"]:
                    old_ht = plan["old_ht"]
                    _remove_attr(row_element, "ht")
                    _remove_attr(row_element, "customHeight")
                    detail = (
                        f"sheet={sheet['name']!r} row={row_idx} "
                        f"old_ht={_format_number(old_ht)} new_ht=auto"
                    )
                    records.append(
                        RepairRecord(
                            rule="excel_unclip_row_height",
                            detail=detail,
                            members=[sheet["member"]],
                        )
                    )
                    changed = True

            if col_plans:
                old_widths = {
                    c: _column_info(col_ranges, c)[0] for c in col_plans
                }
                applied = {
                    c: max(old_widths[c], width)
                    for c, width in col_plans.items()
                    if width > old_widths[c] + 0.5
                }
                if applied:
                    _apply_column_widths(root, applied)
                    for c in sorted(applied):
                        detail = (
                            f"sheet={sheet['name']!r} col={c} "
                            f"old_width={_format_number(old_widths[c])} "
                            f"new_width={_format_number(applied[c])}"
                        )
                        records.append(
                            RepairRecord(
                                rule="excel_widen_column",
                                detail=detail,
                                members=[sheet["member"]],
                            )
                        )
                        changed = True

            if changed:
                xml_bytes = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8"
                )
                modified[sheet["member"]] = xml_bytes

    if not modified:
        return None, [], ["parse-friendly: 未发现需要修补的固定行高或列宽裁剪风险"]

    target = workdir / f"{source.stem}.unclip.xlsx"
    _write_modified_zip(source, target, modified)
    notes = [
        f"parse-friendly: 修补 {len(records)} 处文本裁剪风险（行高/列宽），输出副本 {target.name}"
    ]
    return target, records, notes


def preprocess_excel(
    source: Path,
    detected: DetectedFormat,
    workdir: Path,
    options: ConvertOptions,
) -> PreprocessOutcome:
    source = Path(source)
    fmt = (detected.fmt or "").lower() if detected else ""
    is_xlsx = source.suffix.lower() == ".xlsx" or fmt == "xlsx"
    if not is_xlsx:
        manifest = ContentManifest(
            kind="excel",
            notes=["非 xlsx 输入，跳过 Excel XML manifest 解析"],
        )
        return PreprocessOutcome(
            path=source,
            manifest=manifest,
            family="calc",
            repairs=[],
            warnings=[],
            notes=["非 xlsx 输入，不做预处理改写"],
        )

    manifest = build_excel_manifest(source)
    if options.mode != Mode.PARSE_FRIENDLY:
        return PreprocessOutcome(
            path=source,
            manifest=manifest,
            family="calc",
            repairs=[],
            warnings=[],
            notes=["fidelity: 保持原文件，不修补行高"],
        )

    repaired_path, records, notes = _repair_unclip(source, workdir)
    if repaired_path is None:
        return PreprocessOutcome(
            path=source,
            manifest=manifest,
            family="calc",
            repairs=[],
            warnings=[],
            notes=notes,
        )
    return PreprocessOutcome(
        path=repaired_path,
        manifest=manifest,
        family="calc",
        repairs=records,
        warnings=[],
        notes=notes,
    )
