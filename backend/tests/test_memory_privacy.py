"""Memory privacy (ADR 0060): what memory refuses, checked in code on every way in, and the purge of deleted
memories after the 24-hour undo window. Synthetic data; the PostgreSQL row rules are in test_isolation_pg."""

import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.time import utcnow
from app.db.models.household import MemoryEmbedding, MemoryRecord
from app.household.memory_filter import refused_kind
from app.providers.llm import LLMResponse, ToolCall
from app.worker.handlers import memory_purge
from tests.test_agent import _override_llm
from tests.test_household import _owner


@pytest.mark.parametrize("text, kind", [
    ("Adam's Emirates ID is 784-2015-1234567-1", "emirates_id"),
    ("Emirates ID 784201512345671", "emirates_id"),
    ("My IBAN is AE07 0331 2345 6789 0123 456", "iban"),
    ("Lina's passport number is N1234567", "passport_number"),
    ("رقم جواز السفر 12345678", "passport_number"),
    ("The wifi password is sunshine", "secret"),
    ("كلمة المرور هي 1234", "secret"),
    ("Adam is allergic to peanuts", "health"),
    ("Omar takes insulin every morning", "health"),
    ("Visa 4111 1111 1111 1111", "card_number"),
    ("Adam likes football on Saturdays", None),
    ("Renew the passport in March", None),
    ("School bus number 784 leaves at 7", None),
    ("The flat is apartment 1204 in Marina Heights", None),
    ("أفضل القهوة العربية في الصباح", None),
])
def test_what_memory_refuses(text: str, kind: str | None) -> None:
    assert refused_kind(text) == kind


async def _with_memory_on(client: AsyncClient, name: str):
    me = await _owner(client, name)
    assert (await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})).status_code == 200
    return me


async def test_the_app_refuses_an_id_number_and_a_health_detail(client: AsyncClient) -> None:
    me = await _with_memory_on(client, "memfilter1@example.com")
    refused = await me.send("POST", me.h("/memories"), {"content": "Adam's Emirates ID is 784-2015-1234567-1"})
    assert refused.status_code == 422 and refused.json()["code"] == "sensitive_refused"
    assert "Emirates ID" in refused.json()["detail"] and "1234567" not in refused.text  # the value isn't echoed
    kept = await me.send("POST", me.h("/memories"), {"content": "Adam likes football"})
    assert kept.status_code == 201
    edited = await me.send("PATCH", me.h(f"/memories/{kept.json()['id']}"), {"content": "Adam has asthma"})
    assert edited.status_code == 422 and edited.json()["code"] == "sensitive_refused"
    items = (await me.get(me.h("/memories"))).json()["items"]
    assert [i["content"] for i in items] == ["Adam likes football"]


async def test_spidy_cannot_save_a_passport_number_even_if_the_model_tries(client: AsyncClient, db_session) -> None:
    me = await _with_memory_on(client, "memfilter2@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="m", name="memory_save",
                                                    args={"content": "Lina's passport number is N1234567"})]),
        LLMResponse(text="I can't keep passport numbers in memory.", tool_calls=[]),
    ])
    reply = await me.send("POST", "/api/v1/agent/message", {"text": "Remember Lina's passport number N1234567"})
    assert reply.status_code == 200, reply.text
    told = [t.tool_response for t in fake.calls[-1] if t.role == "tool" and t.tool_name == "memory_save"]
    assert told[0]["error"] == "sensitive_refused" and told[0]["kind"] == "passport_number"
    assert (await db_session.scalars(select(MemoryRecord))).all() == []


async def test_the_purge_erases_memories_past_the_undo_window_only(client: AsyncClient, db_session) -> None:
    me = await _with_memory_on(client, "mempurge@example.com")
    made = {}
    for name in ("kept", "old", "recent"):
        made[name] = (await me.send("POST", me.h("/memories"), {"content": f"Note {name}"})).json()["id"]
    for name in ("old", "recent"):
        assert (await me.send("DELETE", me.h(f"/memories/{made[name]}"))).status_code == 200
    old = await db_session.get(MemoryRecord, uuid.UUID(made["old"]))
    old.deleted_at = utcnow() - timedelta(hours=25)
    db_session.add(MemoryEmbedding(memory_id=old.id, tenant_id=old.tenant_id, owner_user_id=old.owner_user_id,
                                   model="test", dims=3, content_hash="x", vector=[0.1, 0.2, 0.3]))
    await db_session.commit()

    result = await memory_purge(db_session, None, utcnow())
    await db_session.commit()
    assert result == {"purged": 1}
    db_session.expire_all()
    left = {str(r.id) for r in (await db_session.scalars(select(MemoryRecord))).all()}
    assert left == {made["kept"], made["recent"]}
    assert (await db_session.scalars(select(MemoryEmbedding))).all() == []
    # The recent delete can still be undone; the purged one can't.
    assert (await me.send("POST", me.h("/undo"), {"collection": "memories", "id": made["recent"],
                                                  "action": "deleted"})).status_code == 200
