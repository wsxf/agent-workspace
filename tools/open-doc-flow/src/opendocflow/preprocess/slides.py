"""PowerPoint (.pptx) preprocessing and content manifest generation."""
from __future__ import annotations

import re
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from ..errors import CorruptDocumentError
from ..models import (
    ContentManifest,
    ConvertOptions,
    DetectedFormat,
    PreprocessOutcome,
)

MAX_MARKER_LEN = 120
MAX_REQUIRED = 12
MAX_EXCLUDED = 20

_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WHITESPACE_RE = re.compile(r"\s+")
_SLIDE_MEMBER_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_NOTES_MEMBER_RE = re.compile(r"^ppt/notesslides/notesslide\d+\.xml$")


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


def _is_false(value: Optional[str]) -> bool:
    if value is None:
        return False
    return value.strip().lower() in ("0", "false", "off")


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _marker(text: str) -> str:
    value = _normalize_text(text)
    if len(value) > MAX_MARKER_LEN:
        value = value[:MAX_MARKER_LEN].rstrip()
    return value


def _open_zip(source: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CorruptDocumentError(f"无法打开 PPT 压缩包 {source.name}: {exc}") from exc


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


def _children(elem: Optional[etree._Element], name: str) -> List[etree._Element]:
    if elem is None:
        return []
    return [child for child in elem if _local(child.tag) == name]


def _first_child(elem: Optional[etree._Element], name: str) -> Optional[etree._Element]:
    children = _children(elem, name)
    return children[0] if children else None


def _resolve_target(base_dir: str, target: str) -> str:
    import posixpath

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


def _paragraph_texts(root: etree._Element) -> List[str]:
    paragraphs: List[str] = []
    for elem in root.iter():
        if _local(elem.tag) != "p":
            continue
        parts: List[str] = []
        for node in elem.iter():
            if _local(node.tag) == "t":
                parts.append(node.text or "")
        text = _normalize_text("".join(parts))
        if text:
            paragraphs.append(text)
    if paragraphs:
        return paragraphs
    # Fallback for unusual parts without <a:p> wrappers.
    fallback: List[str] = []
    for elem in root.iter():
        if _local(elem.tag) == "t":
            text = _normalize_text(elem.text or "")
            if text:
                fallback.append(text)
    return fallback


def _title_texts(root: etree._Element) -> List[str]:
    titles: List[str] = []
    for shape in root.iter():
        if _local(shape.tag) != "sp":
            continue
        is_title = False
        for node in shape.iter():
            if _local(node.tag) == "ph":
                ph_type = (_attr(node, "type") or "").strip()
                if ph_type in ("title", "ctrTitle"):
                    is_title = True
                break
        if not is_title:
            continue
        for paragraph in shape.iter():
            if _local(paragraph.tag) != "p":
                continue
            parts: List[str] = []
            for node in paragraph.iter():
                if _local(node.tag) == "t":
                    parts.append(node.text or "")
            text = _normalize_text("".join(parts))
            if text:
                titles.append(text)
    return titles


def _slide_order(
    zf: zipfile.ZipFile, index: Dict[str, str]
) -> List[Dict[str, Any]]:
    presentation_member = _find_member(index, "ppt/presentation.xml")
    if not presentation_member:
        raise CorruptDocumentError("PPT 文档缺少 ppt/presentation.xml")
    norm_member = presentation_member.replace("\\", "/").lstrip("/").lower()
    base_dir = norm_member.rsplit("/", 1)[0] if "/" in norm_member else ""
    base_name = norm_member.rsplit("/", 1)[-1]
    rels_norm = (
        f"{base_dir}/_rels/{base_name}.rels" if base_dir else f"_rels/{base_name}.rels"
    ).lower()
    rels_member = index.get(rels_norm)
    rels_root = _read_xml(zf, rels_member, rels_member) if rels_member else None
    rels = _parse_rels(rels_root)

    pres_root = _read_xml(zf, presentation_member, presentation_member)
    items: List[Dict[str, Any]] = []
    sld_id_list = _first_child(pres_root, "sldIdLst")
    for sld_id in _children(sld_id_list, "sldId"):
        rid = _rel_id(sld_id)
        target = rels.get(rid) if rid else None
        if not target:
            continue
        resolved = _resolve_target(base_dir, target)
        actual = index.get(resolved)
        if actual is None:
            raise CorruptDocumentError(
                f"幻灯片部件缺失: {resolved}"
            )
        hidden_hint = _is_false(_attr(sld_id, "show"))
        items.append({"member": actual, "hidden_hint": hidden_hint})

    if items:
        return items

    # Fallback: scan slide parts if presentation relationships are missing.
    found: List[Tuple[int, str]] = []
    for norm, actual in index.items():
        match = _SLIDE_MEMBER_RE.match(norm)
        if match:
            found.append((int(match.group(1)), actual))
    found.sort(key=lambda pair: pair[0])
    return [{"member": actual, "hidden_hint": False} for _, actual in found]


def _select_slide_required(visible_slides: List[Dict[str, Any]]) -> List[str]:
    all_paragraphs: List[str] = []
    for slide in visible_slides:
        all_paragraphs.extend(slide["paragraphs"])
    allow_short = not any(len(text) >= 2 for text in all_paragraphs)

    selected: List[str] = []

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

    total_pages = len(visible_slides)
    if total_pages == 0:
        return selected

    page_indices: List[int] = []
    for idx in range(min(3, total_pages)):
        page_indices.append(idx)
    for idx in range(max(0, total_pages - 3), total_pages):
        if idx not in page_indices:
            page_indices.append(idx)

    for page_idx in page_indices:
        if len(selected) >= MAX_REQUIRED:
            break
        slide = visible_slides[page_idx]
        paragraphs: List[str] = slide["paragraphs"]
        titles: List[str] = slide["titles"]
        candidates: List[str] = []
        if titles:
            candidates.append(titles[0])
        if paragraphs:
            candidates.append(paragraphs[0])
            longest = max(paragraphs, key=len)
            candidates.append(longest)
        added_for_page = 0
        for candidate in candidates:
            if added_for_page >= 2 or len(selected) >= MAX_REQUIRED:
                break
            before = len(selected)
            add(candidate)
            if len(selected) > before:
                added_for_page += 1

    if len(selected) < MAX_REQUIRED:
        remaining = sorted(all_paragraphs, key=len, reverse=True)
        for text in remaining:
            if len(selected) >= MAX_REQUIRED:
                break
            add(text)
    return selected


def _overlaps_any(value: str, others: List[str]) -> bool:
    for other in others:
        if not other:
            continue
        if value == other or value in other or other in value:
            return True
    return False


def _select_slide_excluded(
    hidden_raw: List[str],
    notes_raw: List[str],
    visible_markers: List[str],
    required: List[str],
    limit: int,
) -> List[str]:
    excluded: List[str] = []

    def add(raw: str) -> None:
        if len(excluded) >= limit:
            return
        value = _marker(raw)
        if not value:
            return
        if _overlaps_any(value, required):
            return
        if _overlaps_any(value, visible_markers):
            return
        if any(value == existing for existing in excluded):
            return
        excluded.append(value)

    for text in hidden_raw:
        add(text)
    for text in notes_raw:
        add(text)
    return excluded


def build_slide_manifest(source: Path) -> ContentManifest:
    source = Path(source)
    with _open_zip(source) as zf:
        index = _member_index(zf)
        order = _slide_order(zf, index)

        slides: List[Dict[str, Any]] = []
        chart_count = 0
        table_count = 0
        picture_count = 0

        for item in order:
            root = _read_xml(zf, item["member"], item["member"])
            hidden = item["hidden_hint"] or _is_false(_attr(root, "show"))
            paragraphs = _paragraph_texts(root)
            titles = _title_texts(root)
            slides.append(
                {
                    "member": item["member"],
                    "hidden": hidden,
                    "paragraphs": paragraphs,
                    "titles": titles,
                }
            )
            for elem in root.iter():
                name = _local(elem.tag)
                if name == "chart":
                    chart_count += 1
                elif name == "tbl":
                    table_count += 1
                elif name == "pic":
                    picture_count += 1

        visible_slides = [slide for slide in slides if not slide["hidden"]]
        hidden_slides = [slide for slide in slides if slide["hidden"]]

        notes_raw: List[str] = []
        for norm_name in sorted(index.keys()):
            if not _NOTES_MEMBER_RE.match(norm_name):
                continue
            member = index[norm_name]
            notes_root = _read_xml(zf, member, member)
            notes_raw.extend(_paragraph_texts(notes_root))

        visible_all: List[str] = []
        for slide in visible_slides:
            visible_all.extend(slide["paragraphs"])
        visible_markers = [_marker(text) for text in visible_all]

        hidden_raw: List[str] = []
        for slide in hidden_slides:
            hidden_raw.extend(slide["paragraphs"])

        required = _select_slide_required(visible_slides)
        excluded = _select_slide_excluded(
            hidden_raw, notes_raw, visible_markers, required, MAX_EXCLUDED
        )

        text_chars = sum(len(text) for text in visible_all)
        layout_hints: Dict[str, Any] = {
            "slide_count": len(slides),
            "hidden_slide_count": len(hidden_slides),
            "visible_slide_count": len(visible_slides),
            "charts": chart_count,
            "tables": table_count,
            "pictures": picture_count,
            "notes_slides": sum(
                1 for norm in index.keys() if _NOTES_MEMBER_RE.match(norm)
            ),
        }
        notes: List[str] = []
        if not required:
            notes.append("未发现可见幻灯片文本标记")
        return ContentManifest(
            kind="slides",
            required_markers=required,
            excluded_markers=excluded,
            layout_hints=layout_hints,
            text_chars=text_chars,
            notes=notes,
        )


def preprocess_slides(
    source: Path,
    detected: DetectedFormat,
    workdir: Path,
    options: ConvertOptions,
) -> PreprocessOutcome:
    source = Path(source)
    manifest = build_slide_manifest(source)
    notes = [
        "slides: 保持原文件，不增删幻灯片；隐藏页与备注页不导出，由后端导出参数控制"
    ]
    return PreprocessOutcome(
        path=source,
        manifest=manifest,
        family="impress",
        repairs=[],
        warnings=[],
        notes=notes,
    )
