"""Tool registry tests: the safety layer between the LLM and the database."""

import ast
import json
import pathlib
from datetime import date

import pytest

from src.ai.prompts import build_system_prompt
from src.ai.tools import PROJECT_TOOLS, Tool, ToolRegistry
from src.project.schemas import ProjectCreate


def run(service, name, args=None):
    raw = args if isinstance(args, str) else json.dumps(args or {})
    return PROJECT_TOOLS.execute(name, raw, service)


def test_definitions_are_clean_and_self_contained():
    defs = PROJECT_TOOLS.definitions()
    names = {d["function"]["name"] for d in defs}
    assert names == {
        "create_project",
        "list_projects",
        "get_project",
        "update_project",
        "search_projects",
        "project_statistics",
    }
    assert "delete_project" not in names  # deliberately not exposed to the AI
    text = json.dumps(defs)
    assert "$ref" not in text and "$defs" not in text and "anyOf" not in text

    create = next(d for d in defs if d["function"]["name"] == "create_project")["function"]["parameters"]
    assert set(create["required"]) == {"name", "owner"}
    assert create["properties"]["status"]["enum"] == [
        "planned",
        "in_progress",
        "on_hold",
        "completed",
        "cancelled",
    ]


def test_create_and_read(service):
    r = run(
        service, "create_project", {"name": "Mobile Money App", "owner": "Aline", "deadline": "2026-11-30"}
    )
    assert r.ok and r.result["name"] == "Mobile Money App"

    r = run(service, "get_project", {"name": "MOBILE money app"})
    assert r.ok and r.result["owner"] == "Aline" and r.result["is_overdue"] is True


def test_update_by_name(service):
    service.create(ProjectCreate(name="Website", owner="Eric"))
    r = run(service, "update_project", {"project_name": "website", "status": "in_progress", "progress": 30})
    assert r.ok
    assert r.result["status"] == "in_progress" and r.result["progress"] == 30
    assert r.result["owner"] == "Eric"  # untouched


def test_search_and_list(service):
    service.create(ProjectCreate(name="Alpha", owner="Aline", description="payments"))
    service.create(ProjectCreate(name="Beta", owner="Eric"))
    assert run(service, "search_projects", {"query": "pay"}).result["total"] == 1
    assert run(service, "list_projects", {"owner": "Eric"}).result["items"][0]["name"] == "Beta"
    assert run(service, "list_projects").result["total"] == 2


def test_statistics(service):
    service.create(ProjectCreate(name="Late", owner="A", deadline=date(2026, 1, 1)))
    r = run(service, "project_statistics")
    assert r.ok and r.result["overdue_count"] == 1


def test_duplicate_name_returns_error_not_exception(service):
    service.create(ProjectCreate(name="Alpha", owner="A"))
    r = run(service, "create_project", {"name": "alpha", "owner": "B"})
    assert not r.ok and "already exists" in r.result["error"]


def test_not_found_returns_error(service):
    r = run(service, "get_project", {"name": "Ghost"})
    assert not r.ok and "No project named" in r.result["error"]


def test_invalid_arguments(service):
    r = run(service, "create_project", {"name": "X"})  # owner missing
    assert not r.ok and r.result["details"][0]["field"] == "owner"

    r = run(service, "create_project", {"name": "X", "owner": "A", "progress": 500})
    assert not r.ok

    r = run(service, "list_projects", {"drop_table": True})  # unknown field
    assert not r.ok


def test_malformed_json(service):
    assert not run(service, "list_projects", "{not json").ok
    assert not run(service, "list_projects", "[1, 2]").ok


def test_unknown_function(service):
    r = run(service, "delete_project", {"name": "Alpha"})
    assert not r.ok and "Unknown function" in r.result["error"]


def test_empty_arguments_string_is_accepted(service):
    assert PROJECT_TOOLS.execute("project_statistics", "", service).ok
    assert PROJECT_TOOLS.execute("project_statistics", None, service).ok


# ---------------------------------------------------------------- no access to user accounts


@pytest.mark.parametrize(
    "name", ["delete_user", "create_user", "update_user", "reset_password", "verify_otp", "delete_project"]
)
def test_registry_refuses_user_and_delete_tools(name):
    with pytest.raises(ValueError, match="not allowed"):
        ToolRegistry([Tool(name, "x", ProjectCreate, lambda svc, args: None)])


@pytest.mark.parametrize("name", ["create_user", "update_user", "delete_user", "register", "reset_password"])
def test_ai_cannot_call_user_functions(service, name):
    r = run(service, name, {"email": "a@example.com"})
    assert not r.ok and "Unknown function" in r.result["error"]


def test_tool_schemas_do_not_mention_users_or_credentials():
    text = json.dumps(PROJECT_TOOLS.definitions()).lower()
    for word in ("password", "email", "token", "otp", "user_id"):
        assert word not in text


def test_ai_code_never_imports_user_or_auth_modules():
    forbidden = ("src.user", "src.core.security")
    for path in pathlib.Path("src/ai").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom | ast.Import):
                modules = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                for module in modules:
                    assert not any((module or "").startswith(f) for f in forbidden), (
                        f"{path} imports {module}"
                    )


def test_system_prompt_forbids_account_changes():
    prompt = build_system_prompt(__import__("datetime").date(2026, 12, 19))
    assert "no access to user accounts" in prompt


def test_system_prompt_answers_in_the_users_language():
    prompt = build_system_prompt(date(2026, 12, 19))
    assert "same language the user wrote" in prompt
    assert "Kinyarwanda" in prompt
    assert "Never translate project names" in prompt


def test_optional_arguments_accept_null():
    """Models often send null for an unused filter; the schema and the validation must allow it."""
    defs = {d["function"]["name"]: d["function"]["parameters"] for d in PROJECT_TOOLS.definitions()}
    owner = defs["list_projects"]["properties"]["owner"]
    status = defs["list_projects"]["properties"]["status"]
    assert owner["type"] == ["string", "null"]
    assert None in status["enum"]
    assert defs["create_project"]["properties"]["name"]["type"] == "string"  # required stays non-null


def test_null_filters_are_accepted(service):
    service.create(ProjectCreate(name="Alpha", owner="Aline"))
    r = run(service, "list_projects", {"owner": None, "status": None})
    assert r.ok and r.result["total"] == 1


def test_system_prompt_is_friendly_and_professional():
    prompt = build_system_prompt(date(2026, 12, 19))
    assert "friendly, professional" in prompt
    assert "never blame the user" in prompt
