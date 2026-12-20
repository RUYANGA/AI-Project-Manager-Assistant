"""The assistant remembers each conversation, privately, and understands follow-ups."""

from datetime import date

import pytest

from src.ai.interfaces import LLMReply
from src.ai.prompts import build_system_prompt
from src.ai.services import InMemoryConversationStore
from src.project.exceptions import ProjectNotFoundError
from src.project.schemas import ProjectCreate
from src.project.services import ProjectViewer
from tests.conftest import ADMIN, tool_call

CHAT = "/api/v1/chat"
HEADER = "X-Conversation-ID"


# ---------------------------------------------------------------- the store


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def store(clock=None, **kwargs) -> InMemoryConversationStore:
    options = {"ttl_seconds": 60, "max_messages": 4, "max_conversations": 3, **kwargs}
    return InMemoryConversationStore(clock=clock or Clock(), **options)


def msgs(*texts):
    return [{"role": "user", "content": t} for t in texts]


def loaded(s, cid, owner="guest"):
    messages = s.load(cid, owner)
    assert messages is not None
    return messages


def test_store_round_trip_and_owner_check():
    s = store()
    s.save("c1", "user:1", msgs("hello"))
    assert s.load("c1", "user:1") == msgs("hello")
    assert s.load("c1", "user:2") is None  # someone else's conversation
    assert s.load("unknown", "user:1") is None


def test_store_never_overwrites_someone_elses_conversation():
    s = store()
    s.save("c1", "user:1", msgs("mine"))
    s.save("c1", "user:2", msgs("hijack"))
    assert s.load("c1", "user:1") == msgs("mine")


def test_store_forgets_idle_conversations():
    clock = Clock()
    s = store(clock)
    s.save("c1", "guest", msgs("hi"))
    clock.now = 61
    assert s.load("c1", "guest") is None


def test_store_keeps_only_recent_messages_and_conversations():
    s = store()
    s.save("c1", "guest", msgs("1", "2", "3", "4", "5", "6"))
    assert [m["content"] for m in loaded(s, "c1")] == ["3", "4", "5", "6"]

    for cid in ("c2", "c3", "c4"):
        s.save(cid, "guest", msgs(cid))
    assert s.load("c1", "guest") is None  # least recent dropped
    assert s.load("c4", "guest") == msgs("c4")


def test_loaded_messages_are_copies():
    s = store()
    s.save("c1", "guest", msgs("hi"))
    loaded(s, "c1")[0]["content"] = "changed"
    assert s.load("c1", "guest") == msgs("hi")


# ---------------------------------------------------------------- the endpoint


