"""Provider for the conversation store (one per configuration, shared by all requests)."""

from functools import lru_cache

from src.ai.interfaces import ConversationStore
from src.ai.services import InMemoryConversationStore
from src.core.dependencies import SettingsDep


@lru_cache
def _cached_store(ttl_minutes: int, max_messages: int, max_conversations: int) -> ConversationStore:
    return InMemoryConversationStore(
        ttl_seconds=ttl_minutes * 60, max_messages=max_messages, max_conversations=max_conversations
    )


def get_conversation_store(settings: SettingsDep) -> ConversationStore:
    return _cached_store(
        settings.conversation_ttl_minutes, settings.conversation_max_messages, settings.conversation_max_count
    )
