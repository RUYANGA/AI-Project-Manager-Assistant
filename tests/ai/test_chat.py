"""Agent loop and /chat endpoint tests, using a scripted fake LLM (no network)."""

import json

import httpx2 as httpx  # the HTTP library the openai SDK uses
import openai
import pytest

from src.ai.clients import OpenAICompatibleClient
from src.ai.dependencies import get_llm_client
from src.ai.exceptions import LLMProviderError, LLMRateLimitError
from src.ai.interfaces import LLMReply
from src.project.services import ProjectService
from tests.conftest import USER, FakeLLM, tool_call

CHAT = "/api/v1/chat"


def test_answer_without_tools(client, fake_llm):
    fake_llm.replies = [LLMReply(content="Hello! Ask me about your projects.")]
    res = client.post(CHAT, json={"message": "hi"})
    assert res.status_code == 200
    body = res.json()
    assert body["answer"] == "Hello! Ask me about your projects."
    assert body["tool_calls"] == []
    assert body["model"] == "fake-model"


def test_tool_call_loop_uses_real_data(seeded, fake_llm):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("project_statistics")]),
        LLMReply(content="1 project is overdue: Mobile Money App."),
    ]
    body = seeded.post(CHAT, json={"message": "Which projects are overdue?"}).json()

    assert body["answer"] == "1 project is overdue: Mobile Money App."
    [record] = body["tool_calls"]
    assert record["name"] == "project_statistics" and record["ok"] is True
    assert record["result"]["overdue"][0]["name"] == "Mobile Money App"

    # The second LLM request must contain the real tool result.
    second = fake_llm.requests[1]["messages"]
    assert second[0]["role"] == "system" and "2026-12-19" in second[0]["content"]
    assert (
        second[-2]["role"] == "assistant"
        and second[-2]["tool_calls"][0]["function"]["name"] == "project_statistics"
    )
    tool_msg = second[-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "call_1"
    assert json.loads(tool_msg["content"])["overdue_count"] == 1


def test_ai_creates_project_owned_by_the_signed_in_user(client, fake_llm):
    args = json.dumps({"name": "Payroll", "deadline": "2027-02-01"})
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("create_project", args)]),
        LLMReply(content="Done! I've created Payroll, owned by you."),
    ]
    body = client.post(CHAT, json={"message": "Create Payroll due 2027-02-01"}).json()

    [record] = body["tool_calls"]
    assert record["ok"] is True and record["result"]["owner"] == USER["email"]
    projects = client.get("/api/v1/projects", params={"owner": USER["email"]}).json()
    assert projects["total"] == 1 and projects["items"][0]["name"] == "Payroll"

    system = fake_llm.requests[0]["messages"][0]["content"]
    assert f'signed in as "{USER["full_name"]}"' in system


def test_guest_is_asked_to_sign_in_before_creating(anon_client, fake_llm, db):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("create_project", json.dumps({"name": "Payroll"}))]),
        LLMReply(content="Please sign in first, then I'll gladly create it."),
    ]
    res = anon_client.post(CHAT, json={"message": "Create a project called Payroll"})
    assert res.status_code == 200

    [record] = res.json()["tool_calls"]
    assert record["ok"] is False and record["result"]["code"] == "sign_in_required"
    assert ProjectService(db).list().total == 0

    first = fake_llm.requests[0]["messages"][0]["content"]
    assert "NOT signed in" in first and "Guests cannot see" in first
    tool_msg = json.loads(fake_llm.requests[1]["messages"][-1]["content"])
    assert tool_msg["code"] == "sign_in_required"


def test_guest_cannot_read_projects_through_the_assistant(seeded, anon_client, fake_llm):
    anon_client.headers.pop("Authorization")  # the same app, now without a login
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("list_projects")]),
        LLMReply(content="Please sign in to see your projects."),
    ]
    [record] = anon_client.post(CHAT, json={"message": "List all projects"}).json()["tool_calls"]
    assert record["ok"] is False and record["result"]["code"] == "sign_in_required"
    assert "items" not in record["result"]


