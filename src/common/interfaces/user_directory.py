"""Read-only access to user accounts, for administrators' questions to the assistant."""

from typing import Any, Protocol, runtime_checkable

from fastapi import Request

#: Attribute of `request.state` holding the directory. Only set for administrators.
USER_DIRECTORY_STATE_KEY = "user_directory"


@runtime_checkable
class UserDirectory(Protocol):
    """Looks up accounts. It has no way to create, change or delete one.

    Results never contain a password hash, one-time code, token or session data.
    """

    def find_users(
        self,
        *,
        query: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        is_verified: bool | None = None,
        limit: int = 50,
    ) -> dict[str, Any]: ...

    def get_user(self, email: str) -> dict[str, Any]: ...

    def user_statistics(self) -> dict[str, Any]: ...


def get_user_directory(request: Request) -> UserDirectory | None:
    """The directory for this request, or None unless the caller is an administrator."""
    directory = getattr(request.state, USER_DIRECTORY_STATE_KEY, None)
    return directory if isinstance(directory, UserDirectory) else None