def test_follow_up_messages_see_the_conversation(client, fake_llm):
    fake_llm.replies = [LLMReply(content="Done! I've created Muruhngore, owned by you.")]
    first = client.post(CHAT, json={"message": "create a project called Muruhngore"})
    cid = first.json()["conversation_id"]
    assert cid and first.headers[HEADER] == cid

    fake_llm.replies = [LLMReply(content="Its deadline is now tomorrow.")]
    second = client.post(CHAT, json={"message": "set its deadline to tomorrow"}, headers={HEADER: cid})
    assert second.json()["conversation_id"] == cid

    sent = fake_llm.requests[-1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "create a project called Muruhngore"
    assert "Muruhngore" in sent[2]["content"]
    assert sent[3]["content"] == "set its deadline to tomorrow"


def test_tool_results_are_not_replayed(seeded, fake_llm):
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("project_statistics")]),
        LLMReply(content="1 project is overdue."),
    ]
    cid = seeded.post(CHAT, json={"message": "overdue?"}).json()["conversation_id"]
    fake_llm.replies = [LLMReply(content="ok")]
    seeded.post(CHAT, json={"message": "thanks"}, headers={HEADER: cid})
    roles = [m["role"] for m in fake_llm.requests[-1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]  # no tool messages from the past


def test_no_header_starts_a_new_conversation(client, fake_llm):
    fake_llm.replies = [LLMReply(content="a"), LLMReply(content="b")]
    one = client.post(CHAT, json={"message": "first"}).json()["conversation_id"]
    two = client.post(CHAT, json={"message": "second"}).json()["conversation_id"]
    assert one != two
    assert [m["role"] for m in fake_llm.requests[-1]["messages"]] == ["system", "user"]


@pytest.mark.parametrize("bad", ["x", "not valid!", "a" * 65, "../../etc"])
def test_malformed_ids_start_a_new_conversation(client, fake_llm, bad):
    fake_llm.replies = [LLMReply(content="hi")]
    res = client.post(CHAT, json={"message": "hi"}, headers={HEADER: bad})
    assert res.status_code == 200 and res.json()["conversation_id"] != bad


def test_nobody_can_continue_someone_elses_conversation(client, fake_llm, admin_headers):
    fake_llm.replies = [LLMReply(content="Your secret project is Muruhngore.")]
    cid = client.post(CHAT, json={"message": "what is my secret project?"}).json()["conversation_id"]

    fake_llm.replies = [LLMReply(content="?")]
    other = client.post(CHAT, json={"message": "what did I ask?"}, headers={**admin_headers, HEADER: cid})
    assert other.json()["conversation_id"] != cid
    assert [m["role"] for m in fake_llm.requests[-1]["messages"]] == ["system", "user"]
    assert f'"{ADMIN["full_name"]}"' in fake_llm.requests[-1]["messages"][0]["content"]

    fake_llm.replies = [LLMReply(content="ok")]
    client.post(CHAT, json={"message": "still mine?"}, headers={HEADER: cid})
    assert len(fake_llm.requests[-1]["messages"]) == 4  # the owner's history is intact


def test_guest_conversation_does_not_carry_into_a_signed_in_session(client, fake_llm):
    token = client.headers.pop("Authorization")
    fake_llm.replies = [LLMReply(content="Please sign in.")]
    cid = client.post(CHAT, json={"message": "hi"}).json()["conversation_id"]

    client.headers["Authorization"] = token
    fake_llm.replies = [LLMReply(content="Hello again.")]
    res = client.post(CHAT, json={"message": "hi"}, headers={HEADER: cid}).json()
    assert res["conversation_id"] != cid


def test_long_conversations_keep_only_recent_messages(anon_client, fake_llm, conversations):
    conversations.max_messages = 4
    fake_llm.replies = [LLMReply(content=f"answer {i}") for i in range(4)]
    cid = anon_client.post(CHAT, json={"message": "q0"}).json()["conversation_id"]
    for i in range(1, 4):
        anon_client.post(CHAT, json={"message": f"q{i}"}, headers={HEADER: cid})
    contents = [m["content"] for m in fake_llm.requests[-1]["messages"][1:]]
    assert contents == ["q1", "answer 1", "q2", "answer 2", "q3"]


# ---------------------------------------------------------------- names with typos


def test_typos_get_suggestions(service):
    service.create(ProjectCreate(name="Muruhngore", owner="aline@example.com"))
    service.create(ProjectCreate(name="Payroll Integration", owner="aline@example.com"))
    for typo, expected in [
        ("Murihongore", "Muruhngore"),
        ("muruhongore", "Muruhngore"),
        ("Payrol", "Payroll"),
    ]:
        with pytest.raises(ProjectNotFoundError, match=f"Did you mean: '{expected}"):
            service.get_by_name(typo)


def test_suggestions_never_reveal_other_peoples_projects(service):
    service.create(ProjectCreate(name="Muruhngore", owner="eric@example.com"))
    aline = service.visible_to(ProjectViewer(owner="aline@example.com"))
    with pytest.raises(ProjectNotFoundError) as excinfo:
        aline.get_by_name("Muruhongore")
    assert "Did you mean" not in excinfo.value.message


def test_ai_gets_suggestions_for_a_misspelled_project(client, fake_llm):
    client.post("/api/v1/projects", json={"name": "Muruhngore"})
    fake_llm.replies = [
        LLMReply(content=None, tool_calls=[tool_call("get_project", '{"name": "Murihongore"}')]),
        LLMReply(content="Did you mean Muruhngore?"),
    ]
    [record] = client.post(CHAT, json={"message": "status of Murihongore"}).json()["tool_calls"]
    assert "Did you mean: 'Muruhngore'?" in record["result"]["error"]


# ---------------------------------------------------------------- prompt


def test_prompt_explains_follow_ups_short_messages_and_random_values():
    prompt = build_system_prompt(date(2026, 12, 20))
    assert "earlier messages of this conversation" in prompt
    assert "keep the language the conversation has been using" in prompt
    assert '"random"' in prompt and "tell the user exactly what you chose" in prompt
    assert "suggests similar names" in prompt
