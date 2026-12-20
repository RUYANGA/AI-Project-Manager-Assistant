"""Administrators can ask the assistant about accounts: read-only, and nobody else can."""

import json

import pytest

from src.ai.interfaces import LLMReply
from src.ai.tools import PROJECT_TOOLS, Tool, ToolRegistry
from src.common.interfaces import UserDirectory
from src.common.schemas import Requester
from src.core.security import hash_password
from src.project.schemas import ProjectCreate
from src.user.models import User, UserRole
from src.user.services.directory_service import UserDirectoryService
from tests.conftest import ADMIN, USER, tool_call

CHAT = "/api/v1/chat"
ADMIN_TOOLS = {"find_users", "get_user", "user_statistics"}
SECRETS = ("hashed_password", "password", "token", "otp", "code")

BOSS = Requester(user_id=1, full_name="Boss", email="boss@example.com", is_admin=True)
MEMBER = Requester(user_id=2, full_name="Member", email="member@example.com")


@pytest.fixture
def directory(db) -> UserDirectoryService:
    for email, name, role, verified in [
        ("boss@example.com", "Boss", UserRole.ADMIN, True),
        ("member@example.com", "Member", UserRole.USER, True),
        ("new@example.com", "New Person", UserRole.USER, False),
    ]:
        db.add(
            User(email=email, full_name=name, hashed_password=hash_password("Secret123"), role=role,
                 is_verified=verified)
        )  # fmt: skip
    db.commit()
    return UserDirectoryService(db)


def run(service, name, args=None, requester=BOSS, directory=None):
    return PROJECT_TOOLS.execute(name, json.dumps(args or {}), service, requester, directory)


def test_directory_implements_the_read_only_contract(directory):
    assert isinstance(directory, UserDirectory)
    for forbidden in ("create", "update", "delete", "save", "add", "unlock", "set"):
        assert not any(forbidden in attr for attr in dir(directory) if not attr.startswith("_")), forbidden


def test_admin_tools_are_only_listed_for_admins():
    member_names = {d["function"]["name"] for d in PROJECT_TOOLS.definitions()}
    admin_names = {d["function"]["name"] for d in PROJECT_TOOLS.definitions(include_admin=True)}
    assert not member_names & ADMIN_TOOLS
    assert admin_names - member_names == ADMIN_TOOLS


def test_admin_tool_schemas_never_mention_secrets():
    text = json.dumps(PROJECT_TOOLS.definitions(include_admin=True)).lower()
    for word in ("password", "token", "otp", "hash"):
        assert word not in text


def test_admin_can_find_and_inspect_accounts(service, directory):
    found = run(service, "find_users", {"is_verified": False}, directory=directory)
    assert found.ok and [u["email"] for u in found.result["items"]] == ["new@example.com"]

    one = run(service, "get_user", {"email": "MEMBER@example.com"}, directory=directory)
    assert one.ok and one.result["full_name"] == "Member" and one.result["role"] == "user"

    stats = run(service, "user_statistics", directory=directory).result
    assert stats["total"] == 3 and stats["by_role"] == {"user": 2, "admin": 1}
    assert stats["unverified"] == 1 and stats["never_signed_in"] == 3


def test_account_answers_never_contain_secrets(service, directory):
    results = [
        run(service, "find_users", directory=directory).result,
        run(service, "get_user", {"email": "member@example.com"}, directory=directory).result,
    ]
    text = json.dumps(results).lower()
    for secret in SECRETS:
        assert f'"{secret}' not in text, secret
    assert "$argon2" not in text and "token_version" not in text


def test_unknown_account_is_a_clear_error(service, directory):
    r = run(service, "get_user", {"email": "ghost@example.com"}, directory=directory)
    assert not r.ok and "No account" in r.result["error"]


@pytest.mark.parametrize("name", sorted(ADMIN_TOOLS))
def test_members_cannot_use_account_tools_even_with_a_directory(service, directory, name):
    args = {"email": "boss@example.com"} if name == "get_user" else {}
    r = run(service, name, args, requester=MEMBER, directory=directory)
    assert not r.ok and r.result["code"] == "admin_only"


@pytest.mark.parametrize("name", sorted(ADMIN_TOOLS))
def test_guests_cannot_use_account_tools(service, directory, name):
    args = {"email": "boss@example.com"} if name == "get_user" else {}
    r = run(service, name, args, requester=None, directory=directory)
    assert not r.ok and r.result["code"] == "sign_in_required"


def test_admin_without_a_directory_gets_nothing(service):
    r = run(service, "user_statistics", directory=None)
    assert not r.ok and r.result["code"] == "admin_only"


@pytest.mark.parametrize(
    ("name", "admin_only"),
    [
        ("find_users", False),  # account tools must be admin-only
        ("update_user_role", True),  # ... and read-only
        ("deactivate_account", True),
        ("set_user_email", True),
    ],
)
def test_registry_refuses_account_tools_that_could_change_anything(name, admin_only):
    with pytest.raises(ValueError, match="not allowed"):
        ToolRegistry([Tool(name, "x", ProjectCreate, lambda ctx, args: None, admin_only=admin_only)])


def test_registry_accepts_read_only_admin_account_tools():
    registry = ToolRegistry(
        [Tool("count_users", "x", ProjectCreate, lambda ctx, args: None, admin_only=True)]
    )
    assert registry.names == ["count_users"]


# ---------------------------------------------------------------- through the /chat endpoint


def test_admin_asks_about_accounts_through_chat(anon_client, fake_llm, admin_headers, outbox):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("user_statistics")]),
        LLMReply(content="There is 1 account: you."),
    ]
    body = anon_client.post(CHAT, json={"message": "How many users?"}, headers=admin_headers).json()
    [record] = body["tool_calls"]
    assert record["ok"] is True and record["result"]["by_role"]["admin"] == 1

    first = fake_llm.requests[0]
    assert {t["function"]["name"] for t in first["tools"]} >= ADMIN_TOOLS
    assert "administrator" in first["messages"][0]["content"]
    assert f'signed in as "{ADMIN["full_name"]}"' in first["messages"][0]["content"]


def test_member_gets_no_account_tools_through_chat(client, fake_llm):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("find_users")]),
        LLMReply(content="Only an administrator can see accounts."),
    ]
    body = client.post(CHAT, json={"message": "List every user"}).json()
    assert body["tool_calls"][0]["result"]["code"] == "admin_only"
    assert not ADMIN_TOOLS & {t["function"]["name"] for t in fake_llm.requests[0]["tools"]}
    assert USER["email"] not in json.dumps(body["tool_calls"][0]["result"])
