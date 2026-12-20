"""Shared test fixtures: a dedicated PostgreSQL test database and a scriptable fake LLM."""

import os
import sys

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

# The tests need their own, separate PostgreSQL database (every table is emptied between tests).
# Set TEST_DATABASE_URL in the environment or in .env. Its name must end in "_test".
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(".env").get("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    sys.exit(
        "TEST_DATABASE_URL is not set. Add it to .env, e.g.\n"
        "TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/ai_project_manager_test"
    )
_test_db_name = make_url(TEST_DATABASE_URL).database or ""
if not _test_db_name.endswith("_test"):
    sys.exit(f"Refusing to run: test database '{_test_db_name}' must end in '_test' (its data is wiped).")

TEST_DB_URL: str = TEST_DATABASE_URL

# Pin every setting the tests depend on, so a local .env or shell variable cannot change results.
os.environ["DATABASE_URL"] = TEST_DB_URL  # never the real database
os.environ["GROQ_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "test"
os.environ["AGENT_MAX_ITERATIONS"] = "6"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"
os.environ["OTP_RESEND_COOLDOWN_SECONDS"] = "0"
os.environ["SMTP_HOST"] = ""

import re
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import src.project.models
import src.user.models  # noqa: F401
from src.ai.dependencies import get_conversation_store, get_llm_client
from src.ai.interfaces import LLMReply, LLMToolCall
from src.ai.services import InMemoryConversationStore
from src.db.session import Base, get_db
from src.main import create_app
from src.project.dependencies import get_project_service
from src.project.services import ProjectService
from src.user.dependencies import get_email_sender

TODAY = date(2026, 12, 19)


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(TEST_DB_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.drop_all(engine)  # start from the declared schema
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _truncate_all(engine) -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db(test_engine) -> Iterator[Session]:
    _truncate_all(test_engine)
    session = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def service(db: Session) -> ProjectService:
    return ProjectService(db, today=lambda: TODAY)


class FakeLLM:
    """Plays back scripted replies and records every request it receives."""

    model = "fake-model"

    def __init__(self, replies: list[LLMReply] | None = None) -> None:
        self.replies = list(replies or [])
        self.requests: list[dict[str, Any]] = []

    def complete(self, messages, tools, allow_tools=True) -> LLMReply:
        self.requests.append(
            {"messages": [dict(m) for m in messages], "tools": tools, "allow_tools": allow_tools}
        )
        if not self.replies:
            return LLMReply(content="(no more scripted replies)")
        return self.replies.pop(0)


def tool_call(name: str, arguments: str = "{}", call_id: str = "call_1") -> LLMToolCall:
    return LLMToolCall(id=call_id, name=name, arguments=arguments)


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


class FakeEmailSender:
    """Captures outgoing emails so tests can read the OTP."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        self.sent.append({"to": to, "subject": subject, "body": body, "html": html or ""})

    def last_code(self, to: str | None = None) -> str:
        """The code from the most recent email that carries one (welcome/notice emails have none)."""
        for mail in reversed(self.sent):
            if to is None or mail["to"] == to:
                match = re.search(r"^\s{4}(\d{6})$", mail["body"], re.MULTILINE)
                if match is not None:
                    return match.group(1)
        raise AssertionError("no email with a code was sent")

    def subjects(self, to: str | None = None) -> list[str]:
        return [m["subject"] for m in self.sent if to is None or m["to"] == to]


@pytest.fixture
def outbox() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def conversations() -> InMemoryConversationStore:
    """A fresh conversation memory for each test."""
    return InMemoryConversationStore(ttl_seconds=3600, max_messages=20, max_conversations=100)


@pytest.fixture
def anon_client(
    db: Session, fake_llm: FakeLLM, outbox: FakeEmailSender, conversations: InMemoryConversationStore
) -> Iterator[TestClient]:
    """A client with no credentials."""
    app = create_app()
    app.dependency_overrides[get_conversation_store] = lambda: conversations
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_project_service] = lambda: ProjectService(db, today=lambda: TODAY)
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    app.dependency_overrides[get_email_sender] = lambda: outbox
    with TestClient(app) as c:
        yield c


USER = {"email": "aline@example.com", "full_name": "Aline Uwase", "password": "Secret123"}


def register_and_verify(c: TestClient, outbox: FakeEmailSender, user: dict[str, str] = USER) -> None:
    assert c.post("/api/v1/auth/register", json=user).status_code == 201
    res = c.post(
        "/api/v1/auth/verify-email", json={"email": user["email"], "code": outbox.last_code(user["email"])}
    )
    assert res.status_code == 200


def login(c: TestClient, email: str = USER["email"], password: str = USER["password"]) -> dict[str, Any]:
    res = c.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers={"Authorization": ""}
    )
    assert res.status_code == 200, res.text
    tokens: dict[str, Any] = res.json()
    return tokens


ADMIN = {"email": "admin@example.com", "full_name": "Admin", "password": "Admin1234"}


@pytest.fixture
def admin_headers(db: Session, anon_client: TestClient) -> dict[str, str]:
    """Creates an admin directly in the database and returns its Authorization header."""
    from src.core.security import hash_password
    from src.user.models import User, UserRole

    db.add(
        User(
            email=ADMIN["email"],
            full_name=ADMIN["full_name"],
            hashed_password=hash_password(ADMIN["password"]),
            role=UserRole.ADMIN,
            is_verified=True,
        )
    )
    db.commit()
    creds = {"email": ADMIN["email"], "password": ADMIN["password"]}
    token = anon_client.post("/api/v1/auth/login", json=creds).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(anon_client: TestClient, outbox: FakeEmailSender) -> TestClient:
    """A client signed in as a verified user."""
    register_and_verify(anon_client, outbox)
    anon_client.headers["Authorization"] = f"Bearer {login(anon_client)['access_token']}"
    return anon_client


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    """Three projects owned by the signed-in user (no owner sent: it defaults to them)."""
    for payload in [
        {
            "name": "Mobile Money App",
            "status": "in_progress",
            "priority": "high",
            "progress": 60,
            "deadline": "2026-11-30",
        },
        {
            "name": "Website Redesign",
            "status": "planned",
            "priority": "medium",
            "deadline": "2026-12-28",
            "description": "New marketing website",
        },
        {
            "name": "Data Warehouse",
            "status": "completed",
            "priority": "low",
            "progress": 100,
            "deadline": "2026-10-01",
        },
    ]:
        assert client.post("/api/v1/projects", json=payload).status_code == 201
    return client
