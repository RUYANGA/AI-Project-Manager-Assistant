"""The tool-calling loop.

user message ─► LLM decides ─► tool call? ─yes─► run Python function ─► result back to LLM ─┐
                                  │                                                         │
                                  no ◄──────────────────────────────────────────────────────┘
                                  ▼
                           final answer to user
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from src.ai.interfaces import LLMClient
from src.ai.prompts import build_system_prompt
from src.ai.schemas import ChatResponse, ToolCallRecord
from src.ai.tools import ToolRegistry
from src.common.interfaces import UserDirectory
from src.common.schemas import Requester
from src.project.services import ProjectService

logger = logging.getLogger(__name__)

FALLBACK_ANSWER = "Sorry, I could not complete that request. Please try rephrasing it."


class ProjectAssistant:
    def __init__(
        self,
        *,
        llm: LLMClient,
        tools: ToolRegistry,
        service: ProjectService,
        max_iterations: int = 6,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.service = service
        self.max_iterations = max_iterations
        self._today = today

    def chat(
        self,
        message: str,
        requester: Requester | None = None,
        directory: UserDirectory | None = None,
    ) -> ChatResponse:
        """Answer one message.

        `requester` is the signed-in user (None for a guest). `directory` gives
        administrators read-only answers about accounts; it is ignored for anyone else.
        """
        is_admin = requester is not None and requester.is_admin and directory is not None
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(self._today(), requester)},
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
