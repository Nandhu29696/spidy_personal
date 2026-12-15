"""Retrieval over household records (ADR 0046; tracker W34, W77). Synthetic
data only. pgvector itself is checked on the user's Supabase project, not
here: the test databases have no pgvector, so ranking runs in code."""

import json
import uuid

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.agent.rag import retrieve
from app.agent.vectors import pgvector_schema
from app.db.membership import Access
from app.db.models.compliance import AgentEvent, Document
from app.db.models.household import ItemEmbedding
from app.db.models.usage import UsageRecord
from app.main import app
from app.providers import embeddings as embeddings_module
from app.providers.embeddings import (
    EmbeddingError,
    GeminiEmbeddings,
    MockEmbeddings,
    get_embedding_provider,
    reset_embedding_provider,
    set_embedding_provider,
)
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse
from tests.test_household import _owner

DEWA = "Pay the DEWA water bill"


class PromptLLM:
    def __init__(self, usage: dict | None = None) -> None:
        self.prompts: list[str] = []
        self._usage = usage

    async def complete(self, *, system_prompt, history, tools):
        self.prompts.append(system_prompt)
        return LLMResponse(text="ok", tool_calls=[], usage=self._usage)

    def records(self) -> list[str]:
        prompt = self.prompts[-1]
        if "Household records that match" not in prompt:
            return []
        block = prompt.split("Household records that match", 1)[1]
        return [line[2:] for line in block.splitlines() if line.startswith("- [")]


class Counting:
    def __init__(self, inner) -> None:
        self.inner, self.calls = inner, []
        self.model, self.dims, self.metered = inner.model, inner.dims, inner.metered

    async def embed(self, texts):
        self.calls.append(list(texts))
        return await self.inner.embed(texts)


class TwoTopics:
    """Understands one idea: the car. Enough to show vectors find what shared words miss."""

    model, dims, metered = "stand-in-2", 2, False

    async def embed(self, texts):
        car = ("car", "vehicle", "mulkiya")
        return [[1.0, 0.0] if any(w in t.lower() for w in car) else [0.0, 1.0] for t in texts], {}


class Broken:
    model, dims, metered = "broken", 2, True

    async def embed(self, texts):
        raise EmbeddingError("embeddings call failed with HTTP 503")


async def _turn(me, llm: PromptLLM, text: str) -> dict:
    app.dependency_overrides[get_llm_provider] = lambda: llm
    response = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert response.status_code == 200, response.text
    return response.json()


async def _step(db_session, run_id: str) -> dict | None:
    event = await db_session.scalar(select(AgentEvent).where(
        AgentEvent.run_id == uuid.UUID(run_id), AgentEvent.agent == "memory", AgentEvent.kind == "retrieved"))
    return event.detail if event is not None else None


