"""Unit tests for the image backend (WPS Photo2Pdf layout formula)."""
from __future__ import annotations

import pytest
from pypdf import PdfReader
from PIL import Image

from opendocflow.backends.image import (
    ImageBackend,
    compute_image_rect,
    load_image_pages,
    merge_images,
    mm_to_pt,
    page_size_pt,
)
from opendocflow.errors import (
    BackendFailedError,
    InputNotFoundError,
)
from opendocflow.models import (
    BackendRequest,
    ConvertOptions,
    DetectedFormat,
)

A4_W = 595.2755905511812
A4_H = 841.8897637795276


def _detected(fmt: str = "png", family: str = "image") -> DetectedFormat:
    return DetectedFormat(
        fmt=fmt, family=family, container="file", extension_hint=fmt, confidence=1.0
    )


def _write_png(path, size=(240, 120), color=(220, 40, 40)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")
    return path


def _write_exif_rotated_jpeg(path, size=(40, 20), orientation=6):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = orientation
    img.save(path, format="JPEG", exif=exif, quality=95)
    return path


def _write_multiframe_tiff(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    first = Image.new("RGB", (10, 10), (255, 0, 0))
    second = Image.new("RGB", (20, 10), (0, 0, 255))
    first.save(path, format="TIFF", save_all=True, append_images=[second])
    return path


def _embedded_images(reader: PdfReader, page_index: int = 0):
    page = reader.pages[page_index]
    resources = page["/Resources"]
    if hasattr(resources, "get_object"):
        resources = resources.get_object()
    xobjects = resources.get("/XObject", {}) if resources else {}
    if hasattr(xobjects, "get_object"):
        xobjects = xobjects.get_object()
    images = []
    for ref in xobjects.values():
        obj = ref.get_object() if hasattr(ref, "get_object") else ref
        if obj.get("/Subtype") == "/Image":
            images.append(obj)
    return images


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def test_mm_to_pt():
    assert mm_to_pt(10) == pytest.approx(28.346456692913385, rel=1e-9)
    assert mm_to_pt(25.4) == pytest.approx(72.0, rel=1e-9)
    assert mm_to_pt(0) == 0.0


def test_page_size_pt_a4_and_case_insensitive():
    w, h = page_size_pt("A4")
    assert (w, h) == pytest.approx((A4_W, A4_H), abs=1e-9)
    assert page_size_pt("a4") == pytest.approx((A4_W, A4_H), abs=1e-9)
    assert page_size_pt("Letter") == pytest.approx(
        (mm_to_pt(215.9), mm_to_pt(279.4)), abs=1e-9
    )


def test_page_size_pt_unknown_raises():
    with pytest.raises(ValueError):
        page_size_pt("B0-POSTER")


def test_compute_image_rect_no_upscale():
    page_w, page_h = page_size_pt("A4")
    margin = mm_to_pt(10.0)
    rect = compute_image_rect(page_w, page_h, margin, 180.0, 90.0)
    assert rect == pytest.approx((207.637795, 375.944882, 180.0, 90.0), abs=1e-4)


def test_compute_image_rect_allow_upscale():
    page_w, page_h = page_size_pt("A4")
    margin = mm_to_pt(10.0)
    rect = compute_image_rect(page_w, page_h, margin, 180.0, 90.0, allow_upscale=True)
    assert rect == pytest.approx((28.346457, 286.299213, 538.582677, 269.291339), abs=1e-4)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"page_w": 0.0},
        {"page_h": -1.0},
        {"page_w": float("nan")},
        {"margin": -1.0},
        {"page_w": 100.0, "page_h": 100.0, "margin": 50.0},
        {"img_w": 0.0},
        {"img_h": -5.0},
    ],
)
def test_compute_image_rect_invalid_inputs_raise(kwargs):
    base = {
        "page_w": 595.0,
        "page_h": 842.0,
        "margin": 28.0,
        "img_w": 180.0,
        "img_h": 90.0,
    }
    base.update(kwargs)
    with pytest.raises(ValueError):
        compute_image_rect(**base)


