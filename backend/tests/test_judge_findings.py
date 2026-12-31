"""The judge walk-through of 30 December 2026: each problem it found, reproduced with a scripted model.
Synthetic Haddad family; no network."""

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.agent import arabic
from app.agent.service import sources_of
from app.core.time import utcnow
from app.db.models.compliance import ConversationMessage
from app.db.models.pending_action import PendingAction
from app.providers import tavily
from app.providers.llm import LLMResponse, ToolCall
from app.tools import research
from tests.test_agent import _override_llm, _post_signed
from tests.test_agent_plan import WAITING, _approve, _ask, _pack
from tests.test_compliance import _setup

# A second question in the request: the model writes the answer, not code alone, so its words are what is checked.
WHY = ", and tell me why it goes in that order"
TRIP = "We're going to London from 19 Jan to 29 Jan. Are our documents ready?"


async def _thread(client, auth, conversation_id: str) -> list[dict]:
    found = await client.get(f"/api/v1/me/conversations/{conversation_id}/messages",
                             headers={"Authorization": f"Bearer {auth[0]}"})
    assert found.status_code == 200, found.text
    return found.json()["messages"]


# 1. An approved pack shown as still waiting

async def test_an_approved_pack_is_not_listed_as_waiting_later(client: AsyncClient, db_session) -> None:
    auth = await _setup(client, "jf1@example.com")
    copied = f"Adam's passport has expired.\n\n{WAITING}\n• I've prepared a renewal pack for Omar Haddad."
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Your pack is ready.", tool_calls=[]),
        LLMResponse(text=copied, tool_calls=[]),  # the model copies the old list from the chat
    ])
    first = await _ask(client, auth, "Prepare my renewals first" + WHY)
    assert WAITING in first["reply"]
    assert (await _approve(client, auth, first["pending_action"])).status_code == 200

    second = await _ask(client, auth, TRIP)
    assert second["reply"] == "Adam's passport has expired."  # nothing waits, whatever the model wrote
    shown = " ".join(t.text or "" for t in fake.calls[2])
    assert WAITING not in shown  # and it no longer reads the old list in the chat
    assert "Approvals waiting now: none" in fake.system_prompts[2]


async def test_an_old_stored_waiting_list_is_not_read_back(client: AsyncClient, db_session) -> None:
    """Chats saved before this fix hold the list in their text."""
    auth = await _setup(client, "jf2@example.com")
    fake = _override_llm([LLMResponse(text="Hello.", tool_calls=[]), LLMResponse(text="Fine.", tool_calls=[])])
    first = await _ask(client, auth, "Hi")
    old = f"Ready.\n\n{arabic.fixed('waiting_list', 'ar')}\n• x"
    await db_session.execute(update(ConversationMessage).where(ConversationMessage.role == "model").values(text=old))
    await db_session.commit()
    await _ask(client, auth, "And now?")
    assert "Ready." in [t.text for t in fake.calls[1]]
    assert (await _thread(client, auth, first["conversation_id"]))[1]["text"] == "Ready."


# 3. The card stays "waiting" after Decline

@pytest.mark.parametrize("how, state", [("decline", "cancelled"), ("approve", "executed"), ("expire", "expired")])
async def test_the_chat_gives_each_approvals_real_state(client: AsyncClient, db_session, how: str, state: str) -> None:
    auth = await _setup(client, f"jf3{how}@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Ready.", tool_calls=[])])
    body = await _ask(client, auth, "Prepare my renewals")
    action = body["pending_action"]
    [before] = (await _thread(client, auth, body["conversation_id"]))[1]["approvals"]
    assert (before["id"], before["status"]) == (action["id"], "pending")
    if how == "decline":
        done = await _post_signed(client, f"/api/v1/actions/{action['id']}/cancel", auth[1], auth[2], auth[0], {})
        assert done.status_code == 200, done.text
    elif how == "approve":
        await _approve(client, auth, action)
    else:
        await db_session.execute(update(PendingAction).values(expires_at=utcnow() - timedelta(minutes=1)))
        await db_session.commit()
    message = (await _thread(client, auth, body["conversation_id"]))[1]
    assert [a["status"] for a in message["approvals"]] == [state]
    assert "Waiting for your approval" not in message["text"]


# 2. The renewals named in the text are the ones on the card

async def test_the_text_names_the_packs_renewals_in_their_order(client: AsyncClient) -> None:
    auth = await _setup(client, "jf4@example.com")
    wrong = ("I've prepared Adam's renewals. We start with his passport first, then health insurance, and finally his "
             "residence visa and Emirates ID.")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("Adam", "a")]), LLMResponse(text=wrong, tool_calls=[])])
    body = await _ask(client, auth, "Now prepare Adam's renewals" + WHY)
    titles = [r["title"] for r in body["pending_action"]["args"]["reminders"]]
    assert ["passport" in titles[0], "residence visa" in titles[1], "Emirates ID" in titles[2]] == [True] * 3
    assert "health insurance" not in body["reply"]
    assert "passport, residence visa and Emirates ID" in body["reply"]
    assert body["reply"].startswith("I've prepared Adam's renewals.")
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]  # and the Guardian says it looked
    assert check["agent"] == "guardian" and "health insurance" in [u["text"] for u in check["detail"]["ungrounded"]]


