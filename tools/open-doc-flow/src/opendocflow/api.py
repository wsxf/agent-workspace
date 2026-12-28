"""Public Python API."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence

from .backends.registry import BackendRegistry, default_registry
from .batch import run_batch
from .models import (
    BatchOptions,
    BatchResult,
    ConvertOptions,
    ConvertResult,
)
from .pipeline import convert_file


class Converter:
    """Reusable converter facade for single and batch conversions."""

    def __init__(
        self,
        options: Optional[ConvertOptions] = None,
        registry: Optional[BackendRegistry] = None,
    ) -> None:
        self.options = options or ConvertOptions()
        self.registry = registry or default_registry()

    def convert(
        self,
        source: Any,
        output: Optional[Any] = None,
        options: Optional[ConvertOptions] = None,
    ) -> ConvertResult:
        return convert_file(
            Path(source),
            output=output,
            options=options or self.options,
            registry=self.registry,
        )

    def batch(
        self,
        sources: Sequence[Any],
        output_dir: Any,
        options: Optional[ConvertOptions] = None,
        batch_options: Optional[BatchOptions] = None,
    ) -> BatchResult:
        return run_batch(
            sources,
            output_dir,
            options=options or self.options,
            batch_options=batch_options or BatchOptions(),
        )


def convert(
    source: Any,
    output: Optional[Any] = None,
    options: Optional[ConvertOptions] = None,
) -> ConvertResult:
    return convert_file(Path(source), output=output, options=options)


def convert_many(
    sources: Sequence[Any],
    output_dir: Any,
    options: Optional[ConvertOptions] = None,
    batch_options: Optional[BatchOptions] = None,
) -> BatchResult:
    return run_batch(
        sources,
        output_dir,
        options=options,
        batch_options=batch_options or BatchOptions(),
    )
