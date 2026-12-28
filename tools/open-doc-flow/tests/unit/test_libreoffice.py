"""Tests for the LibreOffice backend and backend registry."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from opendocflow.backends.base import Backend
from opendocflow.backends.libreoffice import (
    LibreOfficeBackend,
    _build_pdf_filter_spec,
    _canonical_extension,
    _select_export_family,
)
from opendocflow.backends.registry import BackendRegistry, default_registry
from opendocflow.errors import (
    BackendUnavailableError,
    InputNotFoundError,
    UnsupportedFormatError,
)
from opendocflow.models import (
    BackendRequest,
    BackendResponse,
    ConvertOptions,
    DetectedFormat,
)


def _detected(fmt: str, family: str, **extra) -> DetectedFormat:
    return DetectedFormat(fmt=fmt, family=family, container="none", **extra)


@pytest.fixture(scope="module")
def backend():
    instance = LibreOfficeBackend()
    if not instance.available():
        pytest.skip("LibreOffice binary is not available")
    return instance


@pytest.fixture(scope="module")
def converted(backend, tmp_path_factory):
    root = tmp_path_factory.mktemp("lo_convert")
    source = root / "sample.txt"
    source.write_text("你好，OpenDocFlow\n第二行 Hello\n", encoding="utf-8")
    request = BackendRequest(
        source=source,
        detected=_detected("txt", "text"),
        output_dir=root / "out",
        workdir=root / "work",
        options=ConvertOptions(timeout=90.0),
    )
    response = backend.convert(request)
    return response, source, root


def test_convert_txt_to_pdf(converted):
    response, _source, root = converted
    assert response.backend_name == "libreoffice"
    assert response.pdf_path == (root / "out" / "sample.pdf").resolve()
    assert response.pdf_path.is_file()
    payload = response.pdf_path.read_bytes()
    assert payload.startswith(b"%PDF-")
    assert len(payload) > 500

    from pypdf import PdfReader

    reader = PdfReader(str(response.pdf_path))
    assert len(reader.pages) >= 1

    # JSON filter options were accepted by LibreOffice (no fallback note).
    assert not any("回退" in note for note in response.notes)

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run(
            [pdftotext, str(response.pdf_path), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        assert proc.returncode == 0
        assert "你好" in text
        assert "OpenDocFlow" in text

    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        info = subprocess.run(
            [pdfinfo, str(response.pdf_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        info_text = info.stdout.decode("utf-8", errors="replace")
        assert info.returncode == 0
        # UseTaggedPDF=true came through the JSON filter spec.
        assert "Tagged:" in info_text and "yes" in info_text.lower()


def test_convert_cleans_temp_job_dir(converted):
    _response, _source, root = converted
    workdir = root / "work"
    leftovers = [p.name for p in workdir.iterdir() if p.name.startswith("libreoffice-")]
    assert leftovers == []


def test_supports_matrix():
    backend = LibreOfficeBackend()
    assert backend.supports(_detected("txt", "text")) is True
    assert backend.supports(_detected("docx", "word")) is True
    assert backend.supports(_detected("xlsx", "excel")) is True
    assert backend.supports(_detected("pptx", "slides")) is True
    assert backend.supports(_detected("csv", "excel")) is True
    assert backend.supports(_detected("html", "text")) is True
    assert backend.supports(_detected("md", "text")) is True
    assert backend.supports(_detected("png", "image")) is False
    assert backend.supports(_detected("pdf", "pdf")) is False
    # Only PDF output is supported.
    assert backend.supports(_detected("docx", "word"), target="docx") is False


def test_version_does_not_crash(backend):
    version = backend.version()
    if backend.available():
        assert version is None or isinstance(version, str)
        if version is not None:
            assert "libreoffice" in version.lower()
    assert backend.version() == version  # cached


def test_convert_unsupported_format_raises(tmp_path):
    backend = LibreOfficeBackend(binary=str(tmp_path / "missing-soffice"))
    request = BackendRequest(
        source=tmp_path / "image.png",
        detected=_detected("png", "image"),
        output_dir=tmp_path / "out",
        workdir=tmp_path / "work",
        options=ConvertOptions(),
    )
    with pytest.raises(UnsupportedFormatError):
        backend.convert(request)


def test_convert_missing_source_raises(tmp_path):
    backend = LibreOfficeBackend()
    request = BackendRequest(
        source=tmp_path / "missing.txt",
        detected=_detected("txt", "text"),
        output_dir=tmp_path / "out",
        workdir=tmp_path / "work",
        options=ConvertOptions(),
    )
    with pytest.raises(InputNotFoundError):
        backend.convert(request)


def test_kill_process_group_reaps_child():
    backend = LibreOfficeBackend()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    try:
        backend._kill_process_group(proc)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.kill()


def test_canonical_extension_and_family_selection(tmp_path):
    source = tmp_path / "file.bin"

    assert _canonical_extension(_detected("html", "text"), source) == "html"
    assert _canonical_extension(_detected("htm", "text"), source) == "html"
    assert _canonical_extension(_detected("md", "text"), source) == "html"
    assert _canonical_extension(_detected("docx", "word"), source) == "docx"
    assert _canonical_extension(_detected("xlsx", "excel"), source) == "xlsx"
    assert _canonical_extension(
        _detected("weird", "unknown", extension_hint="xyz"), source
    ) == "xyz"
    assert _canonical_extension(_detected("", "unknown"), tmp_path / "fallback.odt") == "odt"

    assert _select_export_family(_detected("docx", "word")) == ("writer", "writer_pdf_Export")
    assert _select_export_family(_detected("xlsx", "excel")) == ("calc", "calc_pdf_Export")
    assert _select_export_family(_detected("pptx", "slides")) == ("impress", "impress_pdf_Export")
    assert _select_export_family(_detected("xlsx", "unknown")) == ("calc", "calc_pdf_Export")
    assert _select_export_family(_detected("pptx", "unknown")) == ("impress", "impress_pdf_Export")
    assert _select_export_family(_detected("txt", "unknown")) == ("writer", "writer_pdf_Export")
    assert _select_export_family(_detected("mystery", "unknown")) == ("writer", "writer_pdf_Export")


def test_pdf_filter_spec_serialization():
    spec = _build_pdf_filter_spec("writer", include_options=True)
    prefix = "pdf:writer_pdf_Export:"
    assert spec.startswith(prefix)
    payload = json.loads(spec[len(prefix):])
    assert payload["UseTaggedPDF"] == {"type": "boolean", "value": "true"}
    assert payload["ReduceImageResolution"] == {"type": "boolean", "value": "false"}
    assert payload["SelectPdfVersion"] == {"type": "long", "value": "0"}
    assert payload["ExportNotes"] == {"type": "boolean", "value": "false"}

    assert _build_pdf_filter_spec("writer", include_options=False) == "pdf:writer_pdf_Export"
    calc_spec = _build_pdf_filter_spec("calc", include_options=True)
    calc_payload = json.loads(calc_spec.split(":", 2)[2])
    assert calc_payload["SinglePageSheets"] == {"type": "boolean", "value": "false"}
    assert calc_payload["ExportHiddenSheets"] == {"type": "boolean", "value": "false"}


class _DummyBackend(Backend):
    def __init__(self, name: str, fmt: str = "docx", is_available: bool = True):
        self.name = name
        self.fmt = fmt
        self._is_available = is_available
        self.converted = False

    def supports(self, detected: DetectedFormat, target: str = "pdf") -> bool:
        return target == "pdf" and detected.fmt == self.fmt

    def available(self) -> bool:
        return self._is_available

    def version(self):
        return "dummy-1.0"

    def convert(self, request: BackendRequest) -> BackendResponse:
        self.converted = True
        return BackendResponse(pdf_path=request.output_dir / "out.pdf", backend_name=self.name)


def test_registry_register_and_get():
    registry = BackendRegistry()
    dummy = _DummyBackend("Dummy")
    registry.register(dummy)
    assert registry.get("dummy") is dummy
    assert registry.get(" DUMMY ") is dummy
    assert registry.get("missing") is None
    assert registry.get(None) is None
    with pytest.raises(ValueError):
        registry.register(_DummyBackend("  "))


def test_registry_select_preferred_paths():
    registry = BackendRegistry()
    good = _DummyBackend("good")
    bad = _DummyBackend("bad", is_available=False)
    other = _DummyBackend("other", fmt="png")
    registry.register(good)
    registry.register(bad)
    registry.register(other)
    detected = _detected("docx", "word")

    assert registry.select(detected, preferred="good") is good
    assert registry.available_backends() == [good, other]

    with pytest.raises(BackendUnavailableError):
        registry.select(detected, preferred="unknown")
    with pytest.raises(BackendUnavailableError):
        registry.select(detected, preferred="bad")
    with pytest.raises(UnsupportedFormatError):
        registry.select(detected, preferred="other")


def test_registry_select_auto_and_errors():
    detected = _detected("docx", "word")

    empty = BackendRegistry()
    with pytest.raises(UnsupportedFormatError):
        empty.select(detected)

    only_unavailable = BackendRegistry()
    only_unavailable.register(_DummyBackend("offline", is_available=False))
    with pytest.raises(BackendUnavailableError):
        only_unavailable.select(detected)

    registry = BackendRegistry()
    offline = _DummyBackend("offline", is_available=False)
    online = _DummyBackend("online")
    registry.register(offline)
    registry.register(online)
    assert registry.select(detected) is online

    with pytest.raises(UnsupportedFormatError):
        registry.select(_detected("png", "image"))


def test_default_registry_includes_libreoffice():
    registry = default_registry()
    libreoffice = registry.get("libreoffice")
    assert isinstance(libreoffice, LibreOfficeBackend)
    names = registry.names()
    assert "libreoffice" in names
    # ImageBackend is optional and may not exist yet.
    for name in names:
        assert isinstance(registry.get(name), Backend)
