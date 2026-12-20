"""Who is making a request, shared without exposing the user account itself."""

from dataclasses import dataclass

from fastapi import Request

#: Attribute of `request.state` that holds the current `Requester` (or None for a guest).
REQUESTER_STATE_KEY = "requester"


@dataclass(frozen=True, slots=True)
class Requester:
    """The signed-in person behind a request.

    Only what other modules need to know about the caller: never a password, code or
    token. The AI module gets this instead of the user account, so it can act for the
    caller (their own projects) without being able to read or change any account.
    """

    user_id: int
    full_name: str
    email: str
    is_admin: bool = False


def get_requester(request: Request) -> Requester | None:
    """The requester recorded for this request, or None when the caller is a guest."""
    requester = getattr(request.state, REQUESTER_STATE_KEY, None)
    return requester if isinstance(requester, Requester) else None
