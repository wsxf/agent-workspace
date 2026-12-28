"""Abstract interface implemented by all conversion backends."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..models import BackendRequest, BackendResponse, DetectedFormat


class Backend(ABC):
    """A converter from a detected input format to a target format (PDF)."""

    name: str = ""

    @abstractmethod
    def supports(self, detected: DetectedFormat, target: str = "pdf") -> bool:
        """Return True when this backend can convert ``detected`` to ``target``."""

    @abstractmethod
    def available(self) -> bool:
        """Return True when the backend runtime is usable on this machine."""

    def version(self) -> Optional[str]:
        """Return a human-readable backend version, or None when unknown."""
        return None

    @abstractmethod
    def convert(self, request: BackendRequest) -> BackendResponse:
        """Convert ``request.source`` and return the produced PDF response."""
