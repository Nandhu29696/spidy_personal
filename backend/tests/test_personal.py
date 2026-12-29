"""SPIDY Personal edition (SPIDY_PRODUCT=personal): household seed, family
plans with the sponsor link, 'me' lookup, and the approval-gated pack."""

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm, _post_signed, _signup_login_and_register_device


@pytest.fixture(autouse=True)
def personal_product(monkeypatch):
    monkeypatch.setenv("SPIDY_PRODUCT", "personal")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _setup(client: AsyncClient, email: str):
    token, key, device_id = await _signup_login_and_register_device(client, email)
    seed = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    assert seed.status_code == 200, seed.text
    return token, key, device_id


async def test_household_overview_and_sponsor_link(client: AsyncClient) -> None:
    token, _, _ = await _setup(client, "home1@example.com")
    body = (await client.get("/api/v1/compliance/overview", headers={"Authorization": f"Bearer {token}"})).json()
    assert body["product"] == "personal"
    people = {p["name"]: p for p in body["members"]}
    assert set(people) == {"Omar Haddad", "Lina Haddad", "Adam Haddad"}
    omar = people["Omar Haddad"]
    assert [s["doc_type"] for s in omar["steps"]] == ["health_insurance", "residence_visa", "emirates_id"]
    adam_visa = next(s for s in people["Adam Haddad"]["steps"] if s["doc_type"] == "residence_visa")
    assert adam_visa["blocked_by"] == "sponsor:Omar" and adam_visa["after"] == ["passport", "sponsor:Omar"]
    assert people["Lina Haddad"]["steps"] == []  # the calm part of the demo: nothing of Lina's is due
    assert people["Adam Haddad"]["severity"] == "expired"
    assert people["Lina Haddad"]["sponsor_id"] == omar["id"]

    briefing = (await client.get("/api/v1/compliance/briefing", headers={"Authorization": f"Bearer {token}"})).json()
    assert "Adam Haddad's passport expired 3 days ago" in briefing["sentence"]


async def test_pack_for_me_has_no_message_and_needs_approval(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "home2@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": "me"})])])
    r = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "Sort out my renewals"})
    assert r.status_code == 200, r.text
    action = r.json()["pending_action"]
    assert action["args"]["member"] == "Omar Haddad"
    assert action["args"]["draft_message"] is None
    assert "draft message" not in action["spoken_summary"]
    ok = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key, device_id, token,
                            {"payload_hash": action["payload_hash"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["action"]["status"] == "executed"


async def test_pack_for_dependant_mentions_sponsor_first(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "home3@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": "Adam"})])])
    r = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "Sort out Adam's visa"})
    draft = r.json()["pending_action"]["args"]["draft_message"]
    # Adam is 11: the message goes to a parent, not to him (29 Dec 2026).
    assert draft["to"] == "Lina Haddad" and draft["text"].startswith("Hi Lina, ")
    assert "Adam's current documents" in draft["text"] and "your" not in draft["text"]
    # Only the visa, then the Emirates ID, wait (as Home shows); the passport starts now (29 Dec 2026).
    assert "Adam's passport renewal can start now." in draft["text"]
    assert "Adam's residence visa comes after Adam's passport and Omar's residence visa." in draft["text"]
    assert "Adam's Emirates ID comes after Adam's residence visa." in draft["text"]


async def test_personal_document_types_accepted(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "home4@example.com")
    r = await _post_signed(client, "/api/v1/compliance/documents", key, device_id, token,
                           {"member_name": "Omar Haddad", "doc_type": "driving_licence", "expiry_date": "2027-06-01"})
    assert r.status_code == 200, r.text


async def test_unknown_name_with_family_surname_is_not_found(client: AsyncClient) -> None:
    # Live eval run 1 (10 Dec 2026): "Zed Haddad" matched every Haddad through the
    # surname, so SPIDY asked "which Zed?" instead of saying Zed isn't in the family.
    token, key, device_id = await _setup(client, "home5@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": "Zed Haddad"})]),
        LLMResponse(text="Zed isn't in your family.", tool_calls=[]),
    ])
    r = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "Pack for Zed Haddad"})
    assert r.json()["pending_action"] is None
    error = fake.calls[1][-1].tool_response
    assert error["error"] == "member_not_found" and error["candidates"] == []


def test_a_name_in_arabic_letters_is_the_same_person() -> None:
    from app.compliance.names import same_in_other_script as same

    pairs = {"آدم": "Adam", "ادم": "Adam", "عمر": "Omar", "لينا": "Lina", "حداد": "Haddad", "فاطمة": "Fatimah", "محمد": "Mohammed",
             "علي": "Ali", "مريم": "Mariam", "خالد": "Khalid", "يوسف": "Yousef", "نور": "Noor", "سارة": "Sara", "شيماء": "Shaima"}
    for arabic, latin in pairs.items():
        assert same(arabic, f"{latin} Haddad"), latin
        assert same(latin, f"{arabic} حداد"), latin
        others = [n for n in ("Adam", "Omar", "Lina") if n != latin]
        assert not any(same(arabic, n) for n in others), latin
    assert not same("عمر", "Amira") and not same("Adam", "Adam Haddad")


async def test_renewals_asked_for_in_arabic_letters_find_the_person(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "home9@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": "آدم"})])])
    r = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "جهّز تجديدات آدم"})
    assert r.json()["pending_action"]["args"]["member"] == "Adam Haddad"
