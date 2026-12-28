"""Image to PDF backend (WPS Photo2Pdf layout formula).

Every raster frame is placed on its own page.  Physical image size is fixed by
``ConvertOptions.image_dpi`` (default 96) regardless of embedded DPI metadata,
matching WPS Photo2Pdf behaviour.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .. import config
from ..errors import (
    BackendFailedError,
    BackendUnavailableError,
    InputNotFoundError,
    OdfError,
    OutputMissingError,
)
from ..models import BackendRequest, BackendResponse, ConvertOptions, DetectedFormat
from .base import Backend

try:  # Pillow is an optional runtime dependency
    import PIL
    from PIL import Image, ImageOps, UnidentifiedImageError

    _PIL_OK = True
except Exception:  # pragma: no cover - only hit when Pillow is missing
    PIL = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    UnidentifiedImageError = Exception  # type: ignore[assignment,misc]
    _PIL_OK = False

try:  # reportlab is required to emit PDFs with exact page boxes
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as rl_canvas

    _REPORTLAB_OK = True
except Exception:  # pragma: no cover - only hit when reportlab is missing
    ImageReader = None  # type: ignore[assignment]
    rl_canvas = None  # type: ignore[assignment]
    _REPORTLAB_OK = False


IMAGE_BACKEND_NAME = "image"
DEFAULT_IMAGE_DPI = 96.0
AUTHOR = "OpenDocFlow"


def mm_to_pt(value_mm: float) -> float:
    """Convert millimetres to PostScript points."""
    return float(value_mm) * 72.0 / 25.4


def page_size_pt(paper: str) -> Tuple[float, float]:
    """Return the page width/height in points for a named paper size."""
    key = (paper or "").strip().upper()
    if key not in config.PAGE_SIZES_MM:
        raise ValueError(f"Unknown paper size: {paper!r}")
    width_mm, height_mm = config.PAGE_SIZES_MM[key]
    return mm_to_pt(width_mm), mm_to_pt(height_mm)


def compute_image_rect(
    page_w: float,
    page_h: float,
    margin: float,
    img_w: float,
    img_h: float,
    allow_upscale: bool = False,
) -> Tuple[float, float, float, float]:
    """Compute the centred image rectangle ``(x, y_top, width, height)`` in pt.

    ``y_top`` is measured from the top edge of the page; callers that draw with
    a bottom-left origin must convert via ``page_h - y_top - height``.
    """
    for name, value in (
        ("page_w", page_w),
        ("page_h", page_h),
        ("margin", margin),
        ("img_w", img_w),
        ("img_h", img_h),
    ):
        if value is None or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")
    if page_w <= 0 or page_h <= 0:
        raise ValueError("page_w and page_h must be > 0")
    if margin < 0:
        raise ValueError("margin must be >= 0")
    if 2 * margin >= page_w or 2 * margin >= page_h:
        raise ValueError("margin leaves no drawable area on the page")
    if img_w <= 0 or img_h <= 0:
        raise ValueError("img_w and img_h must be > 0")

    avail_w = page_w - 2 * margin
    avail_h = page_h - 2 * margin
    scale = min(avail_w / img_w, avail_h / img_h)
    if not allow_upscale:
        scale = min(1.0, scale)

    draw_w = img_w * scale
    draw_h = img_h * scale
    x = (page_w - draw_w) / 2.0
    y_top = (page_h - draw_h) / 2.0
    return x, y_top, draw_w, draw_h


def _pil_version() -> Optional[str]:
    if not _PIL_OK:
        return None
    return getattr(PIL, "__version__", None)


def _transpose_frame(frame: Any) -> Any:
    """Apply EXIF orientation (1-8); never fail on malformed EXIF data."""
    try:
        return ImageOps.exif_transpose(frame)
    except Exception:
        return frame


def _to_rgb_on_white(image: Any) -> Any:
    """Flatten alpha/transparency onto a white background, or convert to RGB."""
    mode = getattr(image, "mode", "")
    has_alpha = mode in ("RGBA", "LA", "PA", "RGBa", "La") or (
        mode == "P" and "transparency" in getattr(image, "info", {})
    )
    if has_alpha:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        flattened = Image.alpha_composite(background, rgba)
        return flattened.convert("RGB")
    return image.convert("RGB")


def load_image_pages(
    path: Path, options: ConvertOptions
) -> List[Tuple["Image.Image", float, float]]:
    """Decode an image into RGB frames: ``[(image, px_w, px_h), ...]``."""
    image_path = Path(path)
    if not image_path.exists():
        raise InputNotFoundError(
            f"Image not found: {image_path}", details={"path": str(image_path)}
        )
    if not _PIL_OK:
        raise BackendUnavailableError("Pillow is required for image conversion")

    frames_mode = str(getattr(options, "frames", "all") or "all").strip().lower()
    keep_all = frames_mode == "all"
    pages: List[Tuple["Image.Image", float, float]] = []

    try:
        with Image.open(image_path) as handle:
            n_frames = int(getattr(handle, "n_frames", 1) or 1)
            if n_frames > 1 and not keep_all:
                indices = [0]
            else:
                indices = list(range(n_frames))
            for index in indices:
                try:
                    if index > 0:
                        handle.seek(index)
                    frame = handle.copy()
                except EOFError:
                    break
                frame = _transpose_frame(frame)
                rgb = _to_rgb_on_white(frame)
                pages.append((rgb, float(rgb.width), float(rgb.height)))
    except OdfError:
        raise
    except UnidentifiedImageError as exc:
        raise BackendFailedError(
            f"Unrecognised or unsupported image: {image_path.name}",
            details={"path": str(image_path), "error": str(exc)},
        ) from exc
    except Exception as exc:
        raise BackendFailedError(
            f"Failed to decode image {image_path.name}: {exc}",
            details={"path": str(image_path), "error": str(exc)},
        ) from exc

    if not pages:
        raise BackendFailedError(
            f"No image frames decoded: {image_path.name}",
            details={"path": str(image_path)},
        )
    return pages


def _render_pages_to_pdf(
    pages: List[Tuple["Image.Image", float, float]],
    target: Path,
    options: ConvertOptions,
    workdir: Path,
    title: str,
) -> Tuple[int, List[str]]:
    """Render decoded frames into a PDF at ``target`` (atomic replace)."""
    if not (_PIL_OK and _REPORTLAB_OK):
        raise BackendUnavailableError("Pillow and reportlab are required for image conversion")

    page_w, page_h = page_size_pt(options.paper)
    margin = mm_to_pt(options.margin_mm)
    dpi = float(options.image_dpi if options.image_dpi is not None else DEFAULT_IMAGE_DPI)
    if not math.isfinite(dpi) or dpi <= 0:
        raise BackendFailedError(
            f"options.image_dpi must be a positive number, got {options.image_dpi!r}"
        )

    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    notes: List[str] = [
        f"pages={len(pages)}",
        f"page_size_pt=({page_w:.4f}, {page_h:.4f})",
        f"margin_pt={margin:.4f}",
        f"dpi={dpi:g}",
    ]

    with tempfile.TemporaryDirectory(prefix="odf-image-", dir=str(workdir)) as tmp_name:
        tmp_dir = Path(tmp_name)
        tmp_pdf = tmp_dir / "output.pdf"
        canv = rl_canvas.Canvas(str(tmp_pdf), pagesize=(page_w, page_h))
        try:
            canv.setTitle(title)
            canv.setAuthor(AUTHOR)
            if hasattr(canv, "setCreator"):
                canv.setCreator(AUTHOR)
        except Exception:
            pass

        try:
            for index, (img, px_w, px_h) in enumerate(pages, start=1):
                w_pt = px_w * 72.0 / dpi
                h_pt = px_h * 72.0 / dpi
                try:
                    x, y_top, draw_w, draw_h = compute_image_rect(
                        page_w,
                        page_h,
                        margin,
                        w_pt,
                        h_pt,
                        allow_upscale=bool(options.allow_upscale),
                    )
                except ValueError as exc:
                    raise BackendFailedError(
                        f"Invalid page/image geometry on page {index}: {exc}"
                    ) from exc

                y_bottom = page_h - y_top - draw_h
                img_path = tmp_dir / f"page-{index:04d}.png"
                img.save(str(img_path), format="PNG")
                canv.setPageSize((page_w, page_h))
                canv.drawImage(
                    ImageReader(str(img_path)),
                    x,
                    y_bottom,
                    width=draw_w,
                    height=draw_h,
                    preserveAspectRatio=False,
                    anchor="c",
                    mask=None,
                )
                canv.showPage()
                notes.append(
                    "page {i}: rect=({x:.4f}, {y:.4f}, {w:.4f}, {h:.4f})pt "
                    "image_px={pw}x{ph}".format(
                        i=index,
                        x=x,
                        y=y_top,
                        w=draw_w,
                        h=draw_h,
                        pw=int(px_w),
                        ph=int(px_h),
                    )
                )
            canv.save()
        except OdfError:
            raise
        except Exception as exc:
            raise BackendFailedError(
                f"Failed to render images into PDF: {exc}",
                details={"target": str(target)},
            ) from exc

        if not tmp_pdf.exists() or tmp_pdf.stat().st_size == 0:
            raise OutputMissingError(
                "Image backend produced no PDF output", details={"target": str(target)}
            )
        if target.exists():
            target.unlink()
        tmp_pdf.replace(target)

    if not target.exists():
        raise OutputMissingError(f"PDF output missing: {target}", details={"target": str(target)})
    return len(pages), notes


class ImageBackend(Backend):
    """Convert raster images (PNG/JPEG/TIFF/GIF/WebP/...) into PDF pages."""

    name = IMAGE_BACKEND_NAME

    def supports(self, detected: DetectedFormat, target: str = "pdf") -> bool:
        if str(target or "").lower() != "pdf":
            return False
        return getattr(detected, "family", None) == "image"

    def available(self) -> bool:
        return bool(_PIL_OK and _REPORTLAB_OK)

    def version(self) -> Optional[str]:
        return _pil_version()

    def convert(self, request: BackendRequest) -> BackendResponse:
        if not self.available():
            raise BackendUnavailableError(
                "Image backend requires Pillow and reportlab",
                details={"pil": _PIL_OK, "reportlab": _REPORTLAB_OK},
            )
        source = Path(request.source)
        output_dir = Path(request.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"{source.stem}.pdf"
        if target.exists():
            target.unlink()

        options = request.options
        pages = load_image_pages(source, options)
        workdir = Path(request.workdir)
        title = options.title or source.stem
        page_count, notes = _render_pages_to_pdf(
            pages=pages,
            target=target,
            options=options,
            workdir=workdir,
            title=title,
        )
        notes.append(f"source={source.name}")
        return BackendResponse(
            pdf_path=target,
            backend_name=self.name,
            backend_version=self.version(),
            notes=notes,
        )


def merge_images(
    paths: List[Path], output_pdf: Path, options: ConvertOptions
) -> BackendResponse:
    """Append every frame of every image into a single PDF.

    Fails atomically: if any input fails, ``BackendFailedError`` is raised with
    ``details={"succeeded": [...], "failed": [...]}`` and no partial PDF is
    written.  All-success is the supported path.
    """
    if not (_PIL_OK and _REPORTLAB_OK):
        raise BackendUnavailableError("Pillow and reportlab are required for image conversion")

    output_pdf = Path(output_pdf)
    all_pages: List[Tuple["Image.Image", float, float]] = []
    succeeded: List[str] = []
    failed: List[Dict[str, str]] = []
    total = 0

    for raw in paths or []:
        total += 1
        image_path = Path(raw)
        try:
            pages = load_image_pages(image_path, options)
        except OdfError as exc:
            failed.append(
                {
                    "path": str(image_path),
                    "code": str(getattr(exc, "code", "BACKEND_FAILED")),
                    "message": str(getattr(exc, "message", exc)),
                }
            )
            continue
        succeeded.append(str(image_path))
        all_pages.extend(pages)

    if failed:
        raise BackendFailedError(
            f"merge_images failed for {len(failed)} of {total} file(s)",
            details={"total": total, "succeeded": succeeded, "failed": failed},
        )
    if not all_pages:
        raise BackendFailedError(
            "merge_images received no images",
            details={"total": total, "succeeded": succeeded, "failed": failed},
        )

    if output_pdf.exists():
        output_pdf.unlink()
    title = options.title or output_pdf.stem
    _, notes = _render_pages_to_pdf(
        pages=all_pages,
        target=output_pdf,
        options=options,
        workdir=output_pdf.parent,
        title=title,
    )
    notes.append(f"sources={len(succeeded)}")
    return BackendResponse(
        pdf_path=output_pdf,
        backend_name=IMAGE_BACKEND_NAME,
        backend_version=_pil_version(),
        notes=notes,
    )
