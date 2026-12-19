"""Contract for user data access. Services depend on this, not on a specific database."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from src.user.models import OTPCode, OTPPurpose, User, UserRole


@runtime_checkable
class UserRepositoryInterface(Protocol):
    def get(self, user_id: int) -> User | None: ...

    def get_by_email(self, email: str) -> User | None: ...

    def list(
        self,
        *,
        query: str | None = None,
        role: UserRole | None = None,
        is_active: bool | None = None,
        is_verified: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[int, Sequence[User]]: ...

    def count_active_admins(self) -> int: ...

    def add(self, user: User) -> User: ...

    def save(self, user: User) -> User: ...

    def delete(self, user: User) -> None: ...

    def latest_otp(self, user_id: int, purpose: OTPPurpose) -> OTPCode | None: ...

    def replace_otp(self, otp: OTPCode, now: datetime) -> OTPCode: ...

    def save_otp(self, otp: OTPCode) -> None: ...