def test_invalid_token_is_rejected_not_treated_as_guest(anon_client, fake_llm):
    fake_llm.replies = [LLMReply(content="should not be reached")]
    res = anon_client.post(CHAT, json={"message": "hi"}, headers={"Authorization": "Bearer not-a-token"})
    assert res.status_code == 401
    assert fake_llm.requests == []


def test_parallel_tool_calls(seeded, fake_llm):
    fake_llm.replies = [
        LLMReply(
            content=None,
            tool_calls=[
                tool_call("get_project", json.dumps({"name": "Website Redesign"}), "a"),
                tool_call("get_project", json.dumps({"name": "Data Warehouse"}), "b"),
            ],
        ),
        LLMReply(content="Both found."),
    ]
    body = seeded.post(CHAT, json={"message": "Compare them"}).json()
    assert [r["arguments"]["name"] for r in body["tool_calls"]] == ["Website Redesign", "Data Warehouse"]
    tool_ids = [m["tool_call_id"] for m in fake_llm.requests[1]["messages"] if m["role"] == "tool"]
    assert tool_ids == ["a", "b"]


def test_tool_error_is_given_back_to_llm(client, fake_llm):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("get_project", json.dumps({"name": "Ghost"}))]),
        LLMReply(content="I couldn't find a project called Ghost."),
    ]
    body = client.post(CHAT, json={"message": "Show Ghost"}).json()
    assert body["tool_calls"][0]["ok"] is False
    assert "error" in json.loads(fake_llm.requests[1]["messages"][-1]["content"])


def test_only_message_is_sent(client, fake_llm):
    fake_llm.replies = [LLMReply(content="ok")]
    client.post(CHAT, json={"message": "Tell me about Payroll"})
    messages = fake_llm.requests[0]["messages"]
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == "Tell me about Payroll"


def test_history_field_is_rejected(client):
    res = client.post(CHAT, json={"message": "hi", "history": [{"role": "user", "content": "x"}]})
    assert res.status_code == 422


def test_iteration_limit_forces_final_answer(client, fake_llm):
    # An LLM that keeps calling tools forever.
    fake_llm.replies = [LLMReply(content=None, tool_calls=[tool_call("list_projects")]) for _ in range(5)]
    fake_llm.replies.append(LLMReply(content="Here is what I found."))
    body = client.post(CHAT, json={"message": "loop"}).json()
    assert body["answer"] == "Here is what I found."
    assert fake_llm.requests[-1]["allow_tools"] is False
    assert len(fake_llm.requests) == 6  # default AGENT_MAX_ITERATIONS


def test_chat_without_api_key_returns_503(client):
    client.app.dependency_overrides.pop(get_llm_client)
    res = client.post(CHAT, json={"message": "hi"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "llm_not_configured"


def test_raw_line_breaks_in_message_are_accepted(client, fake_llm):
    fake_llm.replies = [LLMReply(content="ok")]
    raw = '{"message": "line one\nline two\twith tab"}'
    res = client.post(CHAT, content=raw.encode(), headers={"Content-Type": "application/json"})
    assert res.status_code == 200
    assert fake_llm.requests[0]["messages"][-1]["content"] == "line one\nline two\twith tab"


def test_chat_validation(client):
    assert client.post(CHAT, json={"message": ""}).status_code == 422


def test_fake_is_isolated():
    assert FakeLLM().complete([], []).content


def test_chat_works_without_login(anon_client, fake_llm):
    fake_llm.replies = [LLMReply(content="Hello!")]
    res = anon_client.post(CHAT, json={"message": "hi"})
    assert res.status_code == 200 and res.json()["answer"] == "Hello!"


# ---------------------------------------------------------------- provider errors

_REQ = httpx.Request("POST", "https://example.test/chat/completions")


def _status_error(cls, status, body):
    return cls("boom", response=httpx.Response(status, request=_REQ, json=body), body=body)


class _Completions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _client_with(outcomes):
    client = OpenAICompatibleClient(api_key="k", base_url="https://example.test", model="m", max_retries=0)
    completions = _Completions(outcomes)
    client._client = type("C", (), {"chat": type("Ch", (), {"completions": completions})()})()
    return client, completions


def _ok_response(text="hi"):
    msg = type("M", (), {"content": text, "tool_calls": None})()
    return type("R", (), {"choices": [type("Choice", (), {"message": msg})()]})()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (openai.APIConnectionError(request=_REQ), "network problem"),
        (openai.APITimeoutError(request=_REQ), "too long"),
        (_status_error(openai.AuthenticationError, 401, {"error": {"message": "bad key"}}), "GROQ_API_KEY"),
        (_status_error(openai.NotFoundError, 404, {"error": {"message": "no model"}}), "LLM_MODEL"),
    ],
)
def test_provider_errors_have_clear_messages(error, expected):
    client, _ = _client_with([error])
    with pytest.raises(LLMProviderError, match=expected):
        client.complete([{"role": "user", "content": "hi"}], [])


