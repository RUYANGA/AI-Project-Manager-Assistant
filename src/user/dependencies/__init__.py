"""FastAPI dependencies of the user module."""

from src.user.dependencies.auth import (
    CurrentAdmin,
    CurrentUser,
    get_current_admin,
    get_current_user,
    identify_requester,
)
from src.user.dependencies.services import (
    AuthServiceDep,
    UserAdminServiceDep,
    get_auth_service,
    get_email_sender,
    get_user_admin_service,
)

__all__ = [
    "AuthServiceDep",
    "CurrentAdmin",
    "CurrentUser",
    "UserAdminServiceDep",
    "get_auth_service",
    "get_current_admin",
    "get_current_user",
    "get_email_sender",
    "get_user_admin_service",
    "identify_requester",
]
