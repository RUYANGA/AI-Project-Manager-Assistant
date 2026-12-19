"""Contract for the language-model client used by the assistant.

The agent depends only on this interface, never on a vendor SDK, so the provider
can be swapped (Groq, OpenAI, a local server...) and tests can use a fake.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class LLMToolCall:
    id: str
    name: str
    arguments: str  # raw JSON string, validated later by the tool registry


@dataclass
class LLMReply:
    content: str | None
    tool_calls: list[LLMToolCall] = field(default_factory=list)


@runtime_checkable
class LLMClient(Protocol):
    model: str

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        allow_tools: bool = True,
    ) -> LLMReply:
        """Send the conversation and tool definitions; return text and/or tool calls.

        Raises src.ai.exceptions.LLMProviderError when the provider fails.
        """
        ...
