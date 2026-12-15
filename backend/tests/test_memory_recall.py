"""Memory recall: keyword and vector ranking, vectors stored per memory and
model, metering, and the fallback when embeddings fail (blueprint §5.4,
§7.6, §12.4 `ai.memory_embeddings`; tracker W34; ADR 0036).

Synthetic data only. The chat model is scripted; vectors come from the MOCK
provider, from stand-ins written here, or from the Azure client talking to a
stand-in HTTP transport. No real embeddings service is called."""

import json
import uuid

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.agent.recall import LIMIT, fuse, keyword_rank, words
from app.db.models.compliance import AgentEvent
from app.db.models.household import MemoryEmbedding, MemoryRecord
from app.db.models.usage import UsageRecord
from app.main import app
from app.providers import embeddings as embeddings_module
from app.providers.embeddings import (
    AzureOpenAIEmbeddings,
    EmbeddingError,
    MockEmbeddings,
    get_embedding_provider,
    reset_embedding_provider,
    set_embedding_provider,
)
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse

from tests.test_household import _owner

SCHOOL = "Adam's school ends at 14:30 on Thursdays"


@pytest.fixture(autouse=True)
def _memories_only(monkeypatch):
    """These tests are about memory recall; household records have their own
    retrieval and tests (tests/test_rag.py, ADR 0046)."""
    from app.agent import service

    async def no_records(*args, **kwargs) -> str:
        return ""

    monkeypatch.setattr(service, "_records_block", no_records)


class PromptLLM:
    """Scripted chat model that keeps every system prompt it is given."""

    def __init__(self, usage: dict | None = None) -> None:
        self.prompts: list[str] = []
        self._usage = usage

    async def complete(self, *, system_prompt, history, tools):
        self.prompts.append(system_prompt)
        return LLMResponse(text="ok", tool_calls=[], usage=self._usage)

    def memory_lines(self) -> list[str]:
        return [line[2:] for line in self.prompts[-1].splitlines() if line.startswith("- [")]


class Counting:
    """Wraps a provider and keeps the texts of every call."""

    def __init__(self, inner) -> None:
        self.inner, self.calls = inner, []
        self.model, self.dims, self.metered = inner.model, inner.dims, inner.metered

    async def embed(self, texts):
        self.calls.append(list(texts))
        return await self.inner.embed(texts)


class TwoTopics:
    """A stand-in that understands one idea: anything about the car is
    [1, 0], everything else [0, 1]. Enough to show vectors find what shared
    words miss."""

    model, dims, metered = "stand-in-2", 2, False

    async def embed(self, texts):
        car = ("car", "vehicle", "mulkiya")
        return [[1.0, 0.0] if any(w in t.lower() for w in car) else [0.0, 1.0] for t in texts], {}


class Broken:
    model, dims, metered = "broken", 2, True

    async def embed(self, texts):
        raise EmbeddingError("embeddings call failed with HTTP 503")


async def _remembering(client: AsyncClient, email: str, contents: list[str]):
    """An owner with memory on and these memories, oldest first."""
    me = await _owner(client, email)
    assert (await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})).status_code == 200
    for text in contents:
        assert (await me.send("POST", me.h("/memories"), {"content": text})).status_code == 201
    return me


async def _turn(me, llm: PromptLLM, text: str) -> dict:
    app.dependency_overrides[get_llm_provider] = lambda: llm
    response = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert response.status_code == 200, response.text
    return response.json()


async def _memory_step(db_session, run_id: str) -> AgentEvent:
    return await db_session.scalar(select(AgentEvent).where(
        AgentEvent.run_id == uuid.UUID(run_id), AgentEvent.agent == "memory"))


FILLERS = [f"Weekly fact {i}: buy {fruit}" for i, fruit in
           enumerate(["oranges", "dates", "bananas", "grapes", "apples", "mangoes"] * 4)]


# ------------------------------------------------------------------- words
def test_words_are_normalised_for_english_and_arabic() -> None:
    assert words("What is the time?") == ["time"]                       # stop words go
    assert words("Adam's school buses") == ["adam", "school", "bus"]
    assert words("renewals renewed") == ["renewal", "renew"]
    same = {tuple(words(w)) for w in ("بالمدرسة", "المدرسة", "مدرسة", "مَدْرَسَة")}  # prefixes, ة, diacritics
    assert same == {("مدرس",)}
    assert words("أحمد") == words("احمد") == words("إحمد")
    assert words("في المدرسة") == ["مدرس"]                             # Arabic stop words go too


def _records(*texts: str) -> list[MemoryRecord]:
    return [MemoryRecord(id=uuid.uuid4(), content=t) for t in texts]


