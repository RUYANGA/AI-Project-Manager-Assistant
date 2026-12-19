"""Providers for the user module's services and the email sender."""

from typing import Annotated

from fastapi import Depends

from src.core.dependencies import DbSession, SettingsDep
from src.user.interfaces import EmailSender
from src.user.services.admin_service import UserAdminService
from src.user.services.auth_service import AuthService
from src.user.services.email_service import build_email_sender


def get_email_sender(settings: SettingsDep) -> EmailSender:
    return build_email_sender(settings)


def get_auth_service(
    db: DbSession, settings: SettingsDep, email_sender: Annotated[EmailSender, Depends(get_email_sender)]
) -> AuthService:
    return AuthService(db, email_sender, settings)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_user_admin_service(db: DbSession) -> UserAdminService:
    return UserAdminService(db)


UserAdminServiceDep = Annotated[UserAdminService, Depends(get_user_admin_service)]
