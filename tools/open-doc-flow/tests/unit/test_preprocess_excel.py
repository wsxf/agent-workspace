"""Tests for Excel preprocessing, manifest and row-height unclip repair."""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Dict, List

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment
from openpyxl.worksheet.pagebreak import Break

from opendocflow.errors import CorruptDocumentError
from opendocflow.models import ConvertOptions, DetectedFormat, Mode
from opendocflow.preprocess.excel import build_excel_manifest, preprocess_excel

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _local(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _convert_inline_strings_to_shared(path: Path) -> None:
    with zipfile.ZipFile(path, "r") as zf:
        members: Dict[str, bytes] = {
            info.filename: zf.read(info.filename)
            for info in zf.infolist()
            if not info.is_dir()
        }

    shared: List[str] = []
    shared_index: Dict[str, int] = {}

    def add_shared(text: str) -> int:
        if text in shared_index:
            return shared_index[text]
        idx = len(shared)
        shared.append(text)
        shared_index[text] = idx
        return idx

    for name in list(members.keys()):
        normalized = name.replace("\\", "/").lower()
        if not (
            normalized.startswith("xl/worksheets/")
            and normalized.endswith(".xml")
        ):
            continue
        root = etree.fromstring(members[name])
        inline_cells = [
            cell
            for cell in root.iter()
            if _local(cell.tag) == "c"
            and (cell.get("t") or "") == "inlineStr"
        ]
        for cell in inline_cells:
            is_el = None
            for child in cell:
                if _local(child.tag) == "is":
                    is_el = child
                    break
            if is_el is None:
                continue
            text = "".join(
                (node.text or "")
                for node in is_el.iter()
                if _local(node.tag) == "t"
            )
            idx = add_shared(text)
            for child in list(cell):
                cell.remove(child)
            cell.set("t", "s")
            v_el = etree.SubElement(cell, f"{{{_MAIN_NS}}}v")
            v_el.text = str(idx)
        members[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")

    sst = etree.Element(f"{{{_MAIN_NS}}}sst", nsmap={None: _MAIN_NS})
    sst.set("count", str(len(shared)))
    sst.set("uniqueCount", str(len(shared)))
    for text in shared:
        si = etree.SubElement(sst, f"{{{_MAIN_NS}}}si")
        t_el = etree.SubElement(si, f"{{{_MAIN_NS}}}t")
        t_el.text = text
    members["xl/sharedStrings.xml"] = etree.tostring(
        sst, xml_declaration=True, encoding="UTF-8"
    )

    content_types_name = None
    for name in members:
        if name.replace("\\", "/").lower() == "[content_types].xml":
            content_types_name = name
            break
    if content_types_name:
        ct = etree.fromstring(members[content_types_name])
        ns = ct.nsmap.get(None, "")
        override_tag = f"{{{ns}}}Override" if ns else "Override"
        if not any(
            child.tag == override_tag
            and child.get("PartName") == "/xl/sharedStrings.xml"
            for child in ct
        ):
            override = etree.SubElement(ct, override_tag)
            override.set("PartName", "/xl/sharedStrings.xml")
            override.set(
                "ContentType",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml",
            )
        members[content_types_name] = etree.tostring(
            ct, xml_declaration=True, encoding="UTF-8"
        )

    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in members.items():
            zout.writestr(name, data)
    tmp.replace(path)


def _make_workbook(path: Path, *, with_shared_strings: bool = True) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"

    ws["A1"] = "FIRST_VISIBLE_MARKER_X"
    ws["A2"] = "SECOND_VISIBLE_MARKER_Y"
    ws["A5"] = "MID_VISIBLE_MARKER_FIVE"
    ws["A6"] = "MID_VISIBLE_MARKER_SIX"
    ws["A7"] = "TAIL_VISIBLE_MARKER_SEVEN"
    ws["A8"] = "TAIL_VISIBLE_MARKER_EIGHT"

    ws["A3"] = "HIDDEN_ROW_TEXT_MARKER"
    ws.row_dimensions[3].hidden = True

    hidden_long = "HIDDEN_ROW_LONG_TEXT " + "Z" * 220
    ws["A4"] = hidden_long
    ws["A4"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[4].height = 18
    ws.row_dimensions[4].hidden = True

    ws["F1"] = "HIDDEN_COL_TEXT_MARKER"
    ws.column_dimensions["F"].hidden = True

    ws["G1"] = "OUTSIDE_PRINT_AREA_MARKER"

    long_wrap = "WRAP_ROW_VISIBLE_MARKER " + "0123456789" * 32
    ws["A10"] = long_wrap
    ws["A10"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[10].height = 15

    ws.merge_cells("C11:E11")
    merged_long = "MERGED_LONG_TEXT_MARKER " + "中文测试" * 40
    ws["C11"] = merged_long
    ws["C11"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[11].height = 15
    ws.column_dimensions["C"].width = 10
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 10

    ws.print_area = "A1:F12"
    ws.row_breaks.append(Break(id=8))
    ws.col_breaks.append(Break(id=3))
    ws.page_setup.fitToPage = True

    hidden_ws = wb.create_sheet("HiddenSheet")
    hidden_ws["A1"] = "HIDDEN_SHEET_TEXT_MARKER"
    hidden_ws.sheet_state = "hidden"

    wb.save(path)
    if with_shared_strings:
        _convert_inline_strings_to_shared(path)
    return path


def _sheet_member(path: Path, sheet_name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        wb_root = etree.fromstring(zf.read("xl/workbook.xml"))
        rels = etree.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {
            rel.get("Id"): rel.get("Target")
            for rel in rels
            if _local(rel.tag) == "Relationship"
        }
        for sheet in wb_root.iter():
            if _local(sheet.tag) == "sheet" and sheet.get("name") == sheet_name:
                rid = None
                for key, value in sheet.attrib.items():
                    if _local(key) == "id":
                        rid = value
                        break
                target = rel_map[rid]
                return "xl/" + target.lstrip("/").replace("xl/", "", 1)
    raise AssertionError(f"sheet {sheet_name} not found")


def _row_elements(sheet_xml: bytes) -> Dict[int, etree._Element]:
    root = etree.fromstring(sheet_xml)
    rows: Dict[int, etree._Element] = {}
    for elem in root.iter():
        if _local(elem.tag) == "row":
            rows[int(elem.get("r"))] = elem
    return rows


def test_excel_manifest_markers_hidden_and_print_area(tmp_path: Path) -> None:
    source = _make_workbook(tmp_path / "book.xlsx")

    manifest = build_excel_manifest(source)

    assert manifest.kind == "excel"
    assert manifest.text_chars > 0
    assert 0 < len(manifest.required_markers) <= 16
    assert len(manifest.excluded_markers) <= 30
    assert all(len(marker) <= 120 for marker in manifest.required_markers)
    assert all(len(marker) <= 120 for marker in manifest.excluded_markers)

    required = manifest.required_markers
    excluded = manifest.excluded_markers
    assert "FIRST_VISIBLE_MARKER_X" in required
    assert "SECOND_VISIBLE_MARKER_Y" in required
    assert any(marker.startswith("WRAP_ROW_VISIBLE_MARKER") for marker in required)
    assert any(marker.startswith("MERGED_LONG_TEXT_MARKER") for marker in required)

    hidden_markers = (
        "HIDDEN_ROW_TEXT_MARKER",
        "HIDDEN_ROW_LONG_TEXT",
        "HIDDEN_COL_TEXT_MARKER",
        "OUTSIDE_PRINT_AREA_MARKER",
        "HIDDEN_SHEET_TEXT_MARKER",
    )
    for hidden in hidden_markers:
        assert any(hidden in marker for marker in excluded)
        assert not any(hidden in marker for marker in required)

    hints = manifest.layout_hints
    assert hints["sheet_count"] == 2
    assert hints["hidden_sheets"] == 1
    assert "HiddenSheet" in hints["hidden_sheet_names"]
    assert hints["has_print_area"] is True
    assert hints["manual_row_breaks"] >= 1
    assert hints["manual_col_breaks"] >= 1
    assert hints["fit_to_page_sheets"] >= 1


def test_preprocess_excel_unclips_rows_and_preserves_hidden(tmp_path: Path) -> None:
    source = _make_workbook(tmp_path / "book.xlsx")
    workdir = tmp_path / "work"
    workdir.mkdir()

    detected = DetectedFormat(fmt="xlsx", family="calc", container="zip")
    outcome = preprocess_excel(
        source, detected, workdir, ConvertOptions(mode=Mode.PARSE_FRIENDLY)
    )

    assert outcome.family == "calc"
    assert outcome.path != source
    assert outcome.path.exists()
    assert outcome.repairs
    assert all(
        record.rule == "excel_unclip_row_height" for record in outcome.repairs
    )
    details = " ".join(record.detail for record in outcome.repairs)
    assert "Data" in details
    assert "row=10" in details
    assert "row=11" in details
    assert any(record.members for record in outcome.repairs)
    assert outcome.notes
    assert outcome.manifest.required_markers
    assert outcome.manifest.excluded_markers

    data_member = _sheet_member(source, "Data")
    hidden_member = _sheet_member(source, "HiddenSheet")

    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(outcome.path) as zout:
        before_rows = _row_elements(zin.read(data_member))
        after_xml = zout.read(data_member)
        after_rows = _row_elements(after_xml)
        assert zout.read("xl/workbook.xml") == zin.read("xl/workbook.xml")
        assert zout.read(hidden_member) == zin.read(hidden_member)

    # Normal wrapped row: fixed height removed so Calc can auto-fit.
    assert "ht" in before_rows[10].attrib
    assert "customHeight" in before_rows[10].attrib
    assert "ht" not in after_rows[10].attrib
    assert "customHeight" not in after_rows[10].attrib

    # Merged long text row: explicit larger height retained.
    assert after_rows[11].get("customHeight") == "1"
    assert float(after_rows[11].get("ht")) > 15.0
    assert float(after_rows[11].get("ht")) > float(before_rows[11].get("ht"))

    # Hidden row untouched.
    assert after_rows[4].get("hidden") in ("1", "true")
    assert float(after_rows[4].get("ht")) == 18.0

    # Output remains a readable workbook with the same visible/hidden state.
    loaded = load_workbook(outcome.path)
    assert loaded.sheetnames == ["Data", "HiddenSheet"]
    assert loaded["HiddenSheet"].sheet_state == "hidden"
    assert loaded["Data"]["C11"].value.startswith("MERGED_LONG_TEXT_MARKER")

    # Manifest of the repaired copy still keeps hidden content excluded.
    repaired_manifest = build_excel_manifest(outcome.path)
    assert "FIRST_VISIBLE_MARKER_X" in repaired_manifest.required_markers
    assert any(
        "HIDDEN_SHEET_TEXT_MARKER" in marker
        for marker in repaired_manifest.excluded_markers
    )


def test_preprocess_excel_healthy_returns_source_unchanged(tmp_path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Plain"
    ws["A1"] = "HEALTHY_VISIBLE_MARKER"
    ws["B2"] = "SECOND_HEALTHY_MARKER"
    source = tmp_path / "healthy.xlsx"
    wb.save(source)
    before = source.read_bytes()
    workdir = tmp_path / "work"
    workdir.mkdir()

    detected = DetectedFormat(fmt="xlsx", family="calc", container="zip")
    outcome = preprocess_excel(
        source, detected, workdir, ConvertOptions(mode=Mode.PARSE_FRIENDLY)
    )

    assert outcome.path == source
    assert outcome.repairs == []
    assert outcome.manifest.required_markers
    assert "HEALTHY_VISIBLE_MARKER" in outcome.manifest.required_markers
    assert source.read_bytes() == before
    assert list(workdir.iterdir()) == []


def test_preprocess_excel_fidelity_skips_repair(tmp_path: Path) -> None:
    source = _make_workbook(tmp_path / "book.xlsx")
    workdir = tmp_path / "work"
    workdir.mkdir()
    detected = DetectedFormat(fmt="xlsx", family="calc", container="zip")
    outcome = preprocess_excel(
        source, detected, workdir, ConvertOptions(mode=Mode.FIDELITY)
    )
    assert outcome.path == source
    assert outcome.repairs == []
    assert list(workdir.iterdir()) == []


def test_excel_corrupt_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a zip workbook")
    with pytest.raises(CorruptDocumentError):
        build_excel_manifest(bad)

    missing = tmp_path / "missing.xlsx"
    with zipfile.ZipFile(missing, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    with pytest.raises(CorruptDocumentError):
        build_excel_manifest(missing)
