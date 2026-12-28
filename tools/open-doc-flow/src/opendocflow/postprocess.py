"""Post-conversion PDF normalisation.

Normal outputs are left untouched.  Only when pypdf cannot read a produced
PDF do we rebuild the page tree into a clean file, and every change is
recorded in notes.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from .errors import OutputInvalidError, OutputMissingError


def finalize_pdf(pdf_path: Path, workdir: Path) -> Tuple[Path, List[str]]:
    pdf = Path(pdf_path)
    if not pdf.exists() or not pdf.is_file():
        raise OutputMissingError(
            f"Backend did not produce a PDF: {pdf}", details={"path": str(pdf)}
        )
    try:
        size = pdf.stat().st_size
    except OSError as exc:
        raise OutputMissingError(
            f"Cannot stat produced PDF: {exc}", details={"path": str(pdf)}
        ) from exc
    if size <= 0:
        raise OutputInvalidError(
            "Backend produced an empty PDF", details={"path": str(pdf), "bytes": size}
        )
    try:
        with pdf.open("rb") as handle:
            header = handle.read(8)
    except OSError as exc:
        raise OutputInvalidError(
            f"Cannot read produced PDF: {exc}", details={"path": str(pdf)}
        ) from exc
    if not header.startswith(b"%PDF-"):
        raise OutputInvalidError(
            "Produced file is not a PDF (missing %PDF- header)",
            details={"path": str(pdf), "header": header.hex()},
        )

    try:
        from pypdf import PdfReader, PdfWriter
    except Exception:  # pragma: no cover - dependency is part of the project
        return pdf, ["pypdf unavailable; skipped postprocess validation"]

    try:
        reader = PdfReader(str(pdf), strict=False)
        if bool(getattr(reader, "is_encrypted", False)):
            raise OutputInvalidError(
                "Backend produced an encrypted PDF", details={"path": str(pdf)}
            )
        if len(reader.pages) <= 0:
            raise OutputInvalidError(
                "Backend produced a PDF with zero pages", details={"path": str(pdf)}
            )
        return pdf, []
    except OutputInvalidError:
        raise
    except Exception as first_error:  # noqa: BLE001 - attempt a rebuild
        try:
            reader = PdfReader(str(pdf), strict=False)
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            rebuilt = Path(workdir) / "rebuilt.pdf"
            with rebuilt.open("wb") as handle:
                writer.write(handle)
            return rebuilt, [
                f"rebuilt PDF page tree after read error: {type(first_error).__name__}: {first_error}"
            ]
        except Exception as exc:  # noqa: BLE001
            raise OutputInvalidError(
                f"Produced PDF is invalid: {type(exc).__name__}: {exc}",
                details={"path": str(pdf)},
            ) from exc