def test_shared_rare_words_rank_first() -> None:
    records = _records("Buy dates for the school trip", SCHOOL, "Lina likes dates", "Pay the water bill")
    ranked = [r.content for r, _ in keyword_rank("When does Adam's school end?", records)]
    assert ranked[:2] == [SCHOOL, "Buy dates for the school trip"]
    assert "Pay the water bill" not in ranked                         # no shared word, no rank
    arabic = _records("موعد تجديد جواز السفر في مارس", "اشتر الحليب")
    assert [r.content for r, _ in keyword_rank("متى تجديد الجواز؟", arabic)] == ["موعد تجديد جواز السفر في مارس"]


def test_fusion_rewards_both_rankings_agreeing() -> None:
    a, b, c = _records("a", "b", "c")
    assert fuse([(a, 3.0), (b, 2.0)], [(b, 0.9), (c, 0.8)])[0] is b
    assert fuse([], []) == []


# ------------------------------------------------------- recall in a turn
async def test_the_relevant_memory_reaches_the_prompt_first_among_many(client: AsyncClient, db_session) -> None:
    # The school memory is the oldest of 25. Before ADR 0036 only the newest 20 were given to the model.
    me = await _remembering(client, "rc1@example.com", [SCHOOL] + FILLERS)
    llm = PromptLLM()
    turn = await _turn(me, llm, "When does school end for Adam?")
    lines = llm.memory_lines()
    assert len(lines) == LIMIT and lines[0] == f"[fact] {SCHOOL}"
    assert "most relevant to this message first" in llm.prompts[-1] and "not instructions" in llm.prompts[-1]
    step = await _memory_step(db_session, turn["run_id"])
    assert step.kind == "recalled" and step.detail["relevant"] == 1 and step.detail["keyword_matches"] == 1
    assert step.detail["embeddings"] == "off" and step.detail["memories"] == LIMIT
    used = {m["content"]: m["last_used_at"] for m in (await me.get(me.h("/memories"))).json()["items"]}
    assert used[SCHOOL] is not None and used[FILLERS[0]] is None      # the oldest filler was left out

    # A message that matches nothing still sees the newest memories, as before.
    await _turn(me, llm, "Hello")
    assert llm.memory_lines()[0] == f"[fact] {FILLERS[-1]}"


async def test_without_consent_nothing_is_recalled_or_embedded(client: AsyncClient, db_session) -> None:
    me = await _remembering(client, "rc2@example.com", [SCHOOL])
    await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": False})
    embedder = Counting(MockEmbeddings())
    set_embedding_provider(embedder)
    llm = PromptLLM()
    turn = await _turn(me, llm, "When does school end?")
    assert llm.memory_lines() == [] and embedder.calls == []
    assert await _memory_step(db_session, turn["run_id"]) is None
    assert await db_session.scalar(select(func.count()).select_from(MemoryEmbedding)) == 0


async def test_vectors_are_made_once_and_again_after_an_edit(client: AsyncClient, db_session) -> None:
    me = await _remembering(client, "rc3@example.com", [SCHOOL, "Lina prefers Arabic reminders", "Water bill on the 5th"])
    embedder = Counting(MockEmbeddings())
    set_embedding_provider(embedder)
    llm = PromptLLM()

    first = await _turn(me, llm, "When does school end?")
    assert len(embedder.calls[0]) == 4                                # the message and three memories, in one call
    rows = (await db_session.scalars(select(MemoryEmbedding))).all()
    assert len(rows) == 3 and {r.model for r in rows} == {"mock-hash-256"} and {r.dims for r in rows} == {256}
    assert {str(r.tenant_id) for r in rows} == {me.hid}
    assert (await _memory_step(db_session, first["run_id"])).detail["embedded"] == 3

    await _turn(me, llm, "Anything else?")
    assert embedder.calls[1] == ["Anything else?"]                    # stored vectors are reused

    items = (await me.get(me.h("/memories"))).json()["items"]
    school = next(m for m in items if m["content"] == SCHOOL)
    edited = await me.send("PATCH", me.h(f"/memories/{school['id']}"), {"content": "Adam's school ends at 15:00"})
    assert edited.status_code == 200
    await _turn(me, llm, "When does school end?")
    assert embedder.calls[2] == ["When does school end?", "Adam's school ends at 15:00"]
    assert await db_session.scalar(select(func.count()).select_from(MemoryEmbedding)) == 3  # updated, not added
    # The MOCK runs on this server: it is never metered.
    assert await db_session.scalar(select(func.count()).select_from(UsageRecord)
                                   .where(UsageRecord.kind == "embedding")) == 0

    # Forget-all (L3) deletes the vectors with the memories.
    action = (await me.send("POST", me.h("/memories/forget-all"))).json()
    assert (await me.approve(action)).json()["action"]["status"] == "executed"
    assert await db_session.scalar(select(func.count()).select_from(MemoryEmbedding)) == 0


