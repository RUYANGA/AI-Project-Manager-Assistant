"""Creates the first administrator of a new deployment from environment variables.

Set INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD and INITIAL_ADMIN_NAME on the server.
At startup the admin is created only if no account uses that email yet: an existing
account is never changed, so a password changed later in the app is not reset by a
restart. The password is validated like any other and never logged.
"""

import logging
from enum import StrEnum

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.core.config import Settings
from src.core.security import hash_password
from src.user.models import User, UserRole
from src.user.repositories import UserRepository
from src.user.schemas.auth import Password

logger = logging.getLogger(__name__)


class BootstrapResult(StrEnum):
    NOT_CONFIGURED = "not_configured"
    CREATED = "created"
    ALREADY_EXISTS = "already_exists"
    INVALID = "invalid"


def ensure_initial_admin(db: Session, settings: Settings) -> BootstrapResult:
    email_setting = (settings.initial_admin_email or "").strip()
    password_setting = settings.initial_admin_password
    if not email_setting or password_setting is None or not password_setting.get_secret_value():
        return BootstrapResult.NOT_CONFIGURED

    try:
        email = TypeAdapter(EmailStr).validate_python(email_setting).lower()
    except ValidationError as exc:
        logger.error(
            "Initial admin not created: INITIAL_ADMIN_EMAIL is invalid (%s).", exc.errors()[0]["msg"]
        )
        return BootstrapResult.INVALID
    try:
        password = TypeAdapter(Password).validate_python(password_setting.get_secret_value())
    except ValidationError as exc:  # the message describes the rule, never the password itself
        logger.error(
            "Initial admin not created: INITIAL_ADMIN_PASSWORD is too weak (%s).", exc.errors()[0]["msg"]
        )
        return BootstrapResult.INVALID

    repo = UserRepository(db)
    if repo.get_by_email(email) is not None:
        logger.info("Initial admin %s already exists; nothing to do.", email)
        return BootstrapResult.ALREADY_EXISTS

    try:
        repo.add(
            User(
                email=email,
                full_name=settings.initial_admin_name.strip(),
                hashed_password=hash_password(password),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
        )
    except IntegrityError:  # another worker created it at the same moment
        db.rollback()
        return BootstrapResult.ALREADY_EXISTS
    logger.info("Created the initial admin %s.", email)
    return BootstrapResult.CREATED
