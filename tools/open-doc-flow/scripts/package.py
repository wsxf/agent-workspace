#!/usr/bin/env python3
"""Build distributable artifacts for OpenDocFlow.

Outputs into ``dist/``:
  * wheel (built with pip --no-deps --no-build-isolation)
  * source tarball
  * source zip with launcher
  * single-file zipapp with /usr/bin/python3 shebang
  * SHA256SUMS
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = "0.1.0"
INCLUDE_TOP = [
    "LICENSE",
    "README.md",
    "THIRD_PARTY.md",
    "pyproject.toml",
    "pytest.ini",
    ".gitignore",
    "bin",
    "src",
    "tests",
    "scripts",
    "docs",
    "validation/public_report.json",
    "validation/public_report.md",
]
EXCLUDE_DIR_NAMES = {"__pycache__", ".pytest_cache", "dist", "build", "downloads", "output", "*.egg-info"}


def _should_skip(path: Path) -> bool:
    parts = set(path.parts)
    if "__pycache__" in parts or ".pytest_cache" in parts:
        return True
    if path.suffix in {".pyc", ".pyo"}:
        return True
    if ".DS_Store" in path.name:
        return True
    if "downloads" in parts or "output" in parts:
        return True
    return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_tree_item(source: Path, target: Path) -> None:
    if source.is_dir():
        for item in source.rglob("*"):
            if item.is_dir() or _should_skip(item):
                continue
            rel = item.relative_to(ROOT)
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
    elif source.exists():
        dest = target / source.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)


def build_wheel() -> Path:
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--no-deps",
        "--no-build-isolation",
        "--wheel-dir",
        str(DIST),
        str(ROOT),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"wheel build failed:\n{proc.stdout}\n{proc.stderr}")
    wheels = sorted(DIST.glob("opendocflow-*.whl"))
    if not wheels:
        raise RuntimeError("no wheel produced")
    return wheels[-1]


def build_source_zip() -> Path:
    target = DIST / f"open-doc-flow-{VERSION}.zip"
    staging = Path(tempfile.mkdtemp(prefix="odf-pkg-"))
    try:
        top = staging / f"open-doc-flow-{VERSION}"
        for name in INCLUDE_TOP:
            _copy_tree_item(ROOT / name, top)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(top.rglob("*")):
                if item.is_dir():
                    continue
                zf.write(item, item.relative_to(staging))
        return target
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def build_source_tar() -> Path:
    target = DIST / f"open-doc-flow-{VERSION}.tar.gz"
    with tarfile.open(target, "w:gz") as tf:
        for name in INCLUDE_TOP:
            source = ROOT / name
            if not source.exists():
                continue
            if source.is_dir():
                for item in sorted(source.rglob("*")):
                    if item.is_dir() or _should_skip(item):
                        continue
                    arc = f"open-doc-flow-{VERSION}/{item.relative_to(ROOT)}"
                    tf.add(item, arcname=arc)
            else:
                tf.add(source, arcname=f"open-doc-flow-{VERSION}/{source.relative_to(ROOT)}")
    return target


def build_zipapp() -> Path:
    target = DIST / f"odflow-{VERSION}.pyz"
    staging = Path(tempfile.mkdtemp(prefix="odf-pyz-"))
    try:
        shutil.copytree(ROOT / "src" / "opendocflow", staging / "opendocflow")
        (staging / "__main__.py").write_text(
            "import sys\nfrom opendocflow.cli import main\nif __name__ == '__main__':\n    sys.exit(main())\n",
            encoding="utf-8",
        )
        zipapp.create_archive(
            staging,
            target=str(target),
            interpreter="/usr/bin/python3",
            compressed=True,
        )
        os.chmod(target, 0o755)
        return target
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    os.chmod(ROOT / "bin" / "odflow", 0o755)

    wheel = build_wheel()
    source_zip = build_source_zip()
    source_tar = build_source_tar()
    pyz = build_zipapp()

    artifacts = [wheel, source_zip, source_tar, pyz]
    checksums = []
    for path in artifacts:
        checksums.append(f"{_sha256(path)}  {path.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")

    summary = {
        "version": VERSION,
        "artifacts": [
            {
                "name": p.name,
                "path": str(p),
                "bytes": p.stat().st_size,
                "sha256": _sha256(p),
            }
            for p in artifacts
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