def test_compute_image_rect_fits_tall_large_image():
    rect = compute_image_rect(200.0, 100.0, 10.0, 1000.0, 1000.0)
    x, y_top, w, h = rect
    assert h == pytest.approx(80.0)
    assert w == pytest.approx(80.0)
    assert x == pytest.approx(60.0)
    assert y_top == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# load_image_pages
# ---------------------------------------------------------------------------


def test_load_image_pages_rgb_png(tmp_path):
    path = _write_png(tmp_path / "red.png", size=(100, 50))
    pages = load_image_pages(path, ConvertOptions())
    assert len(pages) == 1
    img, w, h = pages[0]
    assert img.mode == "RGB"
    assert img.size == (100, 50)
    assert (w, h) == (100.0, 50.0)
    assert img.getpixel((0, 0)) == (220, 40, 40)


def test_load_image_pages_transparent_png_flattens_on_white(tmp_path):
    path = tmp_path / "alpha.png"
    img = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    for x in range(10):
        for y in range(10):
            img.putpixel((x, y), (255, 0, 0, 255))
    img.save(path, format="PNG")

    pages = load_image_pages(path, ConvertOptions())
    loaded, w, h = pages[0]
    assert loaded.mode == "RGB"
    assert (w, h) == (20.0, 20.0)
    assert loaded.getpixel((0, 0)) == (255, 0, 0)
    assert loaded.getpixel((19, 19)) == (255, 255, 255)


def test_load_image_pages_exif_orientation_6_rotates_dimensions(tmp_path):
    path = _write_exif_rotated_jpeg(tmp_path / "rotated.jpg", size=(40, 20), orientation=6)
    pages = load_image_pages(path, ConvertOptions())
    assert len(pages) == 1
    img, w, h = pages[0]
    assert (img.width, img.height) == (20, 40)
    assert (w, h) == (20.0, 40.0)


def test_load_image_pages_multiframe_tiff_all_vs_first(tmp_path):
    path = _write_multiframe_tiff(tmp_path / "frames.tiff")

    all_pages = load_image_pages(path, ConvertOptions(frames="all"))
    assert [p[0].size for p in all_pages] == [(10, 10), (20, 10)]

    first_pages = load_image_pages(path, ConvertOptions(frames="first"))
    assert len(first_pages) == 1
    assert first_pages[0][0].size == (10, 10)


def test_load_image_pages_missing_file(tmp_path):
    with pytest.raises(InputNotFoundError):
        load_image_pages(tmp_path / "missing.png", ConvertOptions())


def test_load_image_pages_invalid_image(tmp_path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"this is not an image")
    with pytest.raises(BackendFailedError):
        load_image_pages(path, ConvertOptions())


# ---------------------------------------------------------------------------
# ImageBackend
# ---------------------------------------------------------------------------


def test_image_backend_metadata():
    backend = ImageBackend()
    assert backend.name == "image"
    assert backend.supports(_detected("png")) is True
    assert backend.supports(_detected("jpg", "image"), target="pdf") is True
    assert backend.supports(_detected("png"), target="docx") is False
    assert backend.supports(_detected("docx", "office_word")) is False
    assert backend.available() is True
    assert backend.version() == __import__("PIL").__version__


def test_image_backend_convert_png_to_pdf(tmp_path):
    source = _write_png(tmp_path / "src" / "photo.png", size=(240, 120))
    out_dir = tmp_path / "out"
    workdir = tmp_path / "work"
    options = ConvertOptions()
    request = BackendRequest(
        source=source,
        detected=_detected("png"),
        output_dir=out_dir,
        workdir=workdir,
        options=options,
    )
    response = ImageBackend().convert(request)

    assert response.pdf_path == out_dir / "photo.pdf"
    assert response.pdf_path.exists() and response.pdf_path.stat().st_size > 0
    assert response.backend_name == "image"
    assert response.backend_version == __import__("PIL").__version__

    reader = PdfReader(str(response.pdf_path))
    assert len(reader.pages) == 1
    box = reader.pages[0].mediabox
    assert float(box.width) == pytest.approx(A4_W, abs=0.01)
    assert float(box.height) == pytest.approx(A4_H, abs=0.01)
    assert reader.metadata.title == "photo"
    assert reader.metadata.author == "OpenDocFlow"

    images = _embedded_images(reader)
    assert len(images) >= 1
    assert any(int(i["/Width"]) == 240 and int(i["/Height"]) == 120 for i in images)

    notes = "\n".join(response.notes)
    assert "pages=1" in notes
    assert "rect=(207.6378, 375.9449, 180.0000, 90.0000)pt" in notes

    # Output is deterministic: existing output is replaced cleanly.
    second = ImageBackend().convert(request)
    assert second.pdf_path.exists()


