"""AI assistant endpoint: natural-language questions answered from the real database."""

import json
import re
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.routing import APIRoute

from src.ai.dependencies import AssistantDep
from src.ai.schemas import ChatRequest, ChatResponse
from src.common.interfaces import UserDirectory, get_user_directory
from src.common.schemas import Requester, error_responses, get_requester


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

CONVERSATION_HEADER = "X-Conversation-ID"
_CONVERSATION_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


@router.post(
    "",
    response_model=ChatResponse,
    responses=error_responses(
        401,
        502,
        503,
        d401="An Authorization header was sent but the token is invalid or expired",
        d502="The AI provider failed",
        d503="AI not configured (GROQ_API_KEY), or its usage limit was reached (see Retry-After)",
    ),
)
def chat(
    payload: ChatRequest,
    assistant: AssistantDep,
    requester: Annotated[Requester | None, Depends(get_requester)],
    directory: Annotated[UserDirectory | None, Depends(get_user_directory)],
    response: Response,
    conversation_id: Annotated[
        str | None,
        Header(
            alias=CONVERSATION_HEADER,
            description="The conversation_id of an earlier answer, to continue that conversation.",
        ),
    ] = None,
) -> ChatResponse:
    """Ask the assistant anything about your projects.

    No login is needed to ask questions. Creating a project requires signing in:
    send `Authorization: Bearer <access_token>` and the project is owned by you.
    Guests who ask to create one are told to sign in first.

    Members only see their own projects. Administrators see every project and can also
    ask about user accounts (read-only: the assistant never changes an account).

    The assistant remembers the conversation: send the `conversation_id` it returns in
    the `X-Conversation-ID` header of your next message, so follow-ups such as "set its
    deadline to tomorrow" are understood. Leave the header out to start a new conversation.

    The response includes `tool_calls`: every function the AI ran and what it
    returned, so you can check where each answer came from.
    """
    if conversation_id is not None and not _CONVERSATION_ID.fullmatch(conversation_id):
        conversation_id = None  # malformed: start a new conversation
    result = assistant.chat(payload.message, requester, directory, conversation_id)
    if result.conversation_id:
        response.headers[CONVERSATION_HEADER] = result.conversation_id
    return result
