"""The concrete classes satisfy the interfaces, and services accept any implementation."""

from typing import cast

from src.ai.clients import OpenAICompatibleClient
from src.ai.interfaces import LLMClient
from src.core.config import Settings
from src.project.interfaces import ProjectRepositoryInterface
from src.project.repositories import ProjectRepository
from src.project.services import ProjectService
from src.user.interfaces import EmailSender, UserRepositoryInterface
from src.user.repositories import UserRepository
from src.user.services.email_service import ConsoleEmailSender, SMTPEmailSender
from tests.conftest import FakeEmailSender, FakeLLM


def test_implementations_satisfy_interfaces(db):
    assert isinstance(OpenAICompatibleClient(api_key="k", base_url="http://x", model="m"), LLMClient)
    assert isinstance(FakeLLM(), LLMClient)
    assert isinstance(ConsoleEmailSender(), EmailSender)
    assert isinstance(SMTPEmailSender(Settings(_env_file=None)), EmailSender)
    assert isinstance(FakeEmailSender(), EmailSender)
    assert isinstance(ProjectRepository(db), ProjectRepositoryInterface)
    assert isinstance(UserRepository(db), UserRepositoryInterface)


def test_service_accepts_an_injected_repository(db):
    class InMemoryProjects:
        def __init__(self):
            self.items = []

        def all(self, owner=None):
            return [p for p in self.items if owner is None or p.owner == owner]

    repo = InMemoryProjects()
    service = ProjectService(db, repo=cast(ProjectRepositoryInterface, repo))
    assert service.repo is cast(object, repo)
    assert service.statistics().total == 0
