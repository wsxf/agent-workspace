"""Constants and defaults."""
from __future__ import annotations

from typing import Dict, List, Tuple

APP_NAME = "OpenDocFlow"
PACKAGE_NAME = "opendocflow"
CLI_NAME = "odflow"
VERSION = "0.1.0"

SCHEMA_VERSION = "1.0"

# Page sizes in millimetres (width, height), portrait orientation.
PAGE_SIZES_MM: Dict[str, Tuple[float, float]] = {
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "B5": (176.0, 250.0),
    "LETTER": (215.9, 279.4),
    "LEGAL": (215.9, 355.6),
}

MM_TO_PT = 72.0 / 25.4

# Default limits for untrusted archives.
DEFAULT_MAX_INPUT_BYTES = 100 * 1024 * 1024
DEFAULT_MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_ZIP_ENTRIES = 10000
DEFAULT_MAX_COMPRESSION_RATIO = 200.0

DEFAULT_TIMEOUT_SECONDS = 120.0

# Extensions we can detect or convert.
OFFICE_WORD_EXTS = {"docx", "doc", "odt", "rtf"}
OFFICE_EXCEL_EXTS = {"xlsx", "xls", "ods", "csv", "tsv"}
OFFICE_SLIDE_EXTS = {"pptx", "ppt", "odp"}
TEXT_EXTS = {"txt", "md", "markdown", "html", "htm"}
IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp"}
PDF_EXTS = {"pdf"}
SUPPORTED_INPUT_EXTS = (
    OFFICE_WORD_EXTS
    | OFFICE_EXCEL_EXTS
    | OFFICE_SLIDE_EXTS
    | TEXT_EXTS
    | IMAGE_EXTS
    | PDF_EXTS
)
SUPPORTED_OUTPUT_EXTS = {"pdf"}

# Preferred open-source font families for generated documents and fallback.
PREFERRED_CJK_FONTS: List[str] = [
    "Noto Sans CJK SC",
    "Noto Serif CJK SC",
    "Source Han Sans SC",
    "PingFang SC",
    "Hiragino Sans GB",
    "Arial Unicode MS",
    "WenQuanYi Zen Hei",
    "SimSun",
]
PREFERRED_LATIN_FONTS: List[str] = [
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
    "Helvetica",
    "Arial",
]

# LibreOffice export profiles. Values are intentionally conservative:
# preserve layout, never enable SinglePageSheets, keep text searchable.
PDF_EXPORT_FILTERS: Dict[str, Dict[str, object]] = {
    "writer": {
        "SelectPdfVersion": 0,
        "UseTaggedPDF": True,
        "EmbedStandardFonts": True,
        "ReduceImageResolution": False,
        "UseLosslessCompression": True,
        "ExportFormFields": False,
        "ExportNotes": False,
        "IsAddStream": False,
    },
    "calc": {
        "SelectPdfVersion": 0,
        "UseTaggedPDF": True,
        "EmbedStandardFonts": True,
        "ReduceImageResolution": False,
        "UseLosslessCompression": True,
        "ExportFormFields": False,
        "ExportNotes": False,
        "IsAddStream": False,
        "SinglePageSheets": False,
        "ExportHiddenSheets": False,
    },
    "impress": {
        "SelectPdfVersion": 0,
        "UseTaggedPDF": True,
        "EmbedStandardFonts": True,
        "ReduceImageResolution": False,
        "UseLosslessCompression": True,
        "ExportFormFields": False,
        "ExportNotes": False,
        "ExportNotesPages": False,
        "ExportHiddenSlides": False,
        "IsAddStream": False,
    },
}