async def test_a_right_order_is_left_as_written(client: AsyncClient) -> None:
    auth = await _setup(client, "jf5@example.com")
    right = "First Adam's passport, then his residence visa, then his Emirates ID."
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("Adam", "a")]), LLMResponse(text=right, tool_calls=[])])
    body = await _ask(client, auth, "Now prepare Adam's renewals" + WHY)
    assert body["reply"].startswith(right)
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["ungrounded"] == []


# 4 and 5. News: only the sources used, and where a fact was checked

async def test_news_keeps_only_the_sources_it_used(client: AsyncClient, monkeypatch) -> None:
    import httpx

    from app.core.config import get_settings

    pages = [{"title": t, "url": f"https://gulfnews.com/{n}", "content": t, "published_date": "2026-12-28"}
             for n, t in enumerate(["French residency rules", "UAE visa for property investors", "Another story"], 1)]
    pages.insert(0, {"title": "Gulf News", "url": "https://gulfnews.com/", "content": "Latest"})  # a front page
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test")
    tavily.reset(), research.reset()
    tavily.set_transport(httpx.MockTransport(lambda r: httpx.Response(200, json={"results": pages})))
    try:
        auth = await _setup(client, "jf6@example.com")
        fake = _override_llm([
            LLMResponse(text=None, tool_calls=[ToolCall(call_id="n", name="news_brief",
                                                        args={"topic": "residence visas"})]),
            LLMResponse(text="2026-12-28: a visa for owners from AED 750,000 (Gulf News).\nUSED: 2", tool_calls=[]),
            LLMResponse(text="One item: a visa for owners from AED 750,000.", tool_calls=[]),
        ])
        body = await _ask(client, auth, "What is the latest UAE news about residence visas?")
    finally:
        tavily.reset(), research.reset()
    assert [s["url"] for s in body["sources"]] == ["https://gulfnews.com/2"]
    told = next(t.tool_response for t in fake.calls[2] if t.role == "tool")
    assert "USED" not in told["answer"] and "only one" in told["note"]
    assert body["reply"].endswith("I found only one report that matches.")
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["where"] == "web"
    assert check["title"] == "Checked 1 fact in the answer: found in the web sources"


# 6. "Approve it on your phone?" on a computer

async def test_the_pack_asks_for_approval_on_this_device(client: AsyncClient) -> None:
    auth = await _setup(client, "jf7@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Ready.", tool_calls=[]),
                   LLMResponse(text=None, tool_calls=[_pack("آدم", "b")]), LLMResponse(text="جاهز.", tool_calls=[])])
    english = (await _ask(client, auth, "Prepare my renewals"))["pending_action"]["spoken_summary"]
    assert english.endswith("Approve it on this device?") and "phone" not in english
    assert "هاتف" not in (await _ask(client, auth, "جهز تجديدات آدم"))["pending_action"]["spoken_summary"]


# 8. The weather credit only when the answer uses the weather

class _Step:
    kind = "tool_result"

    def __init__(self, title: str, *urls: str) -> None:
        self.title, self.detail = title, {"sources": [{"title": u, "url": u} for u in urls]}


@pytest.mark.parametrize("reply, credited", [
    ("Adam's passport has expired, so he can't travel to London yet.", False),
    ("Documents are ready. Expect rain and about 7°C in London.", True),
    ("الطقس في لندن ممطر.", True),
    ("லண்டனில் மழை பெய்யும்.", True),  # a language not checked for weather words keeps the credit
])
def test_weather_is_credited_only_when_used(reply: str, credited: bool) -> None:
    steps = [_Step("weather_forecast: ok", "https://open-meteo.com"), _Step("web_research: ok", "https://www.gov.uk")]
    urls = [s["url"] for s in sources_of(steps, reply)]
    assert urls == ["https://www.gov.uk", *(["https://open-meteo.com"] if credited else [])]


async def test_the_steps_do_not_keep_the_waiting_list_either(client: AsyncClient) -> None:
    auth = await _setup(client, "jf8@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Ready.", tool_calls=[])])
    body = await _ask(client, auth, "Prepare my renewals" + WHY)
    assert [s["title"] for s in body["trace"] if s["kind"] == "replied"] == ["Ready."]


# 9. A 12-second model call: the fast model refused the history and the slow one answered

async def test_the_calls_of_one_round_go_back_together(client: AsyncClient) -> None:
    from app.providers.gemini import _contents

    auth = await _setup(client, "jf9@example.com")
    calls = [ToolCall(call_id="a", name="compliance_overview", args={}, thought_signature="signed"),
             ToolCall(call_id="b", name="renewal_plan", args={"member": "me"})]  # Gemini signs the first only
    fake = _override_llm([LLMResponse(text=None, tool_calls=calls), LLMResponse(text="Fine.", tool_calls=[])])
    await _ask(client, auth, "How are we doing?")
    asked, answered = _contents(fake.calls[1])[-2:]
    assert [p["functionCall"]["name"] for p in asked["parts"]] == ["compliance_overview", "renewal_plan"]
    assert [p["functionResponse"]["name"] for p in answered["parts"]] == ["compliance_overview", "renewal_plan"]
