"""Provider for the project assistant."""

from typing import Annotated

from fastapi import Depends

from src.ai.dependencies.conversation import get_conversation_store
from src.ai.dependencies.llm import get_llm_client
from src.ai.interfaces import ConversationStore, LLMClient
from src.ai.services import ProjectAssistant
from src.ai.tools import PROJECT_TOOLS
from src.core.dependencies import SettingsDep
from src.project.dependencies import ProjectServiceDep


def get_assistant(
    service: ProjectServiceDep,
    llm: Annotated[LLMClient, Depends(get_llm_client)],
    conversations: Annotated[ConversationStore, Depends(get_conversation_store)],
    settings: SettingsDep,
) -> ProjectAssistant:
    return ProjectAssistant(
        llm=llm,
        tools=PROJECT_TOOLS,
        service=service,
        max_iterations=settings.agent_max_iterations,
        today=service.today,
        conversations=conversations,
    )


AssistantDep = Annotated[ProjectAssistant, Depends(get_assistant)]
