"""Contract for remembering chat conversations between requests."""

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ConversationStore(Protocol):
    """Keeps the recent messages of each conversation.

    A conversation belongs to one owner (a user, or the guest who started it): loading it
    with another owner returns None, so nobody can continue someone else's conversation.
    """

    def load(self, conversation_id: str, owner: str) -> list[dict[str, Any]] | None:
        """The stored messages, or None if the conversation is unknown, expired or not the owner's."""
        ...

    def save(self, conversation_id: str, owner: str, messages: list[dict[str, Any]]) -> None:
        """Replaces the conversation's messages (the store may keep only the most recent)."""
        ...
