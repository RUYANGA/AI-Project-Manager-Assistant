"""Base errors shared by every module, and the handlers that render them."""

from src.common.exceptions.base import (
    AppError,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ExternalServiceError,
    NotFoundError,
    PermissionDeniedError,
    ServiceUnavailableError,
    TooManyRequestsError,
    UnprocessableError,
)
from src.common.exceptions.handlers import error_response, register_exception_handlers

__all__ = [
    "AppError",
    "AuthenticationError",
    "BadRequestError",
    "ConflictError",
    "ExternalServiceError",
    "NotFoundError",
    "PermissionDeniedError",
    "ServiceUnavailableError",
    "TooManyRequestsError",
    "UnprocessableError",
    "error_response",
    "register_exception_handlers",
]
