"""Structured exceptions and stable error codes."""
from __future__ import annotations

from typing import Any, Dict, Optional


# Stable machine-readable error codes.
UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
INPUT_NOT_FOUND = "INPUT_NOT_FOUND"
INPUT_TOO_LARGE = "INPUT_TOO_LARGE"
UNSAFE_ARCHIVE = "UNSAFE_ARCHIVE"
UNSAFE_CONTENT = "UNSAFE_CONTENT"
ENCRYPTED_DOCUMENT = "ENCRYPTED_DOCUMENT"
CORRUPT_DOCUMENT = "CORRUPT_DOCUMENT"
REPAIR_FAILED = "REPAIR_FAILED"
BACKEND_UNAVAILABLE = "BACKEND_UNAVAILABLE"
BACKEND_FAILED = "BACKEND_FAILED"
BACKEND_TIMEOUT = "BACKEND_TIMEOUT"
OUTPUT_MISSING = "OUTPUT_MISSING"
OUTPUT_INVALID = "OUTPUT_INVALID"
OUTPUT_EXISTS = "OUTPUT_EXISTS"
VERIFICATION_FAILED = "VERIFICATION_FAILED"
CONTENT_LOSS = "CONTENT_LOSS"
HIDDEN_CONTENT_LEAK = "HIDDEN_CONTENT_LEAK"
FONT_ISSUE = "FONT_ISSUE"
PARSE_ERROR = "PARSE_ERROR"
WORKER_FAILED = "WORKER_FAILED"
INTERNAL_ERROR = "INTERNAL_ERROR"


class OdfError(Exception):
    """Base error carrying a stable code and pipeline stage."""

    code = INTERNAL_ERROR
    stage = "unknown"
    default_message = "OpenDocFlow error"
    retryable = False

    def __init__(
        self,
        message: Optional[str] = None,
        *,
        code: Optional[str] = None,
        stage: Optional[str] = None,
        retryable: Optional[bool] = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if stage is not None:
            self.stage = stage
        if retryable is not None:
            self.retryable = retryable
        self.details = details
        super().__init__(self.message)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "stage": self.stage,
            "retryable": self.retryable,
            "detail": self.details,
        }


class InputNotFoundError(OdfError):
    code = INPUT_NOT_FOUND
    stage = "input"


class InputTooLargeError(OdfError):
    code = INPUT_TOO_LARGE
    stage = "security"


class UnsupportedFormatError(OdfError):
    code = UNSUPPORTED_FORMAT
    stage = "detect"


class UnsafeInputError(OdfError):
    code = UNSAFE_ARCHIVE
    stage = "security"


class EncryptedDocumentError(OdfError):
    code = ENCRYPTED_DOCUMENT
    stage = "preflight"


class CorruptDocumentError(OdfError):
    code = CORRUPT_DOCUMENT
    stage = "repair"


class RepairFailedError(OdfError):
    code = REPAIR_FAILED
    stage = "repair"


class BackendUnavailableError(OdfError):
    code = BACKEND_UNAVAILABLE
    stage = "convert"


class BackendFailedError(OdfError):
    code = BACKEND_FAILED
    stage = "convert"
    retryable = True


class BackendTimeoutError(OdfError):
    code = BACKEND_TIMEOUT
    stage = "convert"
    retryable = True


class OutputMissingError(OdfError):
    code = OUTPUT_MISSING
    stage = "convert"


class OutputInvalidError(OdfError):
    code = OUTPUT_INVALID
    stage = "verify"


class VerificationFailedError(OdfError):
    code = VERIFICATION_FAILED
    stage = "verify"


class ContentLossError(OdfError):
    code = CONTENT_LOSS
    stage = "verify"


class HiddenContentLeakError(OdfError):
    code = HIDDEN_CONTENT_LEAK
    stage = "verify"


class FontIssueError(OdfError):
    code = FONT_ISSUE
    stage = "fonts"


class ParseError(OdfError):
    code = PARSE_ERROR
    stage = "preprocess"
    default_message = "Failed to parse input"


class OutputExistsError(OdfError):
    code = OUTPUT_EXISTS
    stage = "output"
    default_message = "Output file already exists"


class WorkerFailedError(OdfError):
    code = WORKER_FAILED
    stage = "batch"
    retryable = True
