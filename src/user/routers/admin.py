"""User management (CRUD). Administrators only."""

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from src.common.schemas import error_responses
from src.project.dependencies import ProjectServiceDep
from src.user.dependencies import CurrentAdmin, UserAdminServiceDep
from src.user.models import UserRole
from src.user.schemas.admin import AdminUserCreate, AdminUserList, AdminUserRead, AdminUserUpdate
from src.user.schemas.auth import MessageResponse

router = APIRouter(prefix="/admin/users", tags=["Admin: Users"])

ERRORS = error_responses(
    403,
    404,
    409,
    d403="Not an admin, or the action would lock admins out",
    d404="User not found",
    d409="Email already registered",
)


@router.get("", response_model=AdminUserList, responses=error_responses(403))
def list_users(
    admin: CurrentAdmin,
    service: UserAdminServiceDep,
    q: Annotated[str | None, Query(max_length=100, description="Search in email and name")] = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
    is_verified: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AdminUserList:
    return service.list(
        query=q, role=role, is_active=is_active, is_verified=is_verified, offset=offset, limit=limit
    )


@router.post("", response_model=AdminUserRead, status_code=status.HTTP_201_CREATED, responses=ERRORS)
def create_user(payload: AdminUserCreate, admin: CurrentAdmin, service: UserAdminServiceDep) -> AdminUserRead:
    """Create an account. It is verified by default, so the user can sign in at once."""
    return service.create(payload, admin)


@router.get("/{user_id}", response_model=AdminUserRead, responses=ERRORS)
def get_user(user_id: int, admin: CurrentAdmin, service: UserAdminServiceDep) -> AdminUserRead:
    return service.get(user_id)


@router.patch("/{user_id}", response_model=AdminUserRead, responses=ERRORS)
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    admin: CurrentAdmin,
    service: UserAdminServiceDep,
    projects: ProjectServiceDep,
) -> AdminUserRead:
    """Change any field. Setting a password or deactivating the account signs the user out everywhere.

    Projects are owned by email address, so changing the email moves the user's projects with it.
    """
    previous_email = service.get(user_id).email
    updated = service.update(user_id, payload, admin)
    if updated.email != previous_email:
        projects.rename_owner(previous_email, updated.email)
    return updated


@router.post("/{user_id}/unlock", response_model=AdminUserRead, responses=ERRORS)
def unlock_user(user_id: int, admin: CurrentAdmin, service: UserAdminServiceDep) -> AdminUserRead:
    """Clear a temporary lock caused by failed logins."""
    return service.unlock(user_id, admin)


@router.post("/{user_id}/revoke-sessions", response_model=MessageResponse, responses=ERRORS)
def revoke_sessions(user_id: int, admin: CurrentAdmin, service: UserAdminServiceDep) -> MessageResponse:
    """Sign the user out on every device."""
    service.revoke_sessions(user_id, admin)
    return MessageResponse(message="All sessions of this user have been revoked.")


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORS)
def delete_user(user_id: int, admin: CurrentAdmin, service: UserAdminServiceDep) -> Response:
    service.delete(user_id, admin)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
