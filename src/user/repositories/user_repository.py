"""Data access for users and one-time codes."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from src.user.models import OTPCode, OTPPurpose, User, UserRole


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- users ----------

    def get(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return self.db.scalars(stmt).first()

    def add(self, user: User) -> User:
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def list(
        self,
        *,
        query: str | None = None,
        role: UserRole | None = None,
        is_active: bool | None = None,
        is_verified: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[int, Sequence[User]]:
        stmt = select(User)
        if query:
            pattern = f"%{query.strip().lower()}%"
            stmt = stmt.where(
                or_(func.lower(User.email).like(pattern), func.lower(User.full_name).like(pattern))
            )
        if role is not None:
            stmt = stmt.where(User.role == role)
        if is_active is not None:
            stmt = stmt.where(User.is_active == is_active)
        if is_verified is not None:
            stmt = stmt.where(User.is_verified == is_verified)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.db.scalars(
            stmt.order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(limit)
        ).all()
        return total, items

    def count_active_admins(self) -> int:
        stmt = select(func.count()).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
        return self.db.scalar(stmt) or 0

    def delete(self, user: User) -> None:
        self.db.delete(user)
        self.db.commit()

    def save(self, user: User) -> User:
        self.db.commit()
        self.db.refresh(user)
        return user

    # ---------- one-time codes ----------

    def latest_otp(self, user_id: int, purpose: OTPPurpose) -> OTPCode | None:
        stmt = (
            select(OTPCode)
            .where(OTPCode.user_id == user_id, OTPCode.purpose == purpose)
            .order_by(OTPCode.created_at.desc(), OTPCode.id.desc())
        )
        return self.db.scalars(stmt).first()

    def replace_otp(self, otp: OTPCode, now: datetime) -> OTPCode:
        """Invalidate every unused code for the same user and purpose, then store the new one."""
        self.db.execute(
            update(OTPCode)
            .where(
                OTPCode.user_id == otp.user_id,
                OTPCode.purpose == otp.purpose,
                OTPCode.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )
        self.db.add(otp)
        self.db.commit()
        self.db.refresh(otp)
        return otp

    def save_otp(self, otp: OTPCode) -> None:
        self.db.commit()
