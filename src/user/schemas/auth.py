"""Schemas for registration, login, tokens and password recovery."""

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from src.user.models import OTPPurpose, UserRole


def _strong_password(value: str) -> str:
    problems = []
    if not re.search(r"[a-z]", value):
        problems.append("a lowercase letter")
    if not re.search(r"[A-Z]", value):
        problems.append("an uppercase letter")
    if not re.search(r"\d", value):
        problems.append("a digit")
    if problems:
        raise ValueError("Password must contain " + ", ".join(problems) + ".")
    return value


Password = Annotated[
    str,
    Field(
        min_length=8,
        max_length=128,
        description="8+ characters with upper and lower case letters and a digit.",
    ),
    AfterValidator(_strong_password),
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
OTP = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{4,10}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- requests


class RegisterRequest(_Strict):
    email: EmailStr
    full_name: FullName
    password: Password


class LoginRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(_Strict):
    refresh_token: str = Field(min_length=1)


class EmailRequest(_Strict):
    email: EmailStr


class VerifyEmailRequest(_Strict):
    email: EmailStr
    code: OTP


class ResendOTPRequest(_Strict):
    email: EmailStr
    purpose: OTPPurpose = OTPPurpose.VERIFY_EMAIL


class VerifyOTPRequest(_Strict):
    email: EmailStr
    code: OTP


class _NewPassword(_Strict):
    new_password: Password
    confirm_password: str

    @model_validator(mode="after")
    def _passwords_match(self) -> Self:
        if self.new_password != self.confirm_password:
            raise ValueError("new_password and confirm_password do not match.")
        return self


class ResetPasswordRequest(_NewPassword):
    reset_token: str = Field(min_length=1, description="The token returned by /auth/verify-otp.")


class ChangePasswordRequest(_NewPassword):
    current_password: str = Field(min_length=1, max_length=128)


class UserUpdate(_Strict):
    full_name: FullName


# ---------------------------------------------------------------- responses


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    is_verified: bool
    last_login_at: datetime | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 (OAuth token type, not a secret)
    expires_in: int = Field(description="Access token lifetime in seconds.")


class ResetTokenResponse(BaseModel):
    reset_token: str
    expires_in: int = Field(description="Reset token lifetime in seconds.")


class MessageResponse(BaseModel):
    message: str
