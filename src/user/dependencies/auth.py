"""Authentication guards: the signed-in user and the admin check."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.common.exceptions import AuthenticationError, PermissionDeniedError
from src.user.dependencies.services import AuthServiceDep
from src.user.models import User

_bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/login.")


def get_current_user(
    auth: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Not authenticated. Send 'Authorization: Bearer <access_token>'.")
    return auth.authenticate(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise PermissionDeniedError("Administrator access is required.")
    return user


CurrentAdmin = Annotated[User, Depends(get_current_admin)]
