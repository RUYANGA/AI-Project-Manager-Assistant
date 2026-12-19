"""The base error and one reusable error per HTTP status.

Raise these directly, or subclass them for an error you raise in several places:

    raise NotFoundError("No invoice with id 7.")
    raise ConflictError("That slug is taken.", code="slug_taken")

    class InvoiceNotFoundError(NotFoundError):
        code = "invoice_not_found"
"""

from __future__ import annotations

from typing import Any

from fastapi import status


class AppError(Exception):
    """Base class for every error the API reports on purpose."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"
    default_message: str = "The request could not be processed."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)
        if code is not None:
            self.code = code  # per-instance override, the class value stays untouched
        self.details = details
        self.headers = headers

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, message={self.message!r})"


# ================================================================ generic errors (one per HTTP status)


class BadRequestError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "not_authenticated"
    default_message = "Authentication is required."

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.headers = {"WWW-Authenticate": "Bearer", **(self.headers or {})}


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"
    default_message = "You are not allowed to do this."


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    default_message = "The request conflicts with the current state."


class UnprocessableError(AppError):
    """Input is well-formed but breaks a business rule."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "unprocessable"


class TooManyRequestsError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_requests"
    default_message = "Too many requests. Please slow down."


class ExternalServiceError(AppError):
    """A service we depend on (AI provider, email, ...) failed."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "external_service_error"
    default_message = "An external service failed. Please try again shortly."


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"
    default_message = "The service is temporarily unavailable. Please try again shortly."
