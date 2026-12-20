"""Authentication guards: the signed-in user and the admin check."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.common.exceptions import AuthenticationError, PermissionDeniedError
from src.common.interfaces import USER_DIRECTORY_STATE_KEY
from src.common.schemas import REQUESTER_STATE_KEY, Requester
from src.core.dependencies import DbSession
from src.user.dependencies.services import AuthServiceDep
from src.user.models import User
from src.user.services.directory_service import UserDirectoryService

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


def identify_requester(
    request: Request,
    auth: AuthServiceDep,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Records who is calling a public endpoint, without requiring a login.

    No credentials: the caller is a guest. Credentials that are sent must be valid,
    otherwise the request fails with 401, so clients know to refresh their token
    instead of silently being treated as a guest.

    Administrators also get a read-only user directory, so they can ask the assistant
    about accounts. Nobody else gets one.
    """
    requester: Requester | None = None
    directory: UserDirectoryService | None = None
    if credentials is not None:
        user = get_current_user(auth, credentials)
        requester = Requester(
            user_id=user.id, full_name=user.full_name, email=user.email, is_admin=user.is_admin
        )
        if user.is_admin:
            directory = UserDirectoryService(db)
    setattr(request.state, REQUESTER_STATE_KEY, requester)
    setattr(request.state, USER_DIRECTORY_STATE_KEY, directory)
