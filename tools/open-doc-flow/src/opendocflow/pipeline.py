"""Single-file conversion pipeline for OpenDocFlow.

Stages: detect -> security/preflight -> repair -> preprocess/manifest ->
backend convert -> postprocess -> independent verify -> atomic publish.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .backends.registry import BackendRegistry, default_registry
from .detect import detect_format
from .errors import (
    BackendFailedError,
    ContentLossError,
    CorruptDocumentError,
    EncryptedDocumentError,
    FontIssueError,
    HiddenContentLeakError,
    InputNotFoundError,
    INTERNAL_ERROR,
    OdfError,
    OutputExistsError,
    OutputInvalidError,
    ParseError,
    RepairFailedError,
    UnsupportedFormatError,
    VerificationFailedError,
)
from .fonts.catalog import FontCatalog
from .fonts.coverage import analyze_text_coverage
from .models import (
    AttemptRecord,
    BackendRequest,
    BackendResponse,
    CheckStatus,
    ContentManifest,
    ConvertOptions,
    ConvertResult,
    DetectedFormat,
    ErrorInfo,
    Metrics,
    Mode,
    PreprocessOutcome,
    RepairRecord,
    RepairLevel,
    SourceInfo,
    Status,
    TargetInfo,
    VerificationResult,
    VerifyLevel,
    WarningRecord,
    atomic_write_text,
)
from .postprocess import finalize_pdf
from .preprocess.excel import preprocess_excel
from .preprocess.slides import preprocess_slides
from .preprocess.text import preprocess_text
from .preprocess.word import preprocess_word
from .repair.ooxml import REPAIRABLE_FMTS, repair_input
from .security import inspect_input
from .verify.content import verify_content
from .verify.fonts import verify_fonts
from .verify.pdf import verify_structure
from .verify.visual import verify_visual

_TEXT_FMTS = {"txt", "md", "markdown", "html", "htm", "csv", "tsv"}
_IMAGE_FMTS = {"jpg", "png", "gif", "bmp", "tif", "webp"}

# Font catalog is expensive to scan; cache per extra-dir set for the process.
_FONT_CATALOGS: Dict[Tuple[str, ...], FontCatalog] = {}
_FONT_LOCK = threading.Lock()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_sha256(path: Path) -> str:
    try:
        return _sha256(path)
    except OSError:
        return ""


def _source_info(source: Path, fmt: str = "unknown") -> SourceInfo:
    size = 0
    try:
        if source.is_file():
            size = source.stat().st_size
    except OSError:
        pass
    return SourceInfo(name=source.name, format=fmt, sha256=_safe_sha256(source), bytes=size)


def _resolve_output_path(source: Path, output: Optional[Any], overwrite: bool) -> Path:
    if output is None:
        if source.suffix.lower() == ".pdf":
            candidate = source.with_name(source.stem + ".converted.pdf")
        else:
            candidate = source.with_suffix(".pdf")
    else:
        candidate = Path(output)
        if candidate.exists() and candidate.is_dir():
            candidate = candidate / (source.stem + ".pdf")
        elif candidate.suffix.lower() != ".pdf":
            candidate = Path(str(candidate) + ".pdf")
    if candidate.exists() and not overwrite:
        raise OutputExistsError(
            f"Output already exists (use overwrite=True to replace): {candidate}",
            details={"output": str(candidate)},
        )
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OdfError(
            f"Cannot create output directory: {exc}",
            code=INTERNAL_ERROR,
            stage="output",
            details={"output": str(candidate)},
        ) from exc
    return candidate


def _empty_manifest(kind: str, note: str = "") -> ContentManifest:
    return ContentManifest(kind=kind, notes=[note] if note else [])


def _image_frame_count(path: Path, options: ConvertOptions) -> Optional[int]:
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        with Image.open(str(path)) as image:
            if (options.frames or "all").lower() == "first":
                return 1
            return max(1, int(getattr(image, "n_frames", 1)))
    except Exception:
        return None


def _make_font_catalog(options: ConvertOptions) -> Optional[FontCatalog]:
    if os.environ.get("ODFLOW_DISABLE_FONT_SCAN") == "1":
        return None
    dirs = tuple(str(Path(p).expanduser().resolve()) for p in (options.font_dirs or []))
    with _FONT_LOCK:
        cached = _FONT_CATALOGS.get(dirs)
        if cached is not None:
            return cached
        try:
            catalog = FontCatalog(extra_dirs=[Path(p) for p in dirs] if dirs else None)
        except Exception:
            return None
        _FONT_CATALOGS[dirs] = catalog
        return catalog


@dataclass
class _Ctx:
    job_id: str
    options: ConvertOptions
    source: SourceInfo
    start: float
    detected: Optional[DetectedFormat] = None
    backend: Optional[str] = None
    attempts: List[AttemptRecord] = field(default_factory=list)
    repairs: List[RepairRecord] = field(default_factory=list)
    warnings: List[WarningRecord] = field(default_factory=list)
    verification: VerificationResult = field(default_factory=VerificationResult)
    pages: int = 0
    degraded: bool = False
    extra_missing_codepoints: List[str] = field(default_factory=list)


def _run_attempt(
    ctx: _Ctx, strategy: str, func: Callable[[], BackendResponse]
) -> BackendResponse:
    number = len(ctx.attempts) + 1
    t0 = time.monotonic()
    try:
        response = func()
        elapsed = int((time.monotonic() - t0) * 1000)
        ctx.attempts.append(
            AttemptRecord(
                number=number,
                strategy=strategy,
                duration_ms=elapsed,
                status="success",
            )
        )
        return response
    except OdfError as exc:
        elapsed = int((time.monotonic() - t0) * 1000)
        ctx.attempts.append(
            AttemptRecord(
                number=number,
                strategy=strategy,
                duration_ms=elapsed,
                status="failed",
                error_code=exc.code,
            )
        )
        raise
    except Exception as exc:  # noqa: BLE001 - wrap unexpected backend errors
        elapsed = int((time.monotonic() - t0) * 1000)
        ctx.attempts.append(
            AttemptRecord(
                number=number,
                strategy=strategy,
                duration_ms=elapsed,
                status="failed",
                error_code=INTERNAL_ERROR,
            )
        )
        raise BackendFailedError(
            f"Backend crashed: {type(exc).__name__}: {exc}",
            details={"backend": ctx.backend, "strategy": strategy},
        ) from exc


def _convert_impl(
    source: Path,
    output: Optional[Any],
    options: ConvertOptions,
    registry: BackendRegistry,
    workdir: Path,
    ctx: _Ctx,
) -> ConvertResult:
    if not source.exists() or not source.is_file():
        raise InputNotFoundError(
            f"Input file not found: {source}", details={"path": str(source)}
        )

    output_path = _resolve_output_path(source, output, options.overwrite)

    detected = detect_format(source)
    ctx.detected = detected
    if detected.fmt == "unknown":
        raise UnsupportedFormatError(
            f"Unsupported input format: {source.name}",
            details={"detected": detected.to_dict()},
        )
    if detected.fmt == "pdf":
        raise UnsupportedFormatError(
            "PDF as input is reserved for a future bidirectional release",
            details={"detected": detected.to_dict()},
        )

    # 1) Security / preflight.
    security = inspect_input(source, detected, options)
    for warning in security.warnings:
        ctx.warnings.append(warning)
    if security.encrypted:
        raise EncryptedDocumentError(
            f"Encrypted input is not supported ({security.encryption_kind or 'unknown'})",
            details={"encryption_kind": security.encryption_kind},
        )

    # 2) Safe repair of container/XML damage before conversion.
    current_input = source
    if detected.fmt in REPAIRABLE_FMTS:
        try:
            repair = repair_input(source, detected, workdir, options)
        except RepairFailedError as exc:
            ctx.warnings.append(
                WarningRecord(
                    code="REPAIR_FAILED",
                    stage="repair",
                    message=exc.message,
                )
            )
            ctx.degraded = True
            repair = None
        if repair is not None:
            if repair.repaired:
                current_input = repair.path
                ctx.repairs.extend(repair.records)
            for note in repair.notes:
                if note.startswith("before_sha256") or note.startswith("after_sha256"):
                    continue

    # 3) Preprocess + content manifest.
    manifest: ContentManifest
    backend_detected = detected
    preprocess_notes: List[str] = []
    if detected.fmt == "docx":
        try:
            prep = preprocess_word(current_input, detected, workdir, options)
        except (CorruptDocumentError, ParseError) as exc:
            ctx.warnings.append(
                WarningRecord("MANIFEST_UNAVAILABLE", "preprocess", exc.message)
            )
            ctx.degraded = True
            prep = PreprocessOutcome(
                path=current_input,
                manifest=_empty_manifest("word", "manifest extraction failed"),
                family="writer",
                notes=[f"manifest failed: {exc.message}"],
            )
        current_input = prep.path
        manifest = prep.manifest
        ctx.repairs.extend(prep.repairs)
        ctx.warnings.extend(prep.warnings)
        preprocess_notes.extend(prep.notes)
    elif detected.fmt == "xlsx":
        try:
            prep = preprocess_excel(current_input, detected, workdir, options)
        except (CorruptDocumentError, ParseError) as exc:
            ctx.warnings.append(
                WarningRecord("MANIFEST_UNAVAILABLE", "preprocess", exc.message)
            )
            ctx.degraded = True
            prep = PreprocessOutcome(
                path=current_input,
                manifest=_empty_manifest("excel", "manifest extraction failed"),
                family="calc",
                notes=[f"manifest failed: {exc.message}"],
            )
        current_input = prep.path
        manifest = prep.manifest
        ctx.repairs.extend(prep.repairs)
        ctx.warnings.extend(prep.warnings)
        preprocess_notes.extend(prep.notes)
    elif detected.fmt == "pptx":
        try:
            prep = preprocess_slides(current_input, detected, workdir, options)
        except (CorruptDocumentError, ParseError) as exc:
            ctx.warnings.append(
                WarningRecord("MANIFEST_UNAVAILABLE", "preprocess", exc.message)
            )
            ctx.degraded = True
            prep = PreprocessOutcome(
                path=current_input,
                manifest=_empty_manifest("slides", "manifest extraction failed"),
                family="impress",
                notes=[f"manifest failed: {exc.message}"],
            )
        current_input = prep.path
        manifest = prep.manifest
        ctx.repairs.extend(prep.repairs)
        ctx.warnings.extend(prep.warnings)
        preprocess_notes.extend(prep.notes)
    elif detected.fmt in _TEXT_FMTS:
        prep = preprocess_text(current_input, detected, workdir, options)
        current_input = prep.path
        manifest = prep.manifest
        ctx.repairs.extend(prep.repairs)
        ctx.warnings.extend(prep.warnings)
        preprocess_notes.extend(prep.notes)
        # Prepared output is always safe UTF-8 HTML consumed by Writer.
        backend_detected = DetectedFormat(
            fmt="html",
            family="html",
            container="raw",
            mime="text/html",
            confidence=1.0,
            extension_hint="html",
            notes=["preprocessed_html"],
        )
    elif detected.family == "image":
        frames = _image_frame_count(current_input, options)
        manifest = ContentManifest(
            kind="image",
            required_markers=[],
            excluded_markers=[],
            layout_hints={"frames": options.frames},
            expected_pages=frames,
            notes=["image input: content marker check skipped"],
        )
    else:
        manifest = _empty_manifest(
            detected.fmt, f"no structured manifest for {detected.fmt}"
        )

    # 4) Source-level glyph coverage diagnosis (never fails conversion by itself).
    catalog = _make_font_catalog(options)
    if catalog is not None and manifest.required_markers:
        try:
            report = analyze_text_coverage(manifest.required_markers, catalog)
            if report.missing_codepoints:
                ctx.extra_missing_codepoints = [
                    "U+%04X" % cp for cp in report.missing_codepoints[:50]
                ]
                message = (
                    "source text has codepoints not covered by local fonts: "
                    + ", ".join(ctx.extra_missing_codepoints[:10])
                )
                if len(ctx.extra_missing_codepoints) > 10:
                    message += f" (+{len(ctx.extra_missing_codepoints) - 10} more)"
                ctx.warnings.append(
                    WarningRecord("FONT_COVERAGE", "fonts", message)
                )
                if options.verify == VerifyLevel.STRICT:
                    ctx.degraded = True
        except Exception:  # noqa: BLE001 - diagnostics only
            pass

    # 5) Backend conversion (isolated per attempt).
    backend = registry.select(
        backend_detected, "pdf", preferred=options.backend
    )
    ctx.backend = backend.name
    backend_out = workdir / "backend"
    backend_out.mkdir(parents=True, exist_ok=True)
    request = BackendRequest(
        source=current_input,
        detected=backend_detected,
        output_dir=backend_out,
        workdir=workdir,
        options=options,
        manifest=manifest,
    )
    strategy = "repaired" if ctx.repairs or current_input != source else "original"
    response = _run_attempt(ctx, strategy, lambda: backend.convert(request))

    # 6) Postprocess -> validate -> verify independently.
    final_pdf, post_notes = finalize_pdf(response.pdf_path, workdir)
    if post_notes:
        preprocess_notes.extend(post_notes)

    structure = verify_structure(final_pdf)
    ctx.pages = structure.pages
    if structure.status == CheckStatus.FAIL.value or not structure.ok:
        ctx.verification = VerificationResult(
            structure=structure.status,
            notes=list(structure.issues) + list(structure.notes),
            passed=False,
        )
        raise OutputInvalidError(
            "PDF structure verification failed: " + "; ".join(structure.issues[:5]),
            details={"issues": structure.issues},
        )

    content_check = verify_content(final_pdf, manifest, options.verify)
    font_check = verify_fonts(final_pdf)
    visual_check = verify_visual(
        final_pdf,
        options.verify,
        expected_pages=manifest.expected_pages,
        workdir=workdir,
    )

    verification = VerificationResult(
        structure=structure.status,
        content=content_check.content_status,
        fonts=font_check.status,
        visibility=content_check.visibility_status,
        visual=visual_check.status,
        missing_markers=list(content_check.missing_markers),
        missing_codepoints=list(ctx.extra_missing_codepoints),
        excluded_hits=list(content_check.excluded_hits),
        font_issues=list(font_check.issues),
        notes=(
            list(content_check.notes)
            + list(font_check.notes)
            + list(visual_check.notes)
            + list(post_notes)
        ),
    )
    ctx.verification = verification

    if content_check.missing_markers:
        verification.passed = False if options.verify == VerifyLevel.STRICT else verification.passed
        quotient = f"{len(content_check.missing_markers)} required marker(s) missing"
        ctx.warnings.append(
            WarningRecord(
                code="CONTENT_MISSING",
                stage="verify",
                message=quotient + ": " + "; ".join(content_check.missing_markers[:3]),
            )
        )
        if options.verify == VerifyLevel.STRICT:
            raise ContentLossError(
                "Required content not found in PDF: "
                + "; ".join(content_check.missing_markers[:5]),
                details={"missing_markers": content_check.missing_markers},
            )
        ctx.degraded = True

    if content_check.excluded_hits:
        verification.passed = False
        raise HiddenContentLeakError(
            "Hidden/excluded content leaked into PDF: "
            + "; ".join(content_check.excluded_hits[:5]),
            details={"excluded_hits": content_check.excluded_hits},
        )

    if font_check.issues:
        ctx.warnings.append(
            WarningRecord(
                code="FONT_ISSUE",
                stage="verify",
                message="; ".join(font_check.issues[:5]),
            )
        )
        if font_check.status == CheckStatus.FAIL.value:
            verification.passed = False
            raise FontIssueError(
                "Font verification failed: " + "; ".join(font_check.issues[:5]),
                details={"issues": font_check.issues},
            )
        ctx.degraded = True

    if visual_check.issues or visual_check.status == CheckStatus.PARTIAL.value:
        ctx.warnings.append(
            WarningRecord(
                code="VISUAL_CHECK",
                stage="verify",
                message="; ".join(visual_check.issues[:5]) or "visual check partial",
            )
        )
        ctx.degraded = True

    if ctx.degraded:
        verification.passed = verification.passed and not (
            content_check.content_status == CheckStatus.FAIL.value
            or content_check.visibility_status == CheckStatus.FAIL.value
            or font_check.status == CheckStatus.FAIL.value
        )

    status = Status.DEGRADED if ctx.degraded else Status.SUCCESS

    # 7) Atomic publish to the requested output path.
    tmp_target = output_path.parent / (
        "." + output_path.name + "." + uuid.uuid4().hex[:8] + ".tmp"
    )
    try:
        shutil.copyfile(str(final_pdf), str(tmp_target))
        os.replace(str(tmp_target), str(output_path))
    except OSError as exc:
        try:
            if tmp_target.exists():
                tmp_target.unlink()
        except OSError:
            pass
        raise OdfError(
            f"Failed to publish output PDF: {exc}",
            code=INTERNAL_ERROR,
            stage="output",
            details={"output": str(output_path)},
        ) from exc

    target = TargetInfo(
        format="pdf",
        path=str(output_path),
        sha256=_sha256(output_path),
        bytes=output_path.stat().st_size,
    )
    sidecar_path: Optional[str] = None
    if options.content_sidecar:
        sidecar = output_path.with_name(output_path.name + ".content.json")
        atomic_write_text(
            sidecar,
            json.dumps(
                {
                    "source": ctx.source.to_dict(),
                    "manifest": manifest.to_dict(),
                    "repaired": bool(ctx.repairs),
                    "backend": ctx.backend,
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        sidecar_path = str(sidecar)

    metrics = Metrics(
        pages=structure.pages,
        duration_ms=int((time.monotonic() - ctx.start) * 1000),
        output_bytes=target.bytes or 0,
        source_bytes=ctx.source.bytes,
    )
    return ConvertResult(
        job_id=ctx.job_id,
        source=SourceInfo(
            name=ctx.source.name,
            format=detected.fmt,
            sha256=ctx.source.sha256,
            bytes=ctx.source.bytes,
        ),
        target=target,
        status=status,
        mode=options.mode.value if isinstance(options.mode, Mode) else str(options.mode),
        backend=ctx.backend,
        attempts=list(ctx.attempts),
        repairs=list(ctx.repairs),
        warnings=list(ctx.warnings),
        verification=verification,
        metrics=metrics,
        error=None,
        sidecar_path=sidecar_path,
        detected=detected,
    )


def convert_file(
    source: Path,
    output: Optional[Any] = None,
    options: Optional[ConvertOptions] = None,
    registry: Optional[BackendRegistry] = None,
    job_id: Optional[str] = None,
) -> ConvertResult:
    """Convert one file to PDF and return a structured result.

    Expected failures are returned as ``Status.FAILED`` with ``error`` set;
    this function does not raise for input/backend problems.
    """
    options = options or ConvertOptions()
    source = Path(source)
    job_id = job_id or ("job-" + uuid.uuid4().hex[:8])
    start = time.monotonic()
    base_source = _source_info(source)
    ctx = _Ctx(job_id=job_id, options=options, source=base_source, start=start)
    registry = registry or default_registry()
    workdir: Optional[Path] = None
    result: Optional[ConvertResult] = None
    try:
        workdir = Path(tempfile.mkdtemp(prefix="odflow-job-"))
        result = _convert_impl(source, output, options, registry, workdir, ctx)
        return result
    except OdfError as exc:
        result = _error_result(ctx, exc, workdir)
        return result
    except Exception as exc:  # noqa: BLE001 - never leak unstructured exceptions
        wrapped = OdfError(
            f"{type(exc).__name__}: {exc}",
            code=INTERNAL_ERROR,
            stage="pipeline",
        )
        result = _error_result(ctx, wrapped, workdir)
        return result
    finally:
        if workdir is not None and not options.keep_temp:
            shutil.rmtree(str(workdir), ignore_errors=True)


def _error_result(ctx: _Ctx, exc: OdfError, workdir: Optional[Path]) -> ConvertResult:
    warnings = list(ctx.warnings)
    if ctx.options.keep_temp and workdir is not None:
        warnings.append(
            WarningRecord("TEMP_KEPT", "cleanup", f"workdir kept at {workdir}")
        )
    detected = ctx.detected
    fmt = detected.fmt if detected else ctx.source.format
    source = SourceInfo(
        name=ctx.source.name,
        format=fmt,
        sha256=ctx.source.sha256,
        bytes=ctx.source.bytes,
    )
    verification = ctx.verification
    if not verification.notes and verification.structure == CheckStatus.SKIPPED.value:
        verification = VerificationResult(
            structure=CheckStatus.SKIPPED.value,
            notes=["conversion failed before verification completed"],
            passed=False,
        )
    error_info = ErrorInfo(
        code=exc.code,
        message=exc.message,
        stage=exc.stage,
        retryable=bool(exc.retryable),
        detail=(
            json.dumps(exc.details, ensure_ascii=False, default=str)
            if isinstance(exc.details, (dict, list))
            else (str(exc.details) if exc.details is not None else None)
        ),
    )
    return ConvertResult(
        job_id=ctx.job_id,
        source=source,
        target=None,
        status=Status.FAILED,
        mode=(
            ctx.options.mode.value
            if isinstance(ctx.options.mode, Mode)
            else str(ctx.options.mode)
        ),
        backend=ctx.backend,
        attempts=list(ctx.attempts),
        repairs=list(ctx.repairs),
        warnings=warnings,
        verification=verification,
        metrics=Metrics(
            pages=ctx.pages,
            duration_ms=int((time.monotonic() - ctx.start) * 1000),
            output_bytes=0,
            source_bytes=ctx.source.bytes,
        ),
        error=error_info,
        detected=detected,
    )