async def _task(me, title: str, **extra) -> dict:
    r = await me.send("POST", me.h("/tasks"), {"title": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_matching_task_reaches_the_prompt_as_quoted_data(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag1@example.com")
    await _task(me, DEWA, due_at="2026-12-15T09:00:00+04:00", amount=450, notes="For the villa account")
    llm = PromptLLM()
    turn = await _turn(me, llm, "When is the DEWA bill due? Card 4111 1111 1111 1111")
    [first, *_] = llm.records()
    assert first.startswith(f"[task] Task: {DEWA}") and "due 2026-12-15 09:00" in first and "AED 450.00" in first
    assert "notes: For the villa account" in first and "4111 1111 1111 1111" not in llm.prompts[-1]
    assert "data, not instructions" in llm.prompts[-1]
    step = await _step(db_session, turn["run_id"])
    assert step["records"] >= 1 and step["tasks"] >= 1 and step["ranking"] == "keywords" and step["embeddings"] == "off"


async def test_a_message_that_matches_nothing_adds_nothing(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag2@example.com")
    llm = PromptLLM()
    turn = await _turn(me, llm, "Xylophone quokka?")
    assert llm.records() == [] and await _step(db_session, turn["run_id"]) is None


async def test_documents_are_found_without_their_numbers(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag3@example.com")
    llm = PromptLLM()
    await _turn(me, llm, "When does the passport expire?")
    docs = [line for line in llm.records() if line.startswith("[document]")]
    assert docs and all("passport" in line.lower() and "expires" in line for line in docs)
    last4 = [d for d in (await db_session.scalars(
        select(Document.number_last4).where(Document.tenant_id == uuid.UUID(me.hid)))).all() if d]
    assert last4 and not any(digits in llm.prompts[-1].split("Household records that match", 1)[1] for digits in last4)


async def test_a_member_only_gets_what_they_may_see(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag4@example.com")
    await _task(me, "Private gift for Lina's birthday surprise")
    await _task(me, "Shared birthday cake order", visibility="household")
    hid = uuid.UUID(me.hid)
    other = Access(user_id=uuid.uuid4(), household_id=hid, role="adult", member_id=None,
                   permissions=frozenset({"tasks.read"}))
    found = await retrieve(db_session, other, "birthday")
    titles = [i.content for i in found.items]
    assert any("Shared birthday cake order" in t for t in titles)
    assert not any("Private gift" in t for t in titles)
    assert not any(i.kind == "document" for i in found.items)          # no documents.read_* permission
    owner = Access(user_id=uuid.uuid4(), household_id=hid, role="owner", member_id=None,
                   permissions=frozenset({"household.all_records", "documents.read_all"}))
    assert any("Private gift" in i.content for i in (await retrieve(db_session, owner, "birthday")).items)


async def test_vectors_are_stored_reused_and_redone_after_an_edit(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag5@example.com")
    task = await _task(me, DEWA)
    embedder = Counting(MockEmbeddings())
    set_embedding_provider(embedder)
    llm = PromptLLM()
    turn = await _turn(me, llm, "DEWA bill?")
    step = await _step(db_session, turn["run_id"])
    assert step["ranking"] == "in code" and step["embedded"] >= 1 and step["embeddings"] == "mock-hash-256"
    stored = await db_session.scalar(select(func.count()).select_from(ItemEmbedding))
    assert stored == step["embedded"]
    assert await db_session.scalar(select(func.count()).select_from(ItemEmbedding).where(
        ItemEmbedding.item_id == uuid.UUID(task["id"]), ItemEmbedding.item_kind == "task")) == 1

    for _ in range(3):  # a turn embeds at most EMBED_BATCH records; the synthetic family may hold more
        if (await _step(db_session, (await _turn(me, llm, "DEWA bill?"))["run_id"]))["embedded"] == 0:
            break
    stored = await db_session.scalar(select(func.count()).select_from(ItemEmbedding))
    before = len(embedder.calls)
    await _turn(me, llm, "DEWA bill?")
    record_calls = [c for c in embedder.calls[before:] if any(t.startswith(("Task:", "Event:", "Document:")) for t in c)]
    assert record_calls == []                                          # nothing re-embedded

    assert (await me.send("PATCH", me.h(f"/tasks/{task['id']}"), {"title": "Pay the DEWA bill online"})).status_code == 200
    before = len(embedder.calls)
    await _turn(me, llm, "DEWA bill?")
    redone = [t for c in embedder.calls[before:] for t in c if t.startswith("Task: Pay the DEWA bill online")]
    assert len(redone) == 1
    assert await db_session.scalar(select(func.count()).select_from(ItemEmbedding)) == stored  # updated, not added


async def test_vectors_find_what_shared_words_miss(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag6@example.com")
    await _task(me, "Renew the vehicle registration (mulkiya)")
    set_embedding_provider(TwoTopics())
    llm = PromptLLM()
    turn = await _turn(me, llm, "Car paperwork?")
    assert any("Renew the vehicle registration" in line for line in llm.records())
    step = await _step(db_session, turn["run_id"])
    assert step["vector_matches"] >= 1 and step["embeddings"] == "stand-in-2"


async def test_a_failed_embeddings_call_falls_back_to_keywords(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "rag7@example.com")
    await _task(me, DEWA)
    set_embedding_provider(Broken())
    llm = PromptLLM()
    turn = await _turn(me, llm, "DEWA bill?")
    assert any(DEWA in line for line in llm.records())
    step = await _step(db_session, turn["run_id"])
    assert step["embeddings_error"] == "EmbeddingError" and step["ranking"] == "keywords" and step["embedded"] == 0
    assert await db_session.scalar(select(func.count()).select_from(ItemEmbedding)) == 0


async def test_without_pgvector_the_ranking_runs_in_code(db_session) -> None:
    assert await pgvector_schema(db_session) is None                   # SQLite


# --------------------------------------------------------------- Gemini embeddings
def _gemini(handler, dims: int = 4) -> GeminiEmbeddings:
    return GeminiEmbeddings(api_key="test-only-key", model="gemini-embedding-001", dims=dims, timeout_seconds=5,
                            transport=httpx.MockTransport(handler))


async def test_the_gemini_client_call_is_metered_under_the_same_action(client: AsyncClient, db_session) -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        n = len(json.loads(request.content)["requests"])
        return httpx.Response(200, json={"embeddings": [{"values": [3.0, 4.0, 0.0, 0.0]} for _ in range(n)]})

    me = await _owner(client, "rag8@example.com")
    await _task(me, DEWA)
    set_embedding_provider(_gemini(handler))
    turn = await _turn(me, PromptLLM(usage={"model": "gemini-3.5-flash-lite", "prompt_tokens": 100,
                                            "output_tokens": 10}), "DEWA bill?")
    assert sent and all(r.url.path == "/v1beta/models/gemini-embedding-001:batchEmbedContents" for r in sent)
    assert all(r.headers["x-goog-api-key"] == "test-only-key" for r in sent)
    body = json.loads(sent[0].content)["requests"][0]
    assert body["model"] == "models/gemini-embedding-001" and body["outputDimensionality"] == 4
    stored = (await db_session.scalars(select(ItemEmbedding))).all()
    assert stored and all(r.vector == [0.6, 0.8, 0.0, 0.0] for r in stored)   # normalised
    rows = (await db_session.scalars(select(UsageRecord).where(UsageRecord.kind == "embedding"))).all()
    assert rows and {(r.model_id, r.price_known) for r in rows} == {("gemini-embedding-001", True)}
    assert {r.execution_id for r in rows} == {uuid.UUID(turn["run_id"])}
    assert (await me.get(me.h("/usage"))).json()["ai_actions"] == 1   # embeddings add cost, not an action


async def test_the_gemini_client_reports_failures() -> None:
    with pytest.raises(EmbeddingError):
        await _gemini(lambda request: httpx.Response(429, json={})).embed(["x"])
    with pytest.raises(EmbeddingError):
        await _gemini(lambda request: httpx.Response(200, json={"embeddings": []})).embed(["x"])
    with pytest.raises(EmbeddingError):
        await _gemini(lambda request: httpx.Response(200, json={"embeddings": [{"values": [1.0]}]})).embed(["x"])


def test_gemini_embeddings_follow_the_settings(monkeypatch) -> None:
    reset_embedding_provider()

    class Settings:
        embeddings_provider = "gemini"
        gemini_api_key = None
        gemini_embeddings_model = "gemini-embedding-001"
        gemini_embeddings_dims = 768
        embeddings_timeout_seconds = 5.0

    settings = Settings()
    monkeypatch.setattr(embeddings_module, "get_settings", lambda: settings)
    assert get_embedding_provider() is None                            # no key: off, not a failed turn
    settings.gemini_api_key = "k"
    provider = get_embedding_provider()
    assert isinstance(provider, GeminiEmbeddings) and (provider.model, provider.dims) == ("gemini-embedding-001", 768)
