"""Read-only account lookups for administrators' questions to the assistant."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from src.user.exceptions import UserNotFoundError
from src.user.models import User, UserRole
from src.user.models.user import utcnow
from src.user.repositories import UserRepository
from src.user.schemas.admin import AdminUserRead

#: Accounts created in the last this-many days count as "new".
NEW_ACCOUNT_DAYS = 30


class UserDirectoryService:
    """Implements `UserDirectory`: it only reads, and returns the same safe fields as the admin API."""

    def __init__(self, db: Session, now: Callable[[], datetime] = utcnow) -> None:
        self._db = db
        self._repo = UserRepository(db)
        self._now = now

    @staticmethod
    def _public(user: User) -> dict[str, Any]:
        return AdminUserRead.model_validate(user).model_dump(mode="json")

    def find_users(
        self,
        *,
        query: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        is_verified: bool | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        total, users = self._repo.list(
            query=query,
            role=UserRole(role) if role else None,
            is_active=is_active,
            is_verified=is_verified,
            limit=limit,
        )
        return {"total": total, "items": [self._public(u) for u in users]}

    def get_user(self, email: str) -> dict[str, Any]:
        user = self._repo.get_by_email(email.strip().lower())
        if user is None:
            raise UserNotFoundError(f"No account with the email '{email}'.")
        return self._public(user)

    def _count(self, *conditions: ColumnElement[bool]) -> int:
        return self._db.scalar(select(func.count(User.id)).where(*conditions)) or 0

    def user_statistics(self) -> dict[str, Any]:
        now = self._now()
        return {
            "total": self._count(),
            "by_role": {role.value: self._count(User.role == role) for role in UserRole},
            "active": self._count(User.is_active.is_(True)),
            "deactivated": self._count(User.is_active.is_(False)),
            "verified": self._count(User.is_verified.is_(True)),
            "unverified": self._count(User.is_verified.is_(False)),
            "locked_now": self._count(User.locked_until.is_not(None), User.locked_until > now),
            "never_signed_in": self._count(User.last_login_at.is_(None)),
            f"created_last_{NEW_ACCOUNT_DAYS}_days": self._count(
                User.created_at >= now - timedelta(days=NEW_ACCOUNT_DAYS)
            ),
        }
