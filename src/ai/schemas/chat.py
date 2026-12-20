"""Schemas for the AI chat endpoint."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000, examples=["Which projects are overdue?"])


class ToolCallRecord(BaseModel):
    """One function the AI asked to run, and what it returned. Useful for auditing."""

    name: str
    arguments: dict[str, Any]
    result: Any
    ok: bool


class ChatResponse(BaseModel):
    answer: str
    tool_calls: list[ToolCallRecord]
    model: str
    conversation_id: str = Field(
        default="",
        description="Send it back in the X-Conversation-ID header to continue this conversation.",
    )
