"""SPIDY's own sentences follow the request's language (tracker W64). The
model's replies follow it through the prompt (ADR 0037); these are the ones
the server writes: the fixed replies and the approval summaries of chat
proposals. Synthetic data only; the Arabic is a draft (W53)."""

import pytest
from httpx import AsyncClient

from app.agent import arabic
from app.main import app
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm, _post_signed
from tests.test_personal import _setup, personal_product  # noqa: F401 - the fixture is autouse here too

MESSAGE = "/api/v1/agent/message"


class FailingLLM:
    async def complete(self, **_):
        raise RuntimeError("the model is down (test)")


async def _say(client, who, text: str):
    token, key, device_id = who
    r = await _post_signed(client, MESSAGE, key, device_id, token, {"text": text, "new_conversation": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_language_follows_arabic_letters() -> None:
    assert arabic.language_of("جدّد جواز آدم") == "ar"
    assert arabic.language_of("Renew Adam's جواز") == "ar"  # mixed: Arabic, as the Guardian decides
    assert arabic.language_of("Renew Adam's passport") == "en"
    assert arabic.language_of("") == "en"
    assert arabic._count(1, "تذكير واحد", "تذكيران", "تذكيرات", "تذكيرًا") == "تذكير واحد"
    assert arabic._count(2, "تذكير واحد", "تذكيران", "تذكيرات", "تذكيرًا") == "تذكيران"
    assert arabic._count(5, "تذكير واحد", "تذكيران", "تذكيرات", "تذكيرًا") == "5 تذكيرات"
    assert arabic._count(12, "تذكير واحد", "تذكيران", "تذكيرات", "تذكيرًا") == "12 تذكيرًا"


async def test_fixed_replies_follow_the_request(client: AsyncClient) -> None:
    who = await _setup(client, "ar1@example.com")
    app.dependency_overrides[get_llm_provider] = lambda: FailingLLM()
    assert (await _say(client, who, "متى تنتهي تأشيرتي؟"))["reply"] == arabic.FIXED["model_error"][1]
    assert (await _say(client, who, "When does my visa expire?"))["reply"] == arabic.FIXED["model_error"][0]

    _override_llm([LLMResponse(text=None, tool_calls=[])])
    assert (await _say(client, who, "مرحبا"))["reply"] == arabic.FIXED["no_response"][1]


@pytest.mark.parametrize("text, call, expect", [
    ("أضف حليب وخبز إلى قائمة التسوق",
     ToolCall(call_id="s", name="shopping_add", args={"items": ["حليب", "خبز"]}),
     ["هل أضيف حليب، خبز إلى قائمة", "المشتركة؟ يراها كل أفراد العائلة."]),
    ("ذكّر لينا بدفع رسوم المدرسة يوم 2027-01-10",
     ToolCall(call_id="t", name="task_create", args={"title": "School fees", "member": "Lina", "kind": "bill",
                                                     "due": "2027-01-10"}),
     ["هل أضيف الفاتورة «School fees» لـLina، موعدها 2027-01-10؟"]),
    ("جهّز حزمة تجديد لي",
     ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": "me"}),
     ["جهّزت حزمة تجديد لـOmar Haddad:", "وملف تقويم", "لا يُرسَل أي شيء ولا يُدفع"]),
])
async def test_a_proposal_asked_in_arabic_is_summarised_in_arabic(client: AsyncClient, text, call, expect) -> None:
    who = await _setup(client, f"ar-{call.name}@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[call])])
    body = await _say(client, who, text)
    action = body["pending_action"]
    assert action is not None and action["tool_id"] == call.name
    for part in expect:
        assert part in body["reply"], body["reply"]
        assert part in action["spoken_summary"]  # the approval card shows the same sentence

    # The same proposal asked in English keeps the English sentence.
    _override_llm([LLMResponse(text=None, tool_calls=[call])])
    english = await _say(client, who, "Please do it")
    assert "؟" not in english["reply"] and english["reply"] != body["reply"]
    if call.name != "shopping_add":  # shopping item names are the user's own words
        assert arabic.language_of(english["reply"]) == "en"
