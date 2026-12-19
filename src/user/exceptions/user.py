"""Errors about accounts, sign-in and one-time codes."""

from src.common.exceptions import BadRequestError, ConflictError, NotFoundError, PermissionDeniedError


class UserNotFoundError(NotFoundError):
    code = "user_not_found"


class EmailAlreadyRegisteredError(ConflictError):
    code = "email_already_registered"


class EmailNotVerifiedError(PermissionDeniedError):
    code = "email_not_verified"


class InvalidOTPError(BadRequestError):
    code = "invalid_otp"
