"""Backend registry and selection logic."""
from __future__ import annotations

from typing import Dict, List, Optional

from ..errors import BackendUnavailableError, UnsupportedFormatError
from ..models import DetectedFormat
from .base import Backend
from .libreoffice import LibreOfficeBackend


class BackendRegistry:
    """Holds conversion backends and selects one for a detected format."""

    def __init__(self) -> None:
        self._backends: Dict[str, Backend] = {}

    @staticmethod
    def _key(name: Optional[str]) -> str:
        return (name or "").strip().lower()

    def register(self, backend: Backend) -> None:
        key = self._key(getattr(backend, "name", None))
        if not key:
            raise ValueError("backend.name must be a non-empty string")
        self._backends[key] = backend

    def get(self, name: Optional[str]) -> Optional[Backend]:
        key = self._key(name)
        if not key:
            return None
        return self._backends.get(key)

    def names(self) -> List[str]:
        return list(self._backends.keys())

    def available_backends(self) -> List[Backend]:
        result: List[Backend] = []
        for backend in self._backends.values():
            try:
                if backend.available():
                    result.append(backend)
            except Exception:
                continue
        return result

    def _describe(self, detected: DetectedFormat) -> Dict[str, object]:
        return {
            "format": getattr(detected, "fmt", None),
            "family": getattr(detected, "family", None),
            "container": getattr(detected, "container", None),
        }

    @staticmethod
    def _supports(backend: Backend, detected: DetectedFormat, target: str) -> bool:
        try:
            return bool(backend.supports(detected, target))
        except Exception:
            return False

    @staticmethod
    def _available(backend: Backend) -> bool:
        try:
            return bool(backend.available())
        except Exception:
            return False

    def select(
        self,
        detected: DetectedFormat,
        target: str = "pdf",
        preferred: Optional[str] = None,
    ) -> Backend:
        """Pick a backend for ``detected``.

        With ``preferred`` the named backend must exist, be available and
        support the conversion. Without it, the first available supporting
        backend wins.
        """
        if preferred:
            backend = self.get(preferred)
            if backend is None:
                raise BackendUnavailableError(
                    f"Unknown backend: {preferred}",
                    details={
                        "preferred": preferred,
                        "registered": self.names(),
                        "detected": self._describe(detected),
                    },
                )
            if not self._available(backend):
                raise BackendUnavailableError(
                    f"Backend is not available: {preferred}",
                    details={"preferred": preferred, "detected": self._describe(detected)},
                )
            if not self._supports(backend, detected, target):
                raise UnsupportedFormatError(
                    f"Backend {preferred} does not support converting "
                    f"{getattr(detected, 'fmt', '?')} to {target}",
                    details={
                        "preferred": preferred,
                        "target": target,
                        "detected": self._describe(detected),
                    },
                )
            return backend

        candidates = [
            backend
            for backend in self._backends.values()
            if self._supports(backend, detected, target)
        ]
        if not candidates:
            raise UnsupportedFormatError(
                f"No backend supports converting {getattr(detected, 'fmt', '?')} to {target}",
                details={"target": target, "detected": self._describe(detected)},
            )
        for backend in candidates:
            if self._available(backend):
                return backend
        raise BackendUnavailableError(
            "Supporting backends are registered but none are available",
            details={
                "target": target,
                "detected": self._describe(detected),
                "candidates": [b.name for b in candidates],
            },
        )


def default_registry() -> BackendRegistry:
    """Build a registry with LibreOffice and (when present) the image backend."""
    registry = BackendRegistry()
    registry.register(LibreOfficeBackend())
    try:
        from .image import ImageBackend  # type: ignore[import-not-found]
    except Exception:
        ImageBackend = None  # type: ignore[assignment]
    if ImageBackend is not None:
        try:
            registry.register(ImageBackend())
        except Exception:
            pass
    return registry
