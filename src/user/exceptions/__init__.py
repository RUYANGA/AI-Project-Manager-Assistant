"""Errors of the user module."""

from src.user.exceptions.user import (
    EmailAlreadyRegisteredError,
    EmailNotVerifiedError,
    InvalidOTPError,
    UserNotFoundError,
)

__all__ = [
    "EmailAlreadyRegisteredError",
    "EmailNotVerifiedError",
    "InvalidOTPError",
    "UserNotFoundError",
]
