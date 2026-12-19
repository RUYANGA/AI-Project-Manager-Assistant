"""AI assistant endpoint: natural-language questions answered from the real database."""

import json
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.routing import APIRoute

from src.ai.dependencies import AssistantDep
from src.ai.schemas import ChatRequest, ChatResponse
from src.common.schemas import error_responses


class LenientJSONRequest(Request):
    """Accepts raw line breaks and tabs inside JSON strings (common when pasting multi-line text)."""

    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            self._json = json.loads(await self.body(), strict=False)
        return self._json


class LenientJSONRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def lenient_handler(request: Request) -> Response:
            return await handler(LenientJSONRequest(request.scope, request.receive))

        return lenient_handler


router = APIRouter(prefix="/chat", tags=["AI Assistant"], route_class=LenientJSONRoute)


@router.post(
    "",
    response_model=ChatResponse,
    responses=error_responses(
        502,
        503,
        d502="The AI provider failed",
        d503="AI not configured (GROQ_API_KEY), or its usage limit was reached (see Retry-After)",
    ),
)
def chat(payload: ChatRequest, assistant: AssistantDep) -> ChatResponse:
    """Ask the assistant anything about your projects.

    The response includes `tool_calls`: every function the AI ran and what it
    returned, so you can check where each answer came from.
    """
    return assistant.chat(payload.message)
