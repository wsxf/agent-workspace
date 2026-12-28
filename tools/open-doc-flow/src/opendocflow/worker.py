"""Worker entry point used by batch isolation.

Usage: python -m opendocflow.worker <spec.json> <result.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .models import ConvertOptions, atomic_write_text
from .pipeline import convert_file


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        sys.stderr.write(
            "usage: python -m opendocflow.worker <spec.json> <result.json>\n"
        )
        return 3
    spec_path = Path(argv[0])
    result_path = Path(argv[1])
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        options = ConvertOptions.from_dict(spec.get("options") or {})
        source = Path(spec["source"])
        output = spec.get("output")
        result = convert_file(source, output, options)
        atomic_write_text(result_path, result.to_json())
        return 0
    except Exception as exc:  # noqa: BLE001 - caller converts to failed record
        sys.stderr.write(f"worker failed: {type(exc).__name__}: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
