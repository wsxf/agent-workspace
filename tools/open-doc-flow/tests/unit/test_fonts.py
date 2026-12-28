"""Tests for the font catalog and text coverage analysis."""
from __future__ import annotations

from pathlib import Path

import pytest

import opendocflow.fonts.catalog as catalog_module
from opendocflow.fonts.catalog import FontCatalog, default_font_dirs
from opendocflow.fonts.coverage import (
    FontCoverageReport,
    analyze_text_coverage,
    normalize_visible_text,
    visible_codepoints,
)


def _build_font(path: Path, family: str, codepoints) -> None:
    """Create a minimal valid TTF using fontTools FontBuilder."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    glyph_order = [".notdef"]
    cmap = {}
    for index, cp in enumerate(sorted(codepoints)):
        glyph_name = f"g{index}"
        glyph_order.append(glyph_name)
        cmap[cp] = glyph_name

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap(cmap)
    glyphs = {}
    for name in glyph_order:
        pen = TTGlyphPen(None)
        pen.moveTo((50, 0))
        pen.lineTo((50, 500))
        pen.lineTo((450, 500))
        pen.lineTo((450, 0))
        pen.closePath()
        glyphs[name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (500, 0) for name in glyph_order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": family, "styleName": "Regular"})
    builder.setupOS2(
        sTypoAscender=800,
        sTypoDescender=-200,
        usWinAscent=800,
        usWinDescent=200,
    )
    builder.setupPost()
    builder.save(str(path))


@pytest.fixture()
def isolated_fonts(tmp_path, monkeypatch):
    """Two font dirs with generated fonts; default system dirs disabled."""
    monkeypatch.setattr(catalog_module, "default_font_dirs", lambda: [])
    main_dir = tmp_path / "main_fonts"
    main_dir.mkdir()
    _build_font(main_dir / "test_sans.ttf", "Odf Test Sans", {0x4F60, 0x597D, 0x41})
    (main_dir / "notes.txt").write_text("not a font", encoding="utf-8")
    (main_dir / "broken.ttf").write_bytes(b"this is definitely not a font")

    fallback_dir = tmp_path / "fallback_fonts"
    fallback_dir.mkdir()
    _build_font(fallback_dir / "fallback.ttf", "Odf Fallback", {0x55B5})

    return main_dir, fallback_dir


def test_default_font_dirs_returns_existing_directories():
    dirs = default_font_dirs()
    assert isinstance(dirs, list)
    assert all(isinstance(d, Path) for d in dirs)
    assert all(d.is_dir() for d in dirs)
    # Deduplicated
    assert len(dirs) == len({str(d) for d in dirs})


def test_font_files_filters_extensions_and_tolerates_missing_dirs(isolated_fonts, tmp_path):
    main_dir, _fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, tmp_path / "does_not_exist"])
    files = catalog.font_files()
    names = sorted(p.name for p in files)
    assert names == ["broken.ttf", "test_sans.ttf"]
    assert all(p.suffix.lower() in {".ttf", ".otf", ".ttc", ".otc"} for p in files)


def test_families_and_find_family_normalization(isolated_fonts):
    main_dir, fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, fallback_dir])
    families = catalog.families()
    assert "Odf Test Sans" in families
    assert "Odf Fallback" in families
    assert families == sorted(families, key=lambda s: s.lower())

    expected = main_dir / "test_sans.ttf"
    assert catalog.find_family("Odf Test Sans") == [expected]
    assert catalog.find_family("odf  test sans") == [expected]
    assert catalog.find_family(' "ODF TEST SANS" ') == [expected]
    assert catalog.find_family("Odf Missing") == []
    assert catalog.find_family("") == []


def test_coverage_reads_cmap_and_caches_errors(isolated_fonts):
    main_dir, fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, fallback_dir])
    good = main_dir / "test_sans.ttf"
    cov = catalog.coverage(good)
    assert {0x4F60, 0x597D, 0x41}.issubset(cov)

    broken = main_dir / "broken.ttf"
    assert catalog.coverage(broken) == set()
    assert catalog.coverage(broken) == set()  # cached path still returns a set


def test_missing_codepoints_family_and_union(isolated_fonts):
    main_dir, fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, fallback_dir])

    # Family scope only checks that family.
    assert catalog.missing_codepoints("你好", family="Odf Test Sans") == set()
    assert catalog.missing_codepoints("你好喵", family="Odf Test Sans") == {ord("喵")}
    # Whitespace / zero-width / control chars are ignored.
    assert catalog.missing_codepoints("你好 \n\u200b\ufe0f", family="Odf Test Sans") == set()
    # Unknown family covers nothing.
    assert catalog.missing_codepoints("你好", family="No Such Family") == {ord("你"), ord("好")}

    # Whole-catalog union.
    assert catalog.missing_codepoints("你好喵") == set()
    assert catalog.missing_codepoints("你好喵Z") == {ord("Z")}

    # A catalog limited to the main font reports 喵 as missing.
    only_main = FontCatalog(extra_dirs=[main_dir])
    assert only_main.missing_codepoints("你好喵") == {ord("喵")}


def test_best_font_for_preference_order(isolated_fonts):
    main_dir, fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, fallback_dir])

    assert catalog.best_font_for("你好", ["Odf Test Sans"]) == "Odf Test Sans"
    assert catalog.best_font_for("喵", ["Odf Test Sans"]) is None
    assert (
        catalog.best_font_for("喵", ["Odf Test Sans", "Odf Fallback"]) == "Odf Fallback"
    )
    # No single family covers the whole mixed string.
    assert (
        catalog.best_font_for("你好喵", ["Odf Test Sans", "Odf Fallback"]) is None
    )
    # Case/space-insensitive match returns canonical family name.
    assert catalog.best_font_for("你好", ["odf test sans"]) == "Odf Test Sans"


def test_disabled_catalog_skips_scanning(isolated_fonts, monkeypatch):
    main_dir, _fallback_dir = isolated_fonts
    disabled = FontCatalog(extra_dirs=[main_dir], enabled=False)
    assert disabled.font_files() == []
    assert disabled.families() == []
    assert disabled.best_font_for("你", ["Odf Test Sans"]) is None

    monkeypatch.setenv("ODFLOW_DISABLE_FONT_SCAN", "1")
    env_disabled = FontCatalog(extra_dirs=[main_dir])
    assert env_disabled.enabled is False
    assert env_disabled.font_files() == []
    assert env_disabled.families() == []


def test_normalize_visible_text():
    raw = "e\u0301\u200b\n 好\ufeff"
    normalized = normalize_visible_text(raw)
    assert normalized == "\u00e9\n 好"
    assert "\u200b" not in normalized
    assert "\n" in normalized and " " in normalized
    assert normalize_visible_text("") == ""


def test_visible_codepoints_filters_invisible_but_keeps_combining():
    assert visible_codepoints("A \n\t\u200b\u200c\u200d\ufe0e\ufe0f") == {ord("A")}
    # NFC composes e + acute; a CJK base + acute does not compose and the
    # combining mark must still be counted.
    assert visible_codepoints("e\u0301") == {ord("\u00e9")}
    assert visible_codepoints("你\u0301") == {ord("你"), 0x0301}
    assert visible_codepoints("") == set()


def test_analyze_text_coverage_empty(isolated_fonts):
    main_dir, _ = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir])
    for texts in ([], [""], ["   \n\t"], ["\u200b"]):
        report = analyze_text_coverage(texts, catalog)
        assert isinstance(report, FontCoverageReport)
        assert report.checked_codepoints == 0
        assert report.missing_codepoints == []
        assert report.missing_chars == []
        assert report.fallback_families == []


def test_analyze_text_coverage_reports_missing(isolated_fonts):
    main_dir, _ = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir])
    report = analyze_text_coverage(["你好A", "喵"], catalog, preferred_families=["Odf Test Sans"])
    assert report.checked_codepoints == 4
    assert report.missing_codepoints == [ord("喵")]
    assert report.missing_chars == ["喵"]
    # No fallback font exists in this catalog.
    assert report.fallback_families == []


def test_analyze_text_coverage_finds_fallback_family(isolated_fonts):
    main_dir, fallback_dir = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir, fallback_dir])
    report = analyze_text_coverage(["你好喵"], catalog, preferred_families=["Odf Test Sans"])
    # Catalog union covers everything, but preferred family misses 喵 and a
    # fallback family can cover it.
    assert report.checked_codepoints == 3
    assert report.missing_codepoints == []
    assert "Odf Fallback" in report.fallback_families


def test_analyze_text_coverage_notes_combining_missing(isolated_fonts):
    main_dir, _ = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir])
    report = analyze_text_coverage(["你\u0301"], catalog, preferred_families=["Odf Test Sans"])
    assert 0x0301 in report.missing_codepoints
    assert any("组合字符" in note for note in report.notes)


def test_analyze_text_coverage_disabled_catalog(isolated_fonts):
    main_dir, _ = isolated_fonts
    catalog = FontCatalog(extra_dirs=[main_dir], enabled=False)
    report = analyze_text_coverage(["你好"], catalog)
    assert report.checked_codepoints == 2
    assert report.missing_codepoints == []
    assert any("禁用" in note for note in report.notes)


def test_analyze_text_coverage_no_fonts_available(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog_module, "default_font_dirs", lambda: [])
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    catalog = FontCatalog(extra_dirs=[empty_dir])
    report = analyze_text_coverage(["你好"], catalog)
    assert report.checked_codepoints == 2
    assert report.missing_codepoints == []
    assert any("未发现" in note for note in report.notes)
