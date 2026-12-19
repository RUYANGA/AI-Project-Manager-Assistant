"""FastAPI dependencies of the AI module."""

from src.ai.dependencies.assistant import AssistantDep, get_assistant
from src.ai.dependencies.llm import get_llm_client

__all__ = [
    "AssistantDep",
    "get_assistant",
    "get_llm_client",
]
