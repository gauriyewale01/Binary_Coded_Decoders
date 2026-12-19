"""Domain errors that map to explicit HTTP responses (never unhandled 500s)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class AdminAIError(Exception):
    status_code = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message: str, *, code: Optional[str] = None, details: Optional[List[Dict[str, Any]]] = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or []


class BadRequestError(AdminAIError):
    status_code = 400
    code = "BAD_REQUEST"


class ValidationError(AdminAIError):
    """Schema / payload validation failure -> HTTP 422."""

    status_code = 422
    code = "VALIDATION_ERROR"


class AuthenticationError(AdminAIError):
    status_code = 401
    code = "UNAUTHENTICATED"


class AuthorizationError(AdminAIError):
    status_code = 403
    code = "FORBIDDEN"


class NotFoundError(AdminAIError):
    status_code = 404
    code = "NOT_FOUND"


class MethodNotAllowedError(AdminAIError):
    status_code = 405
    code = "METHOD_NOT_ALLOWED"


class PayloadTooLargeError(AdminAIError):
    status_code = 413
    code = "PAYLOAD_TOO_LARGE"


class ProviderNotConfiguredError(AdminAIError):
    status_code = 503
    code = "DATA_SOURCE_NOT_CONFIGURED"


class ProviderError(AdminAIError):
    status_code = 502
    code = "DATA_SOURCE_ERROR"
