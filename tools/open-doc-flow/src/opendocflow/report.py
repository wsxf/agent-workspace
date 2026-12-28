"""Reporting helpers for CLI output and JSON artifacts."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from .models import BatchResult, ConvertResult, Status


def format_result_line(result: ConvertResult) -> str:
    status = result.status.value.upper()
    target = result.target.path if result.target else "-"
    pages = result.metrics.pages
    ms = result.metrics.duration_ms
    if result.error is not None:
        detail = f"{result.error.code}: {result.error.message}"
    elif result.warnings:
        detail = "; ".join(f"{w.code}: {w.message}" for w in result.warnings[:2])
    else:
        detail = ""
    line = f"[{status}] {result.source.name} -> {target} (pages={pages}, {ms}ms)"
    if detail:
        line += f" | {detail}"
    return line


def format_batch_summary(result: BatchResult) -> str:
    lines = [
        format_result_line(item) for item in result.results
    ]
    lines.append(
        f"total={result.total} success={result.success_count} "
        f"degraded={result.degraded_count} failed={result.failed_count} "
        f"duration={result.duration_ms}ms"
    )
    return "\n".join(lines)


def write_result_report(result: ConvertResult, path: Any) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(result.to_json(), encoding="utf-8")
    tmp.replace(target)
    return target


def write_batch_report(result: BatchResult, path: Any) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(result.to_json(), encoding="utf-8")
    tmp.replace(target)
    return target