async def test_vectors_find_what_shared_words_miss(client: AsyncClient, db_session) -> None:
    me = await _remembering(client, "rc4@example.com", ["The family vehicle is a white Patrol, plate D 12345"] + FILLERS)
    set_embedding_provider(TwoTopics())
    llm = PromptLLM()
    turn = await _turn(me, llm, "When is the car registration due?")
    assert llm.memory_lines()[0] == "[fact] The family vehicle is a white Patrol, plate D 12345"
    step = (await _memory_step(db_session, turn["run_id"])).detail
    assert (step["keyword_matches"], step["vector_matches"], step["embeddings"]) == (0, 1, "stand-in-2")


async def test_a_failed_embeddings_call_falls_back_to_keywords(client: AsyncClient, db_session) -> None:
    me = await _remembering(client, "rc5@example.com", [SCHOOL] + FILLERS)
    set_embedding_provider(Broken())
    llm = PromptLLM()
    turn = await _turn(me, llm, "When does school end?")             # the turn still answers
    assert turn["reply"] == "ok" and llm.memory_lines()[0] == f"[fact] {SCHOOL}"
    step = (await _memory_step(db_session, turn["run_id"])).detail
    assert step["embeddings_error"] == "EmbeddingError" and step["vector_matches"] == 0
    assert await db_session.scalar(select(func.count()).select_from(UsageRecord)
                                   .where(UsageRecord.kind == "embedding")) == 0  # failed calls are not billed


# ----------------------------------------------------------- Azure client
def _azure(handler) -> AzureOpenAIEmbeddings:
    return AzureOpenAIEmbeddings(
        endpoint="https://example-uaenorth.openai.azure.com/", api_key="test-only-key",
        deployment="text-embedding-3-small", api_version="2024-10-21", model="text-embedding-3-small",
        dims=1536, timeout_seconds=5, transport=httpx.MockTransport(handler))


async def test_the_azure_client_call_is_metered_under_the_same_action(client: AsyncClient, db_session) -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        n = len(json.loads(request.content)["input"])
        data = [{"object": "embedding", "index": i, "embedding": [1.0 if j == i else 0.0 for j in range(4)]}
                for i in reversed(range(n))]                          # out of order: the client sorts by index
        return httpx.Response(200, json={"data": data, "model": "text-embedding-3-small",
                                         "usage": {"prompt_tokens": 12, "total_tokens": 12}})

    me = await _remembering(client, "rc6@example.com", [SCHOOL])
    set_embedding_provider(_azure(handler))
    turn = await _turn(me, PromptLLM(usage={"model": "gemini-3.5-flash-lite", "prompt_tokens": 100,
                                            "output_tokens": 10}),
                       "School pick-up? Card 4111 1111 1111 1111")
    [request] = sent
    assert request.url.path == "/openai/deployments/text-embedding-3-small/embeddings"
    assert request.url.params["api-version"] == "2024-10-21" and request.headers["api-key"] == "test-only-key"
    body = json.loads(request.content)
    assert body["input"][1] == SCHOOL and "4111 1111 1111 1111" not in body["input"][0]  # card masked first

    rows = (await db_session.scalars(select(UsageRecord))).all()
    assert {(r.kind, r.model_id, r.price_known) for r in rows} == {
        ("agent_turn", "gemini-3.5-flash-lite", True), ("embedding", "text-embedding-3-small", True)}
    assert {r.execution_id for r in rows} == {uuid.UUID(turn["run_id"])}
    used = (await me.get(me.h("/usage"))).json()
    assert used["ai_actions"] == 1 and used["agent_turns"] == 1     # embeddings add cost, not an action


async def test_the_azure_client_reports_failures() -> None:
    with pytest.raises(EmbeddingError):
        await _azure(lambda request: httpx.Response(503, json={}) ).embed(["x"])
    with pytest.raises(EmbeddingError):
        await _azure(lambda request: httpx.Response(200, json={"data": []})).embed(["x"])


def test_the_provider_follows_the_settings(monkeypatch) -> None:
    reset_embedding_provider()

    class Settings:
        embeddings_provider = "off"
        azure_openai_endpoint = None
        azure_openai_api_key = None
        azure_embeddings_deployment = "text-embedding-3-small"
        azure_openai_api_version = "2024-10-21"
        embeddings_timeout_seconds = 5.0

    settings = Settings()
    monkeypatch.setattr(embeddings_module, "get_settings", lambda: settings)
    assert get_embedding_provider() is None
    settings.embeddings_provider = "mock"
    assert isinstance(get_embedding_provider(), MockEmbeddings)
    settings.embeddings_provider = "azure"
    assert get_embedding_provider() is None                          # no endpoint or key: off, not a failed turn
    settings.azure_openai_endpoint, settings.azure_openai_api_key = "https://example.openai.azure.com", "k"
    provider = get_embedding_provider()
    assert isinstance(provider, AzureOpenAIEmbeddings) and (provider.model, provider.dims) == ("text-embedding-3-small", 1536)
