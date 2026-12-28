"""Public data contracts for OpenDocFlow.

These types are shared by the CLI, the Python API, backends and verifiers.
Keep them JSON-serialisable and free of runtime-only objects.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class Status(str, Enum):
    SUCCESS = "success"
    DEGRADED = "degraded"
    FAILED = "failed"


class Mode(str, Enum):
    PARSE_FRIENDLY = "parse-friendly"
    FIDELITY = "fidelity"


class RepairLevel(str, Enum):
    OFF = "off"
    SAFE = "safe"


class VerifyLevel(str, Enum):
    BASIC = "basic"
    STANDARD = "standard"
    STRICT = "strict"


class CheckStatus(str, Enum):
    PASS = "pass"
    PARTIAL = "partial"
    FAIL = "fail"
    SKIPPED = "skipped"


@dataclass
class DetectedFormat:
    fmt: str
    family: str
    container: str
    mime: Optional[str] = None
    confidence: float = 0.0
    extension_hint: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConvertOptions:
    mode: Mode = Mode.PARSE_FRIENDLY
    repair: RepairLevel = RepairLevel.SAFE
    verify: VerifyLevel = VerifyLevel.STANDARD
    timeout: float = 120.0
    paper: str = "A4"
    margin_mm: float = 10.0
    allow_upscale: bool = False
    frames: str = "all"  # all | first
    image_dpi: float = 96.0
    encoding: str = "auto"
    font_dirs: List[str] = field(default_factory=list)
    backend: Optional[str] = None
    max_input_bytes: int = 100 * 1024 * 1024
    max_uncompressed_bytes: int = 512 * 1024 * 1024
    max_zip_entries: int = 10000
    max_compression_ratio: float = 200.0
    content_sidecar: bool = False
    overwrite: bool = False
    keep_temp: bool = False
    title: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["mode"] = self.mode.value
        data["repair"] = self.repair.value
        data["verify"] = self.verify.value
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ConvertOptions":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        cleaned = {k: v for k, v in (data or {}).items() if k in known}
        if "mode" in cleaned:
            cleaned["mode"] = Mode(cleaned["mode"])
        if "repair" in cleaned:
            cleaned["repair"] = RepairLevel(cleaned["repair"])
        if "verify" in cleaned:
            cleaned["verify"] = VerifyLevel(cleaned["verify"])
        return cls(**cleaned)


@dataclass
class BatchOptions:
    jobs: int = 2
    timeout: Optional[float] = None
    recursive: bool = False
    report_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ContentManifest:
    kind: str
    required_markers: List[str] = field(default_factory=list)
    excluded_markers: List[str] = field(default_factory=list)
    layout_hints: Dict[str, Any] = field(default_factory=dict)
    expected_pages: Optional[int] = None
    text_chars: int = 0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SecurityReport:
    encrypted: bool = False
    encryption_kind: Optional[str] = None
    warnings: List[WarningRecord] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "encrypted": self.encrypted,
            "encryption_kind": self.encryption_kind,
            "warnings": [w.to_dict() for w in self.warnings],
            "notes": self.notes,
        }


@dataclass
class RepairOutcome:
    path: Path
    repaired: bool = False
    healthy: bool = True
    records: List[RepairRecord] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class PreprocessOutcome:
    path: Path
    manifest: ContentManifest
    family: str
    backend: Optional[str] = None
    repairs: List[RepairRecord] = field(default_factory=list)
    warnings: List[WarningRecord] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class BackendRequest:
    source: Path
    detected: DetectedFormat
    output_dir: Path
    workdir: Path
    options: ConvertOptions
    manifest: Optional[ContentManifest] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": str(self.source),
            "format": self.detected.fmt,
            "family": self.detected.family,
            "output_dir": str(self.output_dir),
            "workdir": str(self.workdir),
        }


@dataclass
class BackendResponse:
    pdf_path: Path
    backend_name: str
    backend_version: Optional[str] = None
    notes: List[str] = field(default_factory=list)


@dataclass
class SourceInfo:
    name: str
    format: str
    sha256: str
    bytes: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TargetInfo:
    format: str
    path: str
    sha256: Optional[str] = None
    bytes: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AttemptRecord:
    number: int
    strategy: str
    duration_ms: int
    status: str
    error_code: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RepairRecord:
    rule: str
    detail: str
    members: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class WarningRecord:
    code: str
    stage: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ErrorInfo:
    code: str
    message: str
    stage: str
    retryable: bool = False
    detail: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class VerificationResult:
    structure: str = CheckStatus.SKIPPED.value
    content: str = CheckStatus.SKIPPED.value
    fonts: str = CheckStatus.SKIPPED.value
    visibility: str = CheckStatus.SKIPPED.value
    visual: str = CheckStatus.SKIPPED.value
    missing_markers: List[str] = field(default_factory=list)
    missing_codepoints: List[str] = field(default_factory=list)
    excluded_hits: List[str] = field(default_factory=list)
    font_issues: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    passed: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Metrics:
    pages: int = 0
    duration_ms: int = 0
    output_bytes: int = 0
    source_bytes: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConvertResult:
    job_id: str
    source: SourceInfo
    target: Optional[TargetInfo]
    status: Status
    mode: str
    backend: Optional[str] = None
    attempts: List[AttemptRecord] = field(default_factory=list)
    repairs: List[RepairRecord] = field(default_factory=list)
    warnings: List[WarningRecord] = field(default_factory=list)
    verification: VerificationResult = field(default_factory=VerificationResult)
    metrics: Metrics = field(default_factory=Metrics)
    error: Optional[ErrorInfo] = None
    sidecar_path: Optional[str] = None
    detected: Optional[DetectedFormat] = None

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "schema_version": "1.0",
            "tool": "opendocflow",
            "job_id": self.job_id,
            "source": self.source.to_dict(),
            "target": self.target.to_dict() if self.target else None,
            "status": self.status.value,
            "mode": self.mode,
            "backend": self.backend,
            "attempts": [a.to_dict() for a in self.attempts],
            "repairs": [r.to_dict() for r in self.repairs],
            "warnings": [w.to_dict() for w in self.warnings],
            "verification": self.verification.to_dict(),
            "metrics": self.metrics.to_dict(),
            "error": self.error.to_dict() if self.error else None,
        }
        if self.sidecar_path:
            data["sidecar_path"] = self.sidecar_path
        if self.detected:
            data["detected"] = self.detected.to_dict()
        return data

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ConvertResult":
        def _source(raw: Optional[Dict[str, Any]]) -> Optional[SourceInfo]:
            if not raw:
                return None
            return SourceInfo(**raw)

        def _target(raw: Optional[Dict[str, Any]]) -> Optional[TargetInfo]:
            if not raw:
                return None
            return TargetInfo(**raw)

        status = Status(data.get("status", Status.FAILED.value))
        error_raw = data.get("error")
        error = ErrorInfo(**error_raw) if error_raw else None
        verification_raw = data.get("verification") or {}
        verification = VerificationResult(
            structure=verification_raw.get("structure", CheckStatus.SKIPPED.value),
            content=verification_raw.get("content", CheckStatus.SKIPPED.value),
            fonts=verification_raw.get("fonts", CheckStatus.SKIPPED.value),
            visibility=verification_raw.get("visibility", CheckStatus.SKIPPED.value),
            visual=verification_raw.get("visual", CheckStatus.SKIPPED.value),
            missing_markers=list(verification_raw.get("missing_markers") or []),
            missing_codepoints=list(verification_raw.get("missing_codepoints") or []),
            excluded_hits=list(verification_raw.get("excluded_hits") or []),
            font_issues=list(verification_raw.get("font_issues") or []),
            notes=list(verification_raw.get("notes") or []),
            passed=bool(verification_raw.get("passed", True)),
        )
        metrics_raw = data.get("metrics") or {}
        metrics = Metrics(**metrics_raw) if metrics_raw else Metrics()
        detected_raw = data.get("detected")
        detected = DetectedFormat(**detected_raw) if detected_raw else None
        source = _source(data.get("source"))
        if source is None:
            source = SourceInfo(
                name=data.get("source_name", "unknown"),
                format=data.get("source_format", "unknown"),
                sha256="",
                bytes=0,
            )
        return cls(
            job_id=data.get("job_id", ""),
            source=source,
            target=_target(data.get("target")),
            status=status,
            mode=data.get("mode", Mode.PARSE_FRIENDLY.value),
            backend=data.get("backend"),
            attempts=[AttemptRecord(**a) for a in data.get("attempts") or []],
            repairs=[RepairRecord(**r) for r in data.get("repairs") or []],
            warnings=[WarningRecord(**w) for w in data.get("warnings") or []],
            verification=verification,
            metrics=metrics,
            error=error,
            sidecar_path=data.get("sidecar_path"),
            detected=detected,
        )


@dataclass
class BatchResult:
    total: int
    success_count: int
    degraded_count: int
    failed_count: int
    results: List[ConvertResult] = field(default_factory=list)
    duration_ms: int = 0

    @property
    def success_file_list(self) -> List[str]:
        return [r.target.path for r in self.results if r.status == Status.SUCCESS and r.target]

    @property
    def degraded_file_list(self) -> List[str]:
        return [r.target.path for r in self.results if r.status == Status.DEGRADED and r.target]

    @property
    def failed_file_list(self) -> List[Dict[str, str]]:
        return [
            {
                "source": r.source.name,
                "code": r.error.code if r.error else "UNKNOWN",
            }
            for r in self.results
            if r.status == Status.FAILED
        ]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": "1.0",
            "tool": "opendocflow",
            "total": self.total,
            "success_count": self.success_count,
            "degraded_count": self.degraded_count,
            "failed_count": self.failed_count,
            "success_file_list": self.success_file_list,
            "degraded_file_list": self.degraded_file_list,
            "failed_file_list": self.failed_file_list,
            "duration_ms": self.duration_ms,
            "results": [r.to_dict() for r in self.results],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
