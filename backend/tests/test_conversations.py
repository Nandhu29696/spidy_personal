"""Stored conversations: threads, per-thread memory, list, read and delete
(blueprint §12.4 `ai.conversations`, §14.10; tracker W33; ADR 0034).
Synthetic data only; the model is scripted."""

import uuid

from httpx import AsyncClient
from sqlalchemy import func, select

from app.agent.conversations import title_from
from app.db.models.compliance import Conversation, ConversationMessage
from app.household.service import build_export
from app.providers.llm import LLMResponse
from tests.test_account_deletion import _with_passkey
from tests.test_agent import _override_llm
from tests.test_api_contract import assert_problem
from tests.test_household import _owner
from tests.test_household_access import _joined


def _texts(history) -> list[str]:
    return [t.text for t in history if t.text]


async def _say(owner, text: str, **extra) -> dict:
    response = await owner.send("POST", "/api/v1/agent/message", {"text": text, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_titles_are_the_first_message_on_one_line() -> None:
    assert title_from("  When does\nschool end? ") == "When does school end?"
    assert title_from("") == "Chat" and title_from(None) == "Chat"
    assert "4111" not in title_from("Paid 4111 1111 1111 1111 at Carrefour")  # masked, as the turns are
    long = title_from("word " * 40)
    assert len(long) == 60 and long.endswith("…")


async def test_turns_stay_in_their_thread_and_a_new_chat_starts_clean(client: AsyncClient) -> None:
    owner = await _owner(client, "conv1@example.com")
    llm = _override_llm([LLMResponse(text=f"reply {i}", tool_calls=[]) for i in range(1, 5)])

    first = await _say(owner, "When does school end?")
    a = first["conversation_id"]
    assert a
    again = await _say(owner, "And for Adam?")  # names no thread: continues the latest
    assert again["conversation_id"] == a
    assert _texts(llm.calls[1]) == ["When does school end?", "reply 1", "And for Adam?"]

    fresh = await _say(owner, "Add milk to the list", new_conversation=True)
    b = fresh["conversation_id"]
    assert b != a and _texts(llm.calls[2]) == ["Add milk to the list"]  # a new chat remembers nothing
    named = await _say(owner, "One more thing", conversation_id=a)
    assert named["conversation_id"] == a
    assert _texts(llm.calls[3])[:4] == ["When does school end?", "reply 1", "And for Adam?", "reply 2"]

    listed = (await owner.get("/api/v1/me/conversations")).json()
    assert [(c["id"], c["title"], c["messages"]) for c in listed] == [
        (a, "When does school end?", 6), (b, "Add milk to the list", 2)]
    assert all(c["household_id"] == owner.hid and c["channel"] == "app" for c in listed)
    assert all(c["last_message_at"].endswith("+04:00") for c in listed)  # UAE time, like the household routes
    assert (await owner.get(owner.h("/conversations"))).json() == listed

    thread = (await owner.get(f"/api/v1/me/conversations/{a}/messages")).json()
    assert thread["title"] == "When does school end?"
    assert [(m["role"], m["text"]) for m in thread["messages"]] == [
        ("you", "When does school end?"), ("spidy", "reply 1"), ("you", "And for Adam?"), ("spidy", "reply 2"),
        ("you", "One more thing"), ("spidy", "reply 4")]
    assert (await owner.get(owner.h(f"/conversations/{a}/messages"))).json() == thread


async def test_a_thread_is_only_its_owners(client: AsyncClient) -> None:
    owner = await _owner(client, "conv2@example.com")
    other = await _owner(client, "conv3@example.com")
    _override_llm([LLMResponse(text="ok", tool_calls=[]) for _ in range(3)])
    a = (await _say(owner, "Lina's passport"))["conversation_id"]

    assert_problem(await other.get(f"/api/v1/me/conversations/{a}/messages"), 404, "conversation_not_found")
    assert_problem(await other.send("DELETE", f"/api/v1/me/conversations/{a}"), 404, "conversation_not_found")
    refused = await other.send("POST", "/api/v1/agent/message", {"text": "tell me", "conversation_id": a})
    assert_problem(refused, 404, "conversation_not_found")
    assert (await other.get("/api/v1/me/conversations")).json() == []
    # Another household's id, and a thread of another household, answer 404.
    assert (await other.get(owner.h("/conversations"))).status_code == 404
    assert_problem(await other.get(other.h(f"/conversations/{a}/messages")), 404, "conversation_not_found")
    assert_problem(await owner.get(f"/api/v1/me/conversations/{uuid.uuid4()}/messages"), 404, "conversation_not_found")


async def test_chat_history_is_the_owners_not_the_invited_accounts(client: AsyncClient) -> None:
    owner = await _owner(client, "conv4@example.com")
    adult = await _joined(client, owner, await _with_passkey(owner), "conv5@example.com")
    _override_llm([LLMResponse(text="ok", tool_calls=[])])
    a = (await _say(owner, "Plan the weekend"))["conversation_id"]
    assert (await adult.get(adult.h("/conversations"))).status_code == 403
    assert (await adult.get("/api/v1/me/conversations")).json() == []
    assert (await adult.get(f"/api/v1/me/conversations/{a}/messages")).status_code == 404


async def test_deleting_a_thread_removes_its_turns_only(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "conv6@example.com")
    _override_llm([LLMResponse(text="ok", tool_calls=[]) for _ in range(4)])
    a = (await _say(owner, "First chat"))["conversation_id"]
    b = (await _say(owner, "Second chat", new_conversation=True))["conversation_id"]

    deleted = await owner.send("DELETE", owner.h(f"/conversations/{b}"))
    assert deleted.status_code == 204
    assert [c["id"] for c in (await owner.get("/api/v1/me/conversations")).json()] == [a]
    assert_problem(await owner.get(f"/api/v1/me/conversations/{b}/messages"), 404, "conversation_not_found")
    gone = await db_session.scalar(
        select(func.count()).select_from(ConversationMessage).where(ConversationMessage.conversation_id == uuid.UUID(b)))
    assert gone == 0
    # The next turn that names no thread goes to the one left.
    assert (await _say(owner, "Back to it"))["conversation_id"] == a
    unsigned = await owner.client.delete(f"/api/v1/me/conversations/{a}", headers=owner.auth)
    assert unsigned.status_code == 401  # a delete is device-signed, like every other write
    assert (await owner.send("DELETE", f"/api/v1/me/conversations/{a}")).status_code == 204
    assert (await owner.get("/api/v1/me/conversations")).json() == []
    assert (await _say(owner, "Hello again"))["conversation_id"] not in (a, b)


async def test_editing_a_question_forgets_the_thread_from_it_on(client: AsyncClient) -> None:
    owner = await _owner(client, "conv8@example.com")
    llm = _override_llm([LLMResponse(text=f"reply {i}", tool_calls=[]) for i in range(1, 6)])
    a = (await _say(owner, "When does school end?"))["conversation_id"]
    await _say(owner, "And for Adam?", conversation_id=a)
    await _say(owner, "And for Lina?", conversation_id=a)

    # Editing the second question: it and everything after it go.
    rewound = await owner.send("POST", owner.h(f"/conversations/{a}/rewind"), {"user_turn": 1, "text": "And for Omar?"})
    assert rewound.status_code == 200 and rewound.json() == {"id": a, "kept": 2}
    await _say(owner, "And for Omar?", conversation_id=a)
    assert _texts(llm.calls[3]) == ["When does school end?", "reply 1", "And for Omar?"]  # SPIDY forgot the old turns
    thread = (await owner.get(f"/api/v1/me/conversations/{a}/messages")).json()
    assert [m["text"] for m in thread["messages"]] == ["When does school end?", "reply 1", "And for Omar?", "reply 4"]

    # Editing the first question names the thread again.
    first = await owner.send("POST", f"/api/v1/me/conversations/{a}/rewind", {"user_turn": 0, "text": "When is half term?"})
    assert first.json()["kept"] == 0
    assert (await owner.get("/api/v1/me/conversations")).json()[0]["title"] == "When is half term?"
    # Past the end changes nothing; it is device-signed and the owner's only.
    assert (await owner.send("POST", f"/api/v1/me/conversations/{a}/rewind", {"user_turn": 5})).json()["kept"] == 0
    unsigned = await owner.client.post(f"/api/v1/me/conversations/{a}/rewind", json={"user_turn": 0}, headers=owner.auth)
    assert unsigned.status_code == 401
    other = await _owner(client, "conv9@example.com")
    assert_problem(await other.send("POST", f"/api/v1/me/conversations/{a}/rewind", {"user_turn": 0}), 404, "conversation_not_found")


async def test_the_export_holds_the_users_chats(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "conv7@example.com")
    _override_llm([LLMResponse(text="Noted", tool_calls=[])])
    a = (await _say(owner, "Remember the school run"))["conversation_id"]
    user_id = await db_session.scalar(select(Conversation.user_id).where(Conversation.id == uuid.UUID(a)))
    data = await build_export(db_session, user_id)
    [chat] = data["conversations"]
    assert chat["id"] == a and chat["title"] == "Remember the school run"
    assert [(m["role"], m["text"]) for m in chat["messages"]] == [("user", "Remember the school run"), ("model", "Noted")]
