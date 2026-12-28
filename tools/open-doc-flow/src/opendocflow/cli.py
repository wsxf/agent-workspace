"""Command line interface for OpenDocFlow."""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .api import Converter
from .backends.image import ImageBackend, merge_images
from .backends.libreoffice import LibreOfficeBackend
from .config import (
    CLI_NAME,
    PAGE_SIZES_MM,
    SUPPORTED_INPUT_EXTS,
    VERSION,
)
from .errors import OdfError
from .models import (
    BatchOptions,
    ConvertOptions,
    Mode,
    RepairLevel,
    Status,
    VerifyLevel,
)
from .report import (
    format_batch_summary,
    format_result_line,
    write_batch_report,
    write_result_report,
)
from .verify.content import extract_text
from .verify.fonts import verify_fonts
from .verify.pdf import verify_structure
from .verify.visual import verify_visual


def _add_convert_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mode", choices=[m.value for m in Mode], default=Mode.PARSE_FRIENDLY.value)
    parser.add_argument("--repair", choices=[r.value for r in RepairLevel], default=RepairLevel.SAFE.value)
    parser.add_argument("--verify", choices=[v.value for v in VerifyLevel], default=VerifyLevel.STANDARD.value)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--paper", default="A4")
    parser.add_argument("--margin-mm", type=float, default=10.0)
    parser.add_argument("--allow-upscale", action="store_true")
    parser.add_argument("--frames", choices=["all", "first"], default="all")
    parser.add_argument("--image-dpi", type=float, default=96.0)
    parser.add_argument("--encoding", default="auto")
    parser.add_argument("--font-dir", action="append", default=[])
    parser.add_argument("--backend", default=None)
    parser.add_argument("--content-sidecar", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--title", default=None)
    parser.add_argument("--json", action="store_true", help="print machine readable JSON")


def _options_from_args(args: argparse.Namespace) -> ConvertOptions:
    return ConvertOptions(
        mode=Mode(args.mode),
        repair=RepairLevel(args.repair),
        verify=VerifyLevel(args.verify),
        timeout=args.timeout,
        paper=args.paper,
        margin_mm=args.margin_mm,
        allow_upscale=bool(args.allow_upscale),
        frames=args.frames,
        image_dpi=args.image_dpi,
        encoding=args.encoding,
        font_dirs=list(args.font_dir or []),
        backend=args.backend,
        content_sidecar=bool(args.content_sidecar),
        overwrite=bool(args.overwrite),
        keep_temp=bool(args.keep_temp),
        title=args.title,
    )


def _cmd_convert(args: argparse.Namespace) -> int:
    options = _options_from_args(args)
    result = Converter(options=options).convert(args.input, args.output, options=options)
    if args.report:
        write_result_report(result, args.report)
    if args.json:
        print(result.to_json())
    else:
        print(format_result_line(result))
        if result.warnings:
            for warning in result.warnings:
                print(f"  warning[{warning.code}] {warning.message}")
    if result.status == Status.SUCCESS:
        return 0
    if result.status == Status.DEGRADED:
        return 2
    return 1


def _cmd_batch(args: argparse.Namespace) -> int:
    options = _options_from_args(args)
    batch_options = BatchOptions(
        jobs=args.jobs,
        recursive=bool(args.recursive),
        report_path=args.report,
    )
    batch_result = Converter(options=options).batch(
        args.inputs,
        args.output_dir,
        options=options,
        batch_options=batch_options,
    )
    if args.json:
        print(batch_result.to_json())
    else:
        print(format_batch_summary(batch_result))
    if batch_result.total == 0:
        return 0
    if batch_result.failed_count == batch_result.total:
        return 1
    if batch_result.failed_count or batch_result.degraded_count:
        return 2
    return 0


def _cmd_merge_images(args: argparse.Namespace) -> int:
    options = _options_from_args(args)
    try:
        response = merge_images([Path(p) for p in args.images], Path(args.output), options)
    except OdfError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "status": "failed",
                        "error": exc.to_dict(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"[FAILED] {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    payload = {
        "status": "success",
        "output": str(response.pdf_path),
        "backend": response.backend_name,
        "notes": response.notes,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[SUCCESS] merged {len(args.images)} image(s) -> {response.pdf_path}")
    return 0


def _collect_doctor() -> Dict[str, Any]:
    from . import __version__

    checks: Dict[str, Any] = {
        "version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "modules": {},
        "tools": {},
    }
    for module in ("PIL", "reportlab", "pypdf", "lxml", "fontTools", "markdown"):
        try:
            __import__(module)
            checks["modules"][module] = True
        except Exception:
            checks["modules"][module] = False
    for tool in ("pdftotext", "pdffonts", "pdftoppm", "pdfinfo"):
        checks["tools"][tool] = shutil.which(tool)
    lo = LibreOfficeBackend()
    lo_binary = None
    try:
        lo_binary = lo._resolve_binary()  # noqa: SLF001 - doctor diagnostic
    except Exception:
        lo_binary = None
    checks["libreoffice"] = {
        "binary": lo_binary,
        "available": bool(lo.available()),
        "version": lo.version(),
    }
    img = ImageBackend()
    checks["image_backend"] = {
        "available": bool(img.available()),
        "version": img.version(),
    }
    checks["ok"] = bool(
        checks["modules"].get("PIL")
        and checks["modules"].get("reportlab")
        and checks["modules"].get("pypdf")
        and (checks["libreoffice"]["available"] or checks["image_backend"]["available"])
    )
    return checks


def _cmd_doctor(args: argparse.Namespace) -> int:
    checks = _collect_doctor()
    if args.json:
        print(json.dumps(checks, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"OpenDocFlow {checks['version']} (Python {checks['python']})")
        for name, ok in checks["modules"].items():
            print(f"  module {name}: {'ok' if ok else 'MISSING'}")
        for name, path in checks["tools"].items():
            print(f"  tool   {name}: {path or 'MISSING'}")
        lo = checks["libreoffice"]
        print(f"  libreoffice: {lo['version'] or 'unavailable'} ({lo['binary'] or '-'})")
        print(f"  image backend: {'ok' if checks['image_backend']['available'] else 'unavailable'}")
        print(f"  overall: {'OK' if checks['ok'] else 'INCOMPLETE'}")
    return 0 if checks["ok"] else 3


def _cmd_formats(args: argparse.Namespace) -> int:
    data = {
        "target": "pdf",
        "inputs": sorted(SUPPORTED_INPUT_EXTS),
        "paper_sizes": sorted(PAGE_SIZES_MM.keys()),
        "planned": {
            "v0.2": ["pdf -> txt", "pdf -> images"],
            "v0.3": ["pdf -> markdown", "pdf -> html"],
            "later": ["pdf -> docx/xlsx/pptx"],
        },
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("Convert to PDF:", ", ".join(data["inputs"]))
        print("Paper sizes:", ", ".join(data["paper_sizes"]))
        print("Planned reverse directions:")
        for version, items in data["planned"].items():
            print(f"  {version}: " + ", ".join(items))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    pdf = Path(args.pdf)
    structure = verify_structure(pdf)
    fonts = verify_fonts(pdf)
    level = VerifyLevel(args.level)
    visual = verify_visual(pdf, level)
    text = extract_text(pdf)
    payload: Dict[str, Any] = {
        "pdf": str(pdf),
        "structure": {
            "ok": structure.ok,
            "status": structure.status,
            "pages": structure.pages,
            "issues": structure.issues,
            "notes": structure.notes,
        },
        "fonts": {
            "status": fonts.status,
            "issues": fonts.issues,
            "notes": fonts.notes,
            "fonts": fonts.fonts,
        },
        "visual": {
            "status": visual.status,
            "issues": visual.issues,
            "notes": visual.notes,
        },
        "extracted_chars": len(text),
    }
    status = "pass"
    if not structure.ok:
        status = "fail"
    elif fonts.issues or visual.issues:
        status = "partial"
    payload["status"] = status
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"[{status.upper()}] {pdf}")
        print(f"  pages: {structure.pages}")
        print(f"  structure: {structure.status}")
        print(f"  fonts: {fonts.status}")
        print(f"  visual: {visual.status}")
        for issue in structure.issues + fonts.issues + visual.issues:
            print(f"  issue: {issue}")
    if status == "pass":
        return 0
    if status == "partial":
        return 2
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=CLI_NAME,
        description="OpenDocFlow: tolerant, open-source document-to-PDF converter",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    subparsers = parser.add_subparsers(dest="command")

    convert_parser = subparsers.add_parser("convert", help="convert one file to PDF")
    convert_parser.add_argument("input")
    convert_parser.add_argument("-o", "--output", default=None)
    convert_parser.add_argument("--report", default=None)
    _add_convert_options(convert_parser)
    convert_parser.set_defaults(func=_cmd_convert)

    batch_parser = subparsers.add_parser("batch", help="convert files/directories to PDF")
    batch_parser.add_argument("inputs", nargs="+")
    batch_parser.add_argument("-o", "--output-dir", required=True)
    batch_parser.add_argument("--jobs", type=int, default=2)
    batch_parser.add_argument("--recursive", action="store_true")
    batch_parser.add_argument("--report", default=None)
    _add_convert_options(batch_parser)
    batch_parser.set_defaults(func=_cmd_batch)

    merge_parser = subparsers.add_parser("merge-images", help="merge images into one PDF")
    merge_parser.add_argument("images", nargs="+")
    merge_parser.add_argument("-o", "--output", required=True)
    _add_convert_options(merge_parser)
    merge_parser.set_defaults(func=_cmd_merge_images)

    doctor_parser = subparsers.add_parser("doctor", help="check environment")
    doctor_parser.add_argument("--json", action="store_true")
    doctor_parser.set_defaults(func=_cmd_doctor)

    formats_parser = subparsers.add_parser("formats", help="list supported formats")
    formats_parser.add_argument("--json", action="store_true")
    formats_parser.set_defaults(func=_cmd_formats)

    verify_parser = subparsers.add_parser("verify", help="verify an existing PDF")
    verify_parser.add_argument("pdf")
    verify_parser.add_argument("--level", choices=[v.value for v in VerifyLevel], default="standard")
    verify_parser.add_argument("--json", action="store_true")
    verify_parser.set_defaults(func=_cmd_verify)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except OdfError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"status": "failed", "error": exc.to_dict()}, ensure_ascii=False))
        else:
            print(f"error[{exc.code}]: {exc.message}", file=sys.stderr)
        return 3 if exc.stage in {"input", "security"} else 1
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