def test_invalid_tool_call_is_retried_once():
    bad = _status_error(openai.BadRequestError, 400, {"error": {"code": "tool_use_failed", "message": "x"}})
    client, completions = _client_with([bad, _ok_response("recovered")])
    assert client.complete([{"role": "user", "content": "hi"}], []).content == "recovered"
    assert completions.calls == 2


def test_empty_choices_is_a_clean_error():
    client, _ = _client_with([type("R", (), {"choices": []})()])
    with pytest.raises(LLMProviderError, match="empty answer"):
        client.complete([{"role": "user", "content": "hi"}], [])


def _rate_limit(headers=None, message="Rate limit reached."):
    response = httpx.Response(429, request=_REQ, headers=headers or {}, json={"error": {"message": message}})
    return openai.RateLimitError(message, response=response, body={"error": {"message": message}})


def test_rate_limit_says_when_to_retry_from_header():
    client, _ = _client_with([_rate_limit(headers={"retry-after": "864"})])
    with pytest.raises(LLMRateLimitError) as excinfo:
        client.complete([{"role": "user", "content": "hi"}], [])
    err = excinfo.value
    assert err.status_code == 503 and err.code == "ai_rate_limited"
    assert "in about 14 min (after " in err.message
    assert err.headers == {"Retry-After": "864"}
    assert err.details["retry_after_seconds"] == 864 and "retry_at" in err.details


def test_rate_limit_wait_is_read_from_the_message_when_no_header():
    groq = "Rate limit reached for model on requests per day (RPD). Please try again in 14m24s. Need more?"
    client, _ = _client_with([_rate_limit(message=groq)])
    with pytest.raises(LLMRateLimitError) as excinfo:
        client.complete([{"role": "user", "content": "hi"}], [])
    assert excinfo.value.details["retry_after_seconds"] == 864


def test_rate_limit_without_any_wait_information():
    client, _ = _client_with([_rate_limit()])
    with pytest.raises(LLMRateLimitError, match="in a few minutes") as excinfo:
        client.complete([{"role": "user", "content": "hi"}], [])
    assert excinfo.value.details is None


def test_rate_limit_reaches_the_api_caller(client, fake_llm):
    def limited(*args, **kwargs):
        raise LLMRateLimitError(
            "Please try again in about 14 min.",
            details={"retry_after_seconds": 864, "retry_at": "2026-12-19T20:09:34+00:00"},
            headers={"Retry-After": "864"},
        )

    fake_llm.complete = limited
    res = client.post(CHAT, json={"message": "hi"})
    assert res.status_code == 503
    assert res.headers["Retry-After"] == "864"
    body = res.json()["error"]
    assert body["code"] == "ai_rate_limited"
    assert body["details"]["retry_after_seconds"] == 864
