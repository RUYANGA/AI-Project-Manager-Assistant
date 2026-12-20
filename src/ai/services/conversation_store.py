"""In-memory conversation store: the default, needing no database table.

Conversations live in the process: they are lost on restart and not shared between
several workers or servers. Behind `ConversationStore`, so a shared store (Redis, a
table) can replace it without touching the assistant.
"""

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class _Conversation:
    owner: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    touched_at: float = 0.0


class InMemoryConversationStore:
    def __init__(
        self,
        *,
        ttl_seconds: float,
        max_messages: int,
        max_conversations: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_messages = max_messages
        self.max_conversations = max_conversations
        self._clock = clock
        self._items: OrderedDict[str, _Conversation] = OrderedDict()
        self._lock = Lock()

    def _expired(self, conversation: _Conversation, now: float) -> bool:
        return now - conversation.touched_at > self.ttl_seconds

    def load(self, conversation_id: str, owner: str) -> list[dict[str, Any]] | None:
        now = self._clock()
        with self._lock:
            conversation = self._items.get(conversation_id)
            if conversation is None:
                return None
            if self._expired(conversation, now):
                del self._items[conversation_id]
                return None
            if conversation.owner != owner:
                return None
            return [dict(m) for m in conversation.messages]

    def save(self, conversation_id: str, owner: str, messages: list[dict[str, Any]]) -> None:
        now = self._clock()
        with self._lock:
            existing = self._items.get(conversation_id)
            if existing is not None and existing.owner != owner and not self._expired(existing, now):
                return  # never overwrite someone else's conversation
            self._items[conversation_id] = _Conversation(
                owner=owner, messages=[dict(m) for m in messages[-self.max_messages :]], touched_at=now
            )
            self._items.move_to_end(conversation_id)
            while len(self._items) > self.max_conversations:
                self._items.popitem(last=False)
