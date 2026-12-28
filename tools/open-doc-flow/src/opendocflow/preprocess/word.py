"""Word (.docx) preprocessing and content manifest generation."""
from __future__ import annotations

import posixpath
import re
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from lxml import etree

from ..errors import CorruptDocumentError
from ..models import (
    ContentManifest,
    ConvertOptions,
    DetectedFormat,
    Mode,
    PreprocessOutcome,
)

MAX_MARKER_LEN = 120
MAX_REQUIRED = 12
MAX_EXCLUDED = 20

_WHITESPACE_RE = re.compile(r"\s+")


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


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _marker(text: str) -> str:
    value = _normalize_text(text)
    if len(value) > MAX_MARKER_LEN:
        value = value[:MAX_MARKER_LEN].rstrip()
    return value


def _val_enabled(elem: etree._Element) -> bool:
    val = _attr(elem, "val")
    if val is None:
        return True
    return val.strip().lower() not in ("0", "false", "off")


def _open_zip(source: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptDocumentError(f"无法打开 Word 压缩包 {source.name}: {exc}") from exc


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


def _nearest_ancestor(elem: etree._Element, local_name: str) -> Optional[etree._Element]:
    node = elem.getparent()
    while node is not None:
        if _local(node.tag) == local_name:
            return node
        node = node.getparent()
    return None


def _run_hidden(run: etree._Element) -> bool:
    for child in run:
        if _local(child.tag) != "rPr":
            continue
        for prop in child:
            if _local(prop.tag) in ("vanish", "webHidden") and _val_enabled(prop):
                return True
    return False


def _extract_part(
    root: etree._Element,
) -> Tuple[List[str], List[str], List[str]]:
    """Return ordered visible texts, non-table visible texts and hidden texts."""
    visible_all: List[str] = []
    visible_non_table: List[str] = []
    hidden: List[str] = []

    paragraphs = [el for el in root.iter() if _local(el.tag) == "p"]
    for para in paragraphs:
        vis_parts: List[str] = []
        hid_parts: List[str] = []
        # Gather <w:t> nodes whose nearest ancestor paragraph is this node.
        for t_el in para.iter():
            if _local(t_el.tag) != "t":
                continue
            nearest = _nearest_ancestor(t_el, "p")
            if nearest is not para:
                continue
            text = t_el.text or ""
            if not text:
                continue
            run = _nearest_ancestor(t_el, "r")
            if run is not None and _run_hidden(run):
                hid_parts.append(text)
            else:
                vis_parts.append(text)
        vis = _normalize_text("".join(vis_parts))
        hid = _normalize_text("".join(hid_parts))
        if vis:
            visible_all.append(vis)
            if _nearest_ancestor(para, "tc") is None:
                visible_non_table.append(vis)
        if hid:
            hidden.append(hid)
    return visible_all, visible_non_table, hidden


def _cell_visible_text(cell: etree._Element) -> str:
    for para in cell.iter():
        if _local(para.tag) != "p":
            continue
        parts: List[str] = []
        for t_el in para.iter():
            if _local(t_el.tag) != "t":
                continue
            nearest = _nearest_ancestor(t_el, "p")
            if nearest is not para:
                continue
            text = t_el.text or ""
            if not text:
                continue
            run = _nearest_ancestor(t_el, "r")
            if run is not None and _run_hidden(run):
                continue
            parts.append(text)
        value = _normalize_text("".join(parts))
        if value:
            return value
    return ""


def _table_first_cell_texts(root: etree._Element) -> List[str]:
    texts: List[str] = []
    for tbl in root.iter():
        if _local(tbl.tag) != "tbl":
            continue
        first_row = None
        for child in tbl:
            if _local(child.tag) == "tr":
                first_row = child
                break
        if first_row is None:
            continue
        for cell in first_row:
            if _local(cell.tag) != "tc":
                continue
            text = _cell_visible_text(cell)
            if text:
                texts.append(text)
                break
    return texts


def _count_layout(root: etree._Element, counters: Dict[str, int]) -> None:
    for el in root.iter():
        name = _local(el.tag)
        if name in ("keepNext", "widowControl", "cantSplit", "tblHeader"):
            if _val_enabled(el):
                counters[name] = counters.get(name, 0) + 1
        elif name in ("blip", "imagedata"):
            counters["images"] = counters.get("images", 0) + 1
        elif name == "sectPr":
            counters["sections"] = counters.get("sections", 0) + 1


def _has_dynamic_fields(root: etree._Element) -> bool:
    for el in root.iter():
        if _local(el.tag) in ("instrText", "fldChar"):
            return True
    return False


def _referenced_header_footer_members(
    zf: zipfile.ZipFile,
    index: Dict[str, str],
    doc_root: etree._Element,
) -> Optional[List[str]]:
    """Return zip members of headers/footers actually referenced by document."""
    rels_member = index.get("word/_rels/document.xml.rels")
    if not rels_member:
        return None
    try:
        rels_root = etree.fromstring(zf.read(rels_member))
    except Exception:  # noqa: BLE001 - caller falls back to all parts
        return None
    rid_targets: Dict[str, str] = {}
    for rel in rels_root.iter():
        if _local(rel.tag) != "Relationship":
            continue
        rid = _attr(rel, "Id") or _attr(rel, "id")
        target = _attr(rel, "Target")
        if not rid or not target:
            continue
        if target.startswith("/"):
            path = target.lstrip("/")
        else:
            path = posixpath.normpath(posixpath.join("word", target))
        rid_targets[rid] = path
    refs: List[str] = []
    for el in doc_root.iter():
        if _local(el.tag) not in ("headerReference", "footerReference"):
            continue
        rid = _attr(el, "id")
        if not rid or rid not in rid_targets:
            continue
        member = index.get(rid_targets[rid].lower())
        if member and member not in refs:
            refs.append(member)
    return refs


def _select_required(
    body: List[str],
    other: List[str],
    table_firsts: List[str],
    extra: Optional[List[str]] = None,
) -> List[str]:
    selected: List[str] = []
    extra = extra or []
    all_candidates = body + other + extra
    allow_short = not any(len(text) >= 2 for text in all_candidates)

    def add(raw: str) -> None:
        if len(selected) >= MAX_REQUIRED:
            return
        value = _marker(raw)
        if not value:
            return
        if len(value) < 2 and not allow_short:
            return
        for existing in selected:
            if value == existing or value in existing or existing in value:
                return
        selected.append(value)

    for text in table_firsts[:3]:
        add(text)

    for text in body[:3]:
        add(text)

    total = len(body)
    mid_indices: List[int] = []
    if total >= 4:
        mid_indices = [max(0, total // 2 - 1), min(total - 1, total // 2)]
    elif total >= 2:
        mid_indices = [1]
    for idx in mid_indices:
        add(body[idx])

    for text in body[-3:]:
        add(text)

    for text in sorted(all_candidates, key=lambda item: len(item), reverse=True)[:3]:
        add(text)

    for text in other:
        if len(selected) >= MAX_REQUIRED:
            break
        add(text)
    for text in extra:
        if len(selected) >= MAX_REQUIRED:
            break
        add(text)
    for text in body:
        if len(selected) >= MAX_REQUIRED:
            break
        add(text)
    return selected


def _select_excluded(hidden: List[str], required: List[str]) -> List[str]:
    excluded: List[str] = []
    for raw in hidden:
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
        if len(excluded) >= MAX_EXCLUDED:
            break
    return excluded


def build_word_manifest(source: Path) -> ContentManifest:
    source = Path(source)
    with _open_zip(source) as zf:
        index = _member_index(zf)
        document_name = index.get("word/document.xml")
        if not document_name:
            raise CorruptDocumentError("Word 文档缺少 word/document.xml")

        doc_root = _read_xml(zf, document_name, "word/document.xml")
        body_all, body_non_table, body_hidden = _extract_part(doc_root)
        table_firsts = _table_first_cell_texts(doc_root)

        layout: Dict[str, int] = {
            "keepNext": 0,
            "widowControl": 0,
            "cantSplit": 0,
            "tblHeader": 0,
            "sections": 0,
            "images": 0,
        }
        _count_layout(doc_root, layout)

        other_visible: List[str] = []
        hidden_all: List[str] = list(body_hidden)
        dynamic_skipped: List[str] = []

        referenced = _referenced_header_footer_members(zf, index, doc_root)
        part_pattern = re.compile(r"^word/(header|footer)[^/]*\.xml$")
        if referenced is not None:
            hf_members = list(referenced)
        else:
            hf_members = [
                index[name]
                for name in sorted(index.keys())
                if part_pattern.match(name)
            ]
        for member in hf_members:
            try:
                part_root = _read_xml(zf, member, member)
            except CorruptDocumentError:
                continue
            if _has_dynamic_fields(part_root):
                dynamic_skipped.append(member)
                continue
            part_all, _, hidden = _extract_part(part_root)
            other_visible.extend(part_all)
            hidden_all.extend(hidden)
            _count_layout(part_root, layout)

        for special in ("word/footnotes.xml", "word/endnotes.xml"):
            member = index.get(special)
            if not member:
                continue
            try:
                part_root = _read_xml(zf, member, member)
            except CorruptDocumentError:
                continue
            if _has_dynamic_fields(part_root):
                dynamic_skipped.append(member)
                continue
            part_all, _, hidden = _extract_part(part_root)
            other_visible.extend(part_all)
            hidden_all.extend(hidden)
            _count_layout(part_root, layout)

        required = _select_required(
            body_non_table, other_visible, table_firsts, body_all
        )
        excluded = _select_excluded(hidden_all, required)

        text_chars = sum(len(text) for text in body_all) + sum(
            len(text) for text in other_visible
        )
        table_count = sum(
            1 for el in doc_root.iter() if _local(el.tag) == "tbl"
        )
        layout_hints: Dict[str, object] = {
            "keepNext": layout["keepNext"],
            "widowControl": layout["widowControl"],
            "cantSplit": layout["cantSplit"],
            "tblHeader": layout["tblHeader"],
            "sections": layout["sections"],
            "section_count": layout["sections"],
            "images": layout["images"],
            "image_count": layout["images"],
            "paragraphs": len(body_all),
            "tables": table_count,
            "dynamic_header_footer_skipped": len(dynamic_skipped),
        }
        notes: List[str] = []
        if dynamic_skipped:
            notes.append(
                "skipped dynamic header/footer parts: " + ", ".join(dynamic_skipped)
            )
        if not required:
            notes.append("未发现可见文本标记")
        return ContentManifest(
            kind="word",
            required_markers=required,
            excluded_markers=excluded,
            layout_hints=layout_hints,
            text_chars=text_chars,
            notes=notes,
        )


def preprocess_word(
    source: Path,
    detected: DetectedFormat,
    workdir: Path,
    options: ConvertOptions,
) -> PreprocessOutcome:
    source = Path(source)
    manifest = build_word_manifest(source)
    if options.mode == Mode.PARSE_FRIENDLY:
        notes = [
            "parse-friendly: Word 保持原文件，跨页属性交由后端原生保留，未做改写"
        ]
    else:
        notes = ["fidelity: Word 保持原文件，未做改写"]
    return PreprocessOutcome(
        path=source,
        manifest=manifest,
        family="writer",
        repairs=[],
        warnings=[],
        notes=notes,
    )
