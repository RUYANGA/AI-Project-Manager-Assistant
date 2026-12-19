"""User management for administrators."""

from __future__ import annotations

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.common.exceptions import PermissionDeniedError
from src.core.security import hash_password
from src.user.exceptions import EmailAlreadyRegisteredError, UserNotFoundError
from src.user.interfaces import UserRepositoryInterface
from src.user.models import User, UserRole
from src.user.repositories import UserRepository
from src.user.schemas.admin import AdminUserCreate, AdminUserList, AdminUserRead, AdminUserUpdate

logger = logging.getLogger(__name__)


class UserAdminService:
    def __init__(self, db: Session, repo: UserRepositoryInterface | None = None) -> None:
        self.db = db
        self.repo: UserRepositoryInterface = repo or UserRepository(db)

    def _get_or_404(self, user_id: int) -> User:
        user = self.repo.get(user_id)
        if user is None:
            raise UserNotFoundError(f"No user with id {user_id}.")
        return user

    def _ensure_email_free(self, email: str, exclude_id: int | None = None) -> None:
        existing = self.repo.get_by_email(email)
        if existing is not None and existing.id != exclude_id:
            raise EmailAlreadyRegisteredError("An account with this email already exists.")

    def _would_remove_last_admin(self, user: User) -> bool:
        return user.is_admin and user.is_active and self.repo.count_active_admins() <= 1

    # ---------- queries ----------

    def list(
        self,
        *,
        query: str | None = None,
        role: UserRole | None = None,
        is_active: bool | None = None,
        is_verified: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> AdminUserList:
        total, items = self.repo.list(
            query=query, role=role, is_active=is_active, is_verified=is_verified, offset=offset, limit=limit
        )
        return AdminUserList(total=total, items=[AdminUserRead.model_validate(u) for u in items])

    def get(self, user_id: int) -> AdminUserRead:
        return AdminUserRead.model_validate(self._get_or_404(user_id))

    # ---------- commands ----------

    def create(self, data: AdminUserCreate, actor: User) -> AdminUserRead:
        email = data.email.lower()
        self._ensure_email_free(email)
        user = User(
            email=email,
            full_name=data.full_name,
            hashed_password=hash_password(data.password),
            role=data.role,
            is_active=data.is_active,
            is_verified=data.is_verified,
        )
        try:
            user = self.repo.add(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise EmailAlreadyRegisteredError("An account with this email already exists.") from exc
        logger.info("Admin %s created user %s (role=%s)", actor.id, user.id, user.role)
        return AdminUserRead.model_validate(user)

    def update(self, user_id: int, data: AdminUserUpdate, actor: User) -> AdminUserRead:
        user = self._get_or_404(user_id)
        changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}

        if user.id == actor.id:
            if changes.get("role", user.role) != UserRole.ADMIN:
                raise PermissionDeniedError("You cannot remove your own admin role.")
            if changes.get("is_active") is False:
                raise PermissionDeniedError("You cannot deactivate your own account.")
        demoted = changes.get("role", user.role) != UserRole.ADMIN
        deactivated = changes.get("is_active") is False
        if (demoted or deactivated) and self._would_remove_last_admin(user):
            raise PermissionDeniedError("There must be at least one active admin.")

        if "email" in changes:
            changes["email"] = changes["email"].lower()
            self._ensure_email_free(changes["email"], exclude_id=user.id)
        if "password" in changes:
            user.hashed_password = hash_password(changes.pop("password"))
            user.token_version += 1  # sign the user out everywhere
            user.failed_login_attempts = 0
            user.locked_until = None
        if changes.get("is_active") is False:
            user.token_version += 1
        for field, value in changes.items():
            setattr(user, field, value)

        try:
            user = self.repo.save(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise EmailAlreadyRegisteredError("An account with this email already exists.") from exc
        logger.info("Admin %s updated user %s: %s", actor.id, user.id, sorted(data.model_fields_set))
        return AdminUserRead.model_validate(user)

    def unlock(self, user_id: int, actor: User) -> AdminUserRead:
        user = self._get_or_404(user_id)
        user.failed_login_attempts = 0
        user.locked_until = None
        logger.info("Admin %s unlocked user %s", actor.id, user.id)
        return AdminUserRead.model_validate(self.repo.save(user))

    def revoke_sessions(self, user_id: int, actor: User) -> None:
        user = self._get_or_404(user_id)
        user.token_version += 1
        self.repo.save(user)
        logger.info("Admin %s revoked sessions of user %s", actor.id, user.id)

    def delete(self, user_id: int, actor: User) -> None:
        user = self._get_or_404(user_id)
        if user.id == actor.id:
            raise PermissionDeniedError("You cannot delete your own account.")
        if self._would_remove_last_admin(user):
            raise PermissionDeniedError("There must be at least one active admin.")
        self.repo.delete(user)
        logger.info("Admin %s deleted user %s", actor.id, user_id)
