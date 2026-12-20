"""The tool-calling loop.

user message ─► LLM decides ─► tool call? ─yes─► run Python function ─► result back to LLM ─┐
                                  │                                                         │
                                  no ◄──────────────────────────────────────────────────────┘
                                  ▼
                           final answer to user

Conversations: earlier messages (user questions and assistant answers) are loaded from
a ConversationStore and sent before the new message, so follow-ups like "set its
deadline to tomorrow" are understood. Tool results are not replayed: the model calls
the tools again, so answers always use current data.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

from src.ai.interfaces import ConversationStore, LLMClient
from src.ai.prompts import build_system_prompt
from src.ai.schemas import ChatResponse, ToolCallRecord
from src.ai.tools import ToolRegistry
from src.common.interfaces import UserDirectory
from src.common.schemas import Requester
from src.project.services import ProjectService

logger = logging.getLogger(__name__)

FALLBACK_ANSWER = "Sorry, I could not complete that request. Please try rephrasing it."

#: Longest assistant answer kept in a conversation's memory.
MAX_REMEMBERED_ANSWER = 4000


def conversation_owner(requester: Requester | None) -> str:
    """Who a conversation belongs to: a signed-in user, or the guest who started it."""
    return f"user:{requester.user_id}" if requester is not None else "guest"


class ProjectAssistant:
    def __init__(
        self,
        *,
        llm: LLMClient,
        tools: ToolRegistry,
        service: ProjectService,
        max_iterations: int = 6,
        today: Callable[[], date] = date.today,
        conversations: ConversationStore | None = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.service = service
        self.max_iterations = max_iterations
        self._today = today
        self.conversations = conversations

    def chat(
        self,
        message: str,
        requester: Requester | None = None,
        directory: UserDirectory | None = None,
        conversation_id: str | None = None,
    ) -> ChatResponse:
        """Answer one message, remembering the conversation it belongs to.

        `requester` is the signed-in user (None for a guest). `directory` gives
        administrators read-only answers about accounts; it is ignored for anyone else.
        `conversation_id` continues an earlier conversation of the same requester; an
        unknown, expired or someone else's id starts a new conversation.
        """
        owner = conversation_owner(requester)
        history: list[dict[str, Any]] | None = None
        if conversation_id and self.conversations is not None:
            history = self.conversations.load(conversation_id, owner)
        if history is None:
            history = []
            conversation_id = uuid.uuid4().hex if self.conversations is not None else ""

        response = self._answer(message, history, requester, directory)

        if self.conversations is not None and conversation_id:
            remembered = [
                *history,
                {"role": "user", "content": message},
                {"role": "assistant", "content": response.answer[:MAX_REMEMBERED_ANSWER]},
            ]
            self.conversations.save(conversation_id, owner, remembered)
        response.conversation_id = conversation_id or ""
        return response

    def _answer(
        self,
        message: str,
        history: list[dict[str, Any]],
        requester: Requester | None,
        directory: UserDirectory | None,
    ) -> ChatResponse:
        is_admin = requester is not None and requester.is_admin and directory is not None
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(self._today(), requester)},
            *history,
            {"role": "user", "content": message},
        ]
        definitions = self.tools.definitions(include_admin=is_admin)
        records: list[ToolCallRecord] = []

        for iteration in range(self.max_iterations):
            # On the last round, force a written answer instead of more tool calls.
            last_round = iteration == self.max_iterations - 1
            reply = self.llm.complete(messages, definitions, allow_tools=not last_round)

            if not reply.tool_calls:
                return ChatResponse(
                    answer=(reply.content or "").strip() or FALLBACK_ANSWER,
                    tool_calls=records,
                    model=self.llm.model,
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.arguments},
                        }
                        for call in reply.tool_calls
                    ],
                }
            )

            for call in reply.tool_calls:
                result = self.tools.execute(
                    call.name, call.arguments, self.service, requester, directory if is_admin else None
                )
                records.append(
                    ToolCallRecord(
                        name=result.name, arguments=result.arguments, result=result.result, ok=result.ok
                    )
                )
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result.to_message_content()}
                )

        logger.warning("Agent stopped after %d iterations without a final answer", self.max_iterations)
        return ChatResponse(answer=FALLBACK_ANSWER, tool_calls=records, model=self.llm.model)
