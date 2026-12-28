"""Batch conversion with one isolated worker subprocess per file."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import SUPPORTED_INPUT_EXTS
from .errors import BACKEND_TIMEOUT, WORKER_FAILED
from .models import (
    BatchOptions,
    BatchResult,
    ConvertOptions,
    ConvertResult,
    ErrorInfo,
    Metrics,
    SourceInfo,
    Status,
    atomic_write_text,
)


def discover_sources(inputs: Sequence[Any], recursive: bool = False) -> List[Path]:
    found: List[Path] = []
    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            iterator = path.rglob("*") if recursive else path.glob("*")
            for candidate in sorted(iterator):
                if not candidate.is_file():
                    continue
                ext = candidate.suffix.lower().lstrip(".")
                if ext in SUPPORTED_INPUT_EXTS:
                    found.append(candidate)
        else:
            found.append(path)
    return found


def _assign_outputs(sources: Sequence[Path], output_dir: Path) -> List[Path]:
    used = set()
    assigned: List[Path] = []
    for source in sources:
        stem = source.stem or "document"
        name = f"{stem}.pdf"
        index = 2
        while name.lower() in used:
            name = f"{stem}-{index}.pdf"
            index += 1
        used.add(name.lower())
        assigned.append(output_dir / name)
    return assigned


def _run_worker_process(
    command: List[str], timeout: float, env: Dict[str, str]
) -> Tuple[int, str, str, bool]:
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except Exception:
            stdout, stderr = "", ""
        code = -9
    return code, stdout or "", stderr or "", timed_out


def _failed_result(
    source: Path,
    options: ConvertOptions,
    code: str,
    message: str,
    start: float,
) -> ConvertResult:
    size = 0
    try:
        if source.is_file():
            size = source.stat().st_size
    except OSError:
        pass
    return ConvertResult(
        job_id="job-" + uuid.uuid4().hex[:8],
        source=SourceInfo(name=source.name, format="unknown", sha256="", bytes=size),
        target=None,
        status=Status.FAILED,
        mode=options.mode.value,
        backend=None,
        error=ErrorInfo(code=code, message=message, stage="batch", retryable=True),
        metrics=Metrics(
            duration_ms=int((time.monotonic() - start) * 1000),
            source_bytes=size,
        ),
    )


def _run_one_worker(
    source: Path,
    output: Path,
    options: ConvertOptions,
) -> ConvertResult:
    start = time.monotonic()
    temp_dir = Path(tempfile.mkdtemp(prefix="odflow-batch-"))
    try:
        spec_path = temp_dir / "spec.json"
        result_path = temp_dir / "result.json"
        spec = {
            "source": str(source),
            "output": str(output),
            "options": options.to_dict(),
        }
        atomic_write_text(spec_path, json.dumps(spec, ensure_ascii=False))

        src_root = str(Path(__file__).resolve().parent.parent)
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            src_root + (os.pathsep + existing if existing else "")
        )
        timeout = max(1.0, float(options.timeout or 120.0)) + 60.0
        command = [
            sys.executable,
            "-m",
            "opendocflow.worker",
            str(spec_path),
            str(result_path),
        ]
        code, _stdout, stderr, timed_out = _run_worker_process(
            command, timeout, env
        )
        if timed_out:
            return _failed_result(
                source,
                options,
                BACKEND_TIMEOUT,
                f"worker timed out after {timeout:.0f}s",
                start,
            )
        if result_path.exists():
            try:
                data = json.loads(result_path.read_text(encoding="utf-8"))
                return ConvertResult.from_dict(data)
            except Exception as exc:  # noqa: BLE001
                return _failed_result(
                    source,
                    options,
                    WORKER_FAILED,
                    f"invalid worker result JSON: {exc}",
                    start,
                )
        tail = (stderr or "").strip()[-1000:]
        return _failed_result(
            source,
            options,
            WORKER_FAILED,
            f"worker exited {code} without result: {tail}",
            start,
        )
    finally:
        shutil.rmtree(str(temp_dir), ignore_errors=True)


def run_batch(
    inputs: Sequence[Any],
    output_dir: Any,
    options: Optional[ConvertOptions] = None,
    batch_options: Optional[BatchOptions] = None,
) -> BatchResult:
    options = options or ConvertOptions()
    batch_options = batch_options or BatchOptions()
    start = time.monotonic()
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sources = discover_sources(inputs, recursive=batch_options.recursive)
    if not sources:
        result = BatchResult(
            total=0,
            success_count=0,
            degraded_count=0,
            failed_count=0,
            results=[],
            duration_ms=int((time.monotonic() - start) * 1000),
        )
        if batch_options.report_path:
            atomic_write_text(Path(batch_options.report_path), result.to_json())
        return result

    outputs = _assign_outputs(sources, out_dir)
    jobs = max(1, int(batch_options.jobs or 1))
    results: List[Optional[ConvertResult]] = [None] * len(sources)

    def _job(index: int) -> None:
        results[index] = _run_one_worker(sources[index], outputs[index], options)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(_job, index) for index in range(len(sources))]
        for future in futures:
            future.result()

    final_results = [item for item in results if item is not None]
    success_count = sum(1 for r in final_results if r.status == Status.SUCCESS)
    degraded_count = sum(1 for r in final_results if r.status == Status.DEGRADED)
    failed_count = sum(1 for r in final_results if r.status == Status.FAILED)
    batch_result = BatchResult(
        total=len(final_results),
        success_count=success_count,
        degraded_count=degraded_count,
        failed_count=failed_count,
        results=final_results,
        duration_ms=int((time.monotonic() - start) * 1000),
    )
    if batch_options.report_path:
        atomic_write_text(Path(batch_options.report_path), batch_result.to_json())
    return batch_result
