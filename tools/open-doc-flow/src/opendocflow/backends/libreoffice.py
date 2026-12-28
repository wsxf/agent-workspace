"""LibreOffice headless conversion backend."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .. import config
from ..errors import (
    BackendFailedError,
    BackendTimeoutError,
    BackendUnavailableError,
    EncryptedDocumentError,
    InputNotFoundError,
    UnsupportedFormatError,
)
from ..models import (
    BackendRequest,
    BackendResponse,
    DetectedFormat,
)
from .base import Backend

_OFFICE_FAMILIES = {"word", "excel", "slides"}
_SUPPORTED_FORMATS = {
    "txt",
    "md",
    "markdown",
    "html",
    "htm",
    "rtf",
    "doc",
    "docx",
    "odt",
    "xls",
    "xlsx",
    "ods",
    "csv",
    "ppt",
    "pptx",
    "odp",
}
_WRITER_EXTS = {"doc", "docx", "odt", "rtf", "txt", "text", "html", "htm", "md", "markdown"}
_CALC_EXTS = {"xls", "xlsx", "ods", "csv", "tsv"}
_IMPRESS_EXTS = {"ppt", "pptx", "odp"}
_FAMILY_EXPORTS: Dict[str, Tuple[str, str]] = {
    "word": ("writer", "writer_pdf_Export"),
    "excel": ("calc", "calc_pdf_Export"),
    "slides": ("impress", "impress_pdf_Export"),
}
_CANONICAL_EXT_MAP = {
    "html": "html",
    "htm": "html",
    "md": "html",  # preprocessed markdown is handed over as HTML
    "markdown": "html",
    "txt": "txt",
    "text": "txt",
    "rtf": "rtf",
    "doc": "doc",
    "docx": "docx",
    "odt": "odt",
    "xls": "xls",
    "xlsx": "xlsx",
    "ods": "ods",
    "csv": "csv",
    "tsv": "tsv",
    "ppt": "ppt",
    "pptx": "pptx",
    "odp": "odp",
}
_DEFAULT_BINARY_CANDIDATES_DARWIN = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/opt/homebrew/bin/soffice",
    "/usr/local/bin/soffice",
)
_DEFAULT_BINARY_CANDIDATES_POSIX = ("/usr/bin/libreoffice", "/usr/bin/soffice")
_OUTPUT_TAIL_CHARS = 2000


def _canonical_extension(detected: DetectedFormat, source: Path) -> str:
    """Pick the extension used for the isolated input copy."""
    fmt = (getattr(detected, "fmt", "") or "").strip().lower().lstrip(".")
    if fmt in _CANONICAL_EXT_MAP:
        return _CANONICAL_EXT_MAP[fmt]
    for candidate in (
        getattr(detected, "extension_hint", None),
        source.suffix.lstrip(".") if source else None,
    ):
        if not candidate:
            continue
        cleaned = "".join(ch for ch in str(candidate).strip().lower().lstrip(".") if ch.isalnum())
        if cleaned:
            return cleaned
    if fmt:
        cleaned = "".join(ch for ch in fmt if ch.isalnum())
        if cleaned:
            return cleaned
    return "bin"


def _select_export_family(detected: DetectedFormat) -> Tuple[str, str]:
    """Return ``(config_key, pdf_filter_name)`` for the document family."""
    family = (getattr(detected, "family", "") or "").strip().lower()
    if family in _FAMILY_EXPORTS:
        return _FAMILY_EXPORTS[family]
    fmt = (getattr(detected, "fmt", "") or "").strip().lower().lstrip(".")
    if fmt in _CALC_EXTS:
        return _FAMILY_EXPORTS["excel"]
    if fmt in _IMPRESS_EXTS:
        return _FAMILY_EXPORTS["slides"]
    # Writer is the safe fallback for text-like formats and unknown inputs.
    if fmt in _WRITER_EXTS or not fmt:
        return _FAMILY_EXPORTS["word"]
    return _FAMILY_EXPORTS["word"]


def _option_payload(value: Any) -> Dict[str, str]:
    if isinstance(value, bool):
        return {"type": "boolean", "value": "true" if value else "false"}
    if isinstance(value, int):
        # LibreOffice's JSON filter options call integers "long".
        return {"type": "long", "value": str(value)}
    if isinstance(value, float):
        return {"type": "double", "value": str(value)}
    return {"type": "string", "value": str(value)}


def _build_pdf_filter_spec(config_key: str, include_options: bool = True) -> str:
    """Build the ``--convert-to`` filter spec, optionally with JSON options."""
    filter_name = _FAMILY_EXPORTS.get(config_key, _FAMILY_EXPORTS["word"])[1]
    options = config.PDF_EXPORT_FILTERS.get(config_key, {})
    if not include_options or not options:
        return f"pdf:{filter_name}"
    payload = {key: _option_payload(value) for key, value in options.items()}
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"pdf:{filter_name}:{encoded}"


def _tail(text: str, limit: int = _OUTPUT_TAIL_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def _contains_encryption_hint(text: str) -> bool:
    lowered = (text or "").lower()
    return "password" in lowered or "encrypted" in lowered


class LibreOfficeBackend(Backend):
    """Convert office/text documents to PDF via headless LibreOffice."""

    name = "libreoffice"

    def __init__(self, binary: Optional[str] = None) -> None:
        self._binary_option = binary
        self._binary: Optional[str] = None
        self._binary_checked = False
        self._version: Optional[str] = None
        self._version_checked = False

    # --------------------------------------------------------------- discovery
    @staticmethod
    def _validate_binary(candidate: str) -> Optional[str]:
        if not candidate:
            return None
        expanded = os.path.expanduser(str(candidate).strip())
        if not expanded:
            return None
        if os.sep not in expanded and (os.altsep is None or os.altsep not in expanded):
            found = shutil.which(expanded)
            return found if found else None
        path = Path(expanded)
        if path.is_file() and os.access(str(path), os.X_OK):
            return str(path)
        return None

    def _resolve_binary(self) -> Optional[str]:
        if self._binary_checked:
            return self._binary
        self._binary_checked = True
        candidates: List[str] = []
        if self._binary_option:
            candidates.append(self._binary_option)
        env_binary = os.environ.get("ODFLOW_SOFFICE")
        if env_binary:
            candidates.append(env_binary)
        for name in ("soffice", "libreoffice"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
        if sys.platform == "darwin":
            candidates.extend(_DEFAULT_BINARY_CANDIDATES_DARWIN)
        else:
            candidates.extend(_DEFAULT_BINARY_CANDIDATES_POSIX)
            for name in ("libreoffice", "soffice"):
                found = shutil.which(name)
                if found:
                    candidates.append(found)
        for candidate in candidates:
            resolved = self._validate_binary(candidate)
            if resolved:
                self._binary = resolved
                return resolved
        self._binary = None
        return None

    @property
    def binary(self) -> Optional[str]:
        return self._resolve_binary()

    def available(self) -> bool:
        return self._resolve_binary() is not None

    def _soffice_base_env(self) -> Dict[str, str]:
        env = os.environ.copy()
        if sys.platform != "darwin" and "SAL_USE_VCLPLUGIN" not in env:
            env["SAL_USE_VCLPLUGIN"] = "svp"
        return env

    def version(self) -> Optional[str]:
        if self._version_checked:
            return self._version
        self._version_checked = True
        binary = self._resolve_binary()
        if not binary:
            self._version = None
            return None
        try:
            with tempfile.TemporaryDirectory(prefix="odflow-lo-ver-") as tmp:
                profile = (Path(tmp) / "profile").resolve()
                env = self._soffice_base_env()
                env["TMPDIR"] = tmp
                cmd = [
                    binary,
                    f"-env:UserInstallation={profile.as_uri()}",
                    "--headless",
                    "--nologo",
                    "--nodefault",
                    "--norestore",
                    "--nolockcheck",
                    "--nofirststartwizard",
                    "--version",
                ]
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    timeout=20,
                    check=False,
                )
                stdout = (proc.stdout or b"").decode("utf-8", errors="replace")
                stderr = (proc.stderr or b"").decode("utf-8", errors="replace")
                for line in (stdout + "\n" + stderr).splitlines():
                    stripped = line.strip()
                    if stripped:
                        self._version = stripped
                        return self._version
        except Exception:
            self._version = None
        return self._version

    # -------------------------------------------------------------- capability
    def supports(self, detected: DetectedFormat, target: str = "pdf") -> bool:
        if detected is None:
            return False
        if str(target or "").strip().lower() != "pdf":
            return False
        family = (getattr(detected, "family", "") or "").strip().lower()
        if family in _OFFICE_FAMILIES:
            return True
        fmt = (getattr(detected, "fmt", "") or "").strip().lower().lstrip(".")
        if fmt in _SUPPORTED_FORMATS:
            return True
        hint = (getattr(detected, "extension_hint", "") or "").strip().lower().lstrip(".")
        return hint in _SUPPORTED_FORMATS

    # --------------------------------------------------------------- execution
    @staticmethod
    def _kill_process_group(proc: subprocess.Popen) -> None:
        """Kill the whole child process group and reap the direct child."""
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    def _run_process(
        self,
        binary: str,
        filter_spec: str,
        input_copy: Path,
        outdir: Path,
        profile_dir: Path,
        tmp_dir: Path,
        timeout: Optional[float],
    ) -> Tuple[int, str, str, List[str]]:
        cmd = [
            binary,
            f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
            "--headless",
            "--nologo",
            "--nodefault",
            "--norestore",
            "--nolockcheck",
            "--nofirststartwizard",
            "--convert-to",
            filter_spec,
            "--outdir",
            str(outdir),
            str(input_copy),
        ]
        env = self._soffice_base_env()
        env["TMPDIR"] = str(tmp_dir)
        if os.name == "nt":
            env["TEMP"] = str(tmp_dir)
            env["TMP"] = str(tmp_dir)
        popen_kwargs: Dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "env": env,
            "start_new_session": True,
            "cwd": str(tmp_dir),
        }
        proc = subprocess.Popen(cmd, **popen_kwargs)
        try:
            out_bytes, err_bytes = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._kill_process_group(proc)
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            raise BackendTimeoutError(
                f"LibreOffice conversion timed out after {timeout}s",
                details={
                    "backend": self.name,
                    "timeout": timeout,
                    "filter": filter_spec,
                },
            )
        stdout = (out_bytes or b"").decode("utf-8", errors="replace")
        stderr = (err_bytes or b"").decode("utf-8", errors="replace")
        return proc.returncode, stdout, stderr, cmd

    @staticmethod
    def _collect_files(directory: Path) -> List[str]:
        try:
            return sorted(entry.name for entry in directory.iterdir())
        except OSError:
            return []

    def _failure_details(
        self,
        returncode: int,
        stdout: str,
        stderr: str,
        outdir: Path,
        filter_spec: str,
    ) -> Dict[str, Any]:
        return {
            "backend": self.name,
            "returncode": returncode,
            "filter": filter_spec,
            "stdout_tail": _tail(stdout),
            "stderr_tail": _tail(stderr),
            "files": self._collect_files(outdir),
        }

    def convert(self, request: BackendRequest) -> BackendResponse:
        detected = request.detected
        if not self.supports(detected, "pdf"):
            raise UnsupportedFormatError(
                f"LibreOffice cannot convert format {getattr(detected, 'fmt', '?')} "
                f"(family {getattr(detected, 'family', '?')}) to pdf",
                details={
                    "backend": self.name,
                    "format": getattr(detected, "fmt", None),
                    "family": getattr(detected, "family", None),
                    "target": "pdf",
                },
            )

        source = Path(request.source)
        if not source.exists() or not source.is_file():
            raise InputNotFoundError(
                f"Source file not found: {source}",
                details={"source": str(source)},
            )

        binary = self._resolve_binary()
        if not binary:
            raise BackendUnavailableError(
                "LibreOffice binary not found (set ODFLOW_SOFFICE or install LibreOffice)",
                details={
                    "backend": self.name,
                    "checked_env": "ODFLOW_SOFFICE",
                },
            )

        output_dir = Path(request.output_dir).resolve()
        workdir = Path(request.workdir).resolve()
        options = request.options
        timeout = getattr(options, "timeout", None)
        if timeout is not None and timeout <= 0:
            timeout = None
        keep_temp = bool(getattr(options, "keep_temp", False))

        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            workdir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackendFailedError(
                f"Cannot prepare work/output directories: {exc}",
                details={"output_dir": str(output_dir), "workdir": str(workdir)},
            )

        job_dir = workdir / f"libreoffice-{uuid.uuid4().hex[:12]}"
        profile_dir = job_dir / f"profile-{uuid.uuid4().hex[:8]}"
        tmp_dir = job_dir / "tmp"
        outdir = job_dir / "out"
        notes: List[str] = []
        try:
            for directory in (job_dir, profile_dir, tmp_dir, outdir):
                directory.mkdir(parents=True, exist_ok=True)

            canonical_ext = _canonical_extension(detected, source)
            input_copy = job_dir / f"input.{canonical_ext}"
            if input_copy.resolve() != source.resolve():
                shutil.copy2(str(source), str(input_copy))
            expected_pdf = outdir / f"{input_copy.stem}.pdf"
            try:
                if expected_pdf.exists():
                    expected_pdf.unlink()
            except OSError:
                pass

            config_key, _filter_name = _select_export_family(detected)
            rich_spec = _build_pdf_filter_spec(config_key, include_options=True)
            plain_spec = _build_pdf_filter_spec(config_key, include_options=False)
            attempts: List[Tuple[str, bool]] = [(rich_spec, True)]
            if plain_spec != rich_spec:
                attempts.append((plain_spec, False))

            last_failure: Optional[Tuple[int, str, str, str]] = None
            produced_ok = False
            used_filter = rich_spec

            for filter_spec, is_rich in attempts:
                try:
                    if expected_pdf.exists():
                        expected_pdf.unlink()
                except OSError:
                    pass
                returncode, stdout, stderr, _cmd = self._run_process(
                    binary=binary,
                    filter_spec=filter_spec,
                    input_copy=input_copy,
                    outdir=outdir,
                    profile_dir=profile_dir,
                    tmp_dir=tmp_dir,
                    timeout=timeout,
                )
                last_failure = (returncode, stdout, stderr, filter_spec)
                used_filter = filter_spec
                try:
                    valid = (
                        returncode == 0
                        and expected_pdf.is_file()
                        and expected_pdf.stat().st_size > 0
                    )
                except OSError:
                    valid = False
                if valid:
                    produced_ok = True
                    break
                combined = f"{stdout}\n{stderr}"
                if is_rich:
                    if _contains_encryption_hint(combined):
                        break
                    if plain_spec != rich_spec:
                        notes.append(
                            "LibreOffice JSON 过滤参数失败，已回退为纯 filter 参数"
                        )
                        continue
                break

            if not produced_ok and last_failure is not None:
                returncode, stdout, stderr, filter_spec = last_failure
                details = self._failure_details(
                    returncode, stdout, stderr, outdir, filter_spec
                )
                if _contains_encryption_hint(f"{stdout}\n{stderr}"):
                    raise EncryptedDocumentError(
                        "Source document appears to be password protected",
                        details=details,
                    )
                raise BackendFailedError(
                    f"LibreOffice conversion failed (returncode={returncode})",
                    details=details,
                )

            final_pdf = output_dir / f"{source.stem or 'output'}.pdf"
            try:
                if final_pdf.exists():
                    final_pdf.unlink()
                shutil.move(str(expected_pdf), str(final_pdf))
            except OSError as exc:
                raise BackendFailedError(
                    f"Failed to move generated PDF: {exc}",
                    details={
                        "expected_pdf": str(expected_pdf),
                        "final_pdf": str(final_pdf),
                    },
                )
            if keep_temp:
                notes.append(f"保留临时目录: {job_dir}")
            return BackendResponse(
                pdf_path=final_pdf,
                backend_name=self.name,
                backend_version=self.version(),
                notes=notes,
            )
        finally:
            if not keep_temp:
                shutil.rmtree(str(job_dir), ignore_errors=True)
