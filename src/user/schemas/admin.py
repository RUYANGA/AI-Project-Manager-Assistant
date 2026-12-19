"""Schemas for user management by administrators."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr

from src.user.models import UserRole
from src.user.schemas.auth import FullName, Password, UserRead


class AdminUserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: FullName
    password: Password
    role: UserRole = UserRole.USER
    is_active: bool = True
    is_verified: bool = True  # an admin vouches for the account, so no email code is needed


class AdminUserUpdate(BaseModel):
    """Partial update: only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr | None = None
    full_name: FullName | None = None
    password: Password | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    is_verified: bool | None = None


class AdminUserRead(UserRead):
    failed_login_attempts: int
    locked_until: datetime | None
    updated_at: datetime


class AdminUserList(BaseModel):
    total: int
    items: list[AdminUserRead]
