# Third-party components and licenses

OpenDocFlow itself is licensed under Apache-2.0. It uses only open-source
components and deliberately avoids proprietary engines (no WPS, no Spire, no
online conversion APIs).

## Runtime Python dependencies

| Component | License | Use |
|---|---|---|
| Pillow | MIT-CMU (HPND) | Image decoding, EXIF transpose, multi-frame TIFF, alpha compositing |
| ReportLab | BSD-3-Clause | Precise image-to-PDF layout |
| pypdf | BSD-3-Clause | PDF structure verification and fallback page-tree rebuild |
| lxml | BSD-3-Clause | Strict XML parsing, OOXML/ODF manifest parsing, HTML sanitisation |
| fonttools | MIT | Font catalog / cmap coverage inspection |
| Markdown (Python-Markdown) | BSD-3-Clause | Markdown → HTML rendering |

## Optional external tools

| Component | License | Use |
|---|---|---|
| LibreOffice | MPL-2.0 | Headless Office/ODF/HTML conversion backend |
| Poppler utilities (`pdftotext`, `pdffonts`, `pdftoppm`, `pdfinfo`) | GPL-2.0 (utilities) | Optional independent verification CLI; pypdf fallback exists |

Poppler utilities are invoked as external processes and never linked into the
package. Operators who cannot ship GPL tools may omit them; verification then
falls back to pypdf (with reduced visual check coverage).

## Test-only dependencies

| Component | License |
|---|---|
| pytest | MIT |
| python-docx | MIT |
| openpyxl | MIT |
| python-pptx | MIT |

## Public validation fixtures

`scripts/validate_public_cases.py` downloads public test files from Apache POI,
python-docx, python-pptx, LibreOffice, recurser/exif-orientation-examples and
seaborn-data. They remain the property of their respective projects under
their own licenses and are **not** redistributed in this repository.