def test_image_backend_convert_custom_title(tmp_path):
    source = _write_png(tmp_path / "src" / "photo.png")
    request = BackendRequest(
        source=source,
        detected=_detected("png"),
        output_dir=tmp_path / "out",
        workdir=tmp_path / "work",
        options=ConvertOptions(title="自定义标题"),
    )
    response = ImageBackend().convert(request)
    assert PdfReader(str(response.pdf_path)).metadata.title == "自定义标题"


def test_image_backend_convert_exif_rotated_dimensions(tmp_path):
    source = _write_exif_rotated_jpeg(tmp_path / "src" / "rot.jpg", size=(40, 20))
    request = BackendRequest(
        source=source,
        detected=_detected("jpg"),
        output_dir=tmp_path / "out",
        workdir=tmp_path / "work",
        options=ConvertOptions(),
    )
    response = ImageBackend().convert(request)
    reader = PdfReader(str(response.pdf_path))
    assert len(reader.pages) == 1
    images = _embedded_images(reader)
    assert any(int(i["/Width"]) == 20 and int(i["/Height"]) == 40 for i in images)
    notes = "\n".join(response.notes)
    # 20x40 px @ 96 dpi -> 15x30 pt, centred on A4.
    assert "image_px=20x40" in notes
    assert "rect=(290.1378, 405.9449, 15.0000, 30.0000)pt" in notes


def test_image_backend_convert_multiframe_tiff(tmp_path):
    source = _write_multiframe_tiff(tmp_path / "src" / "frames.tiff")
    request = BackendRequest(
        source=source,
        detected=_detected("tiff"),
        output_dir=tmp_path / "out",
        workdir=tmp_path / "work",
        options=ConvertOptions(frames="all"),
    )
    response = ImageBackend().convert(request)
    reader = PdfReader(str(response.pdf_path))
    assert len(reader.pages) == 2
    for page in reader.pages:
        assert float(page.mediabox.width) == pytest.approx(A4_W, abs=0.01)
        assert float(page.mediabox.height) == pytest.approx(A4_H, abs=0.01)
    assert "pages=2" in "\n".join(response.notes)


def test_merge_images_creates_one_pdf(tmp_path):
    img1 = _write_png(tmp_path / "in" / "a.png", size=(30, 30), color=(255, 0, 0))
    img2 = _write_png(tmp_path / "in" / "b.png", size=(40, 20), color=(0, 0, 255))
    output = tmp_path / "out" / "merged.pdf"
    response = merge_images([img1, img2], output, ConvertOptions())

    assert response.pdf_path == output
    assert response.backend_name == "image"
    assert output.exists()
    reader = PdfReader(str(output))
    assert len(reader.pages) == 2
    for page in reader.pages:
        assert float(page.mediabox.width) == pytest.approx(A4_W, abs=0.01)
    assert "pages=2" in "\n".join(response.notes)


def test_merge_images_reports_partial_failure(tmp_path):
    img1 = _write_png(tmp_path / "in" / "a.png", size=(30, 30))
    missing = tmp_path / "in" / "missing.png"
    output = tmp_path / "out" / "merged.pdf"
    with pytest.raises(BackendFailedError) as excinfo:
        merge_images([img1, missing], output, ConvertOptions())
    details = excinfo.value.details
    assert details["total"] == 2
    assert str(img1) in details["succeeded"]
    assert [f["path"] for f in details["failed"]] == [str(missing)]
    assert not output.exists()
