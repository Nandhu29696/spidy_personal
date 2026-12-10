"""API contract (ADR 0011): Problem Details errors, Idempotency-Key and the
household-scoped aliases of the built routes. Synthetic data only."""

import base64
import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import rate_limit
from app.core.config import Settings
from app.core.problems import code_for
from app.db.models.household import Task
from app.db.models.idempotency import IdempotencyKey
from app.main import app
from app.providers import gemini
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse
from tests.signing_helper import sign_headers
from tests.test_agent import _override_llm
from tests.test_household import Owner, _owner

PROBLEM = "application/problem+json"


async def send(me: Owner, method: str, path: str, body: dict | None = None, *, key: str | None = None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = sign_headers(me.key, device_id=me.device_id, method=method, path=path, body=raw)
    headers.update(me.auth)
    if body is not None:
        headers["Content-Type"] = "application/json"
    if key is not None:
        headers["Idempotency-Key"] = key
    return await me.client.request(method, path, content=raw, headers=headers)


def assert_problem(resp, status: int, code: str) -> dict:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith(PROBLEM)
    body = resp.json()
    assert body["status"] == status and body["code"] == code
    assert body["type"] == f"urn:spidy:problem:{code}"
    assert body["title"] and isinstance(body["detail"], str)
    assert body["instance"] == resp.request.url.path
    assert body["trace_id"] and resp.headers["x-trace-id"] == body["trace_id"]
    return body


# ---------------------------------------------------------------- Problem Details

async def test_errors_are_problem_details_and_keep_detail(client: AsyncClient) -> None:
    me = await _owner(client, "pd1@example.com")
    other = await _owner(client, "pd2@example.com")

    body = assert_problem(await client.get(me.h("/tasks")), 401, "unauthenticated")
    assert body["detail"] == "Missing bearer token"  # the old message is still `detail`

    # Another household's records answer exactly like missing ones.
    assert_problem(await other.get(me.h("/tasks")), 404, "tenant_forbidden")
    assert_problem(await me.get(me.h(f"/documents/{uuid.uuid4()}")), 404, "tenant_forbidden")
    assert_problem(await client.get("/api/v1/no-such-route"), 404, "not_found")

    # Unsigned write, then a replayed nonce.
    assert_problem(await client.post(me.h("/tasks"), json={"title": "x"}, headers=me.auth), 401, "signature_invalid")
    raw = json.dumps({"title": "Once"}).encode()
    headers = {**sign_headers(me.key, device_id=me.device_id, method="POST", path=me.h("/tasks"), body=raw),
               **me.auth, "Content-Type": "application/json"}
    assert (await client.post(me.h("/tasks"), content=raw, headers=headers)).status_code == 201
    assert_problem(await client.post(me.h("/tasks"), content=raw, headers=headers), 401, "nonce_replayed")


async def test_validation_errors_list_each_field(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/auth/login", json={"email": "someone@example.com"})
    body = assert_problem(resp, 422, "validation_failed")
    assert any(e["field"] == "password" for e in body["errors"])
    assert "password" in body["detail"]

    me = await _owner(client, "pd3@example.com")
    body = assert_problem(await send(me, "POST", me.h("/expenses"), {"amount": -5, "category": "groceries",
                                                                    "spent_on": "2026-01-01"}), 422, "validation_failed")
    assert body["errors"]


async def test_approval_errors_have_their_codes(client: AsyncClient) -> None:
    me = await _owner(client, "pd4@example.com")
    doc = (await me.get(me.h("/documents"))).json()[0]
    action = (await send(me, "DELETE", me.h(f"/documents/{doc['id']}"))).json()
    wrong = await send(me, "POST", f"/api/v1/actions/{action['id']}/authorize", {"payload_hash": "0" * 64})
    assert_problem(wrong, 409, "payload_mismatch")
    assert (await me.approve(action)).status_code == 200
    assert_problem(await me.approve(action), 409, "already_executed")


async def test_rate_limit_says_when_to_retry(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "pd5@example.com")
    rate_limit.reset_rate_limits()
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(ai_requests_per_hour=1, _env_file=None))
    _override_llm([LLMResponse(text="Hi.", tool_calls=[])])
    try:
        assert (await send(me, "POST", "/api/v1/agent/message", {"text": "hello"})).status_code == 200
        resp = await send(me, "POST", "/api/v1/agent/message", {"text": "hello again"})
        assert_problem(resp, 429, "rate_limited")
        assert 1 <= int(resp.headers["retry-after"]) <= 3601
    finally:
        rate_limit.reset_rate_limits()


async def test_model_outage_is_503_model_unavailable(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "pd6@example.com")
    app.dependency_overrides.pop(get_llm_provider, None)
    monkeypatch.setattr(gemini, "get_settings", lambda: Settings(gemini_api_key="", _env_file=None))
    image = base64.b64encode(b"\xff\xd8fake").decode()
    resp = await send(me, "POST", "/api/v1/compliance/documents/extract", {"image_base64": image})
    assert_problem(resp, 503, "model_unavailable")


def test_code_mapping() -> None:
    assert code_for(410, "Confirmation window expired") == "approval_expired"
    assert code_for(413, "Image is larger than 5 MB") == "payload_too_large"
    assert code_for(403, "Device does not belong to the authenticated account") == "device_not_owned"
    assert code_for(404, "Action not found", matched_route=False) == "not_found"
    assert code_for(401, "Invalid or expired access token") == "unauthenticated"


# ---------------------------------------------------------------- Idempotency-Key

async def _task_count(db_session, household_id: str) -> int:
    return await db_session.scalar(select(func.count()).select_from(Task).where(Task.household_id == uuid.UUID(household_id)))


async def test_same_key_and_body_replays_without_running_again(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "idem1@example.com")
    key = str(uuid.uuid4())
    before = await _task_count(db_session, me.hid)

    first = await send(me, "POST", me.h("/tasks"), {"title": "Pay the school fees"}, key=key)
    assert first.status_code == 201 and "idempotent-replayed" not in first.headers
    again = await send(me, "POST", me.h("/tasks"), {"title": "Pay the school fees"}, key=key)  # fresh signature
    assert again.status_code == 201 and again.headers["idempotent-replayed"] == "true"
    assert again.json() == first.json()
    assert await _task_count(db_session, me.hid) == before + 1  # created once

    reuse = await send(me, "POST", me.h("/tasks"), {"title": "Something else"}, key=key)
    assert_problem(reuse, 422, "idempotency_key_reuse")
    assert await _task_count(db_session, me.hid) == before + 1


async def test_stored_response_is_sealed(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "idem2@example.com")
    doc = (await me.get(me.h("/documents"))).json()[0]
    key = str(uuid.uuid4())
    resp = await send(me, "PATCH", me.h(f"/documents/{doc['id']}"), {"number": "SYN-77001234"}, key=key)
    assert resp.status_code == 200 and resp.json()["number"] == "SYN-77001234"
    row = await db_session.scalar(select(IdempotencyKey).where(IdempotencyKey.key == uuid.UUID(key)))
    assert row.response_status == 200 and b"SYN-77001234" not in row.response_body
    replay = await send(me, "PATCH", me.h(f"/documents/{doc['id']}"), {"number": "SYN-77001234"}, key=key)
    assert replay.json()["number"] == "SYN-77001234" and replay.headers["idempotent-replayed"] == "true"


async def test_failed_requests_are_not_stored(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "idem3@example.com")
    key = str(uuid.uuid4())
    bad = await send(me, "POST", me.h("/tasks"), {"title": ""}, key=key)
    assert bad.status_code == 422
    assert await db_session.scalar(select(IdempotencyKey).where(IdempotencyKey.key == uuid.UUID(key))) is None
    # The client fixes the body and retries with the same key.
    fixed = await send(me, "POST", me.h("/tasks"), {"title": "Fixed"}, key=key)
    assert fixed.status_code == 201


async def test_a_second_approval_with_the_same_key_replays_the_first(client: AsyncClient) -> None:
    me = await _owner(client, "idem4@example.com")
    doc = (await me.get(me.h("/documents"))).json()[0]
    action = (await send(me, "DELETE", me.h(f"/documents/{doc['id']}"))).json()
    key = str(uuid.uuid4())
    path = f"/api/v1/actions/{action['id']}/authorize"
    first = await send(me, "POST", path, {"payload_hash": action["payload_hash"]}, key=key)
    assert first.status_code == 200
    retry = await send(me, "POST", path, {"payload_hash": action["payload_hash"]}, key=key)
    assert retry.status_code == 200 and retry.json() == first.json()  # a lost response, retried: same answer
    assert (await me.approve(action)).status_code == 409  # without the key it is a second approval


async def test_keys_are_per_user_and_must_be_uuids(client: AsyncClient) -> None:
    me = await _owner(client, "idem5@example.com")
    other = await _owner(client, "idem6@example.com")
    key = str(uuid.uuid4())
    assert (await send(me, "POST", me.h("/tasks"), {"title": "Mine"}, key=key)).status_code == 201
    theirs = await send(other, "POST", other.h("/tasks"), {"title": "Theirs"}, key=key)
    assert theirs.status_code == 201 and "idempotent-replayed" not in theirs.headers
    assert theirs.json()["title"] == "Theirs"
    assert_problem(await send(me, "POST", me.h("/tasks"), {"title": "x"}, key="not-a-uuid"), 400, "idempotency_key_invalid")


# ---------------------------------------------------------------- household-scoped aliases

async def test_aliases_answer_like_the_built_routes(client: AsyncClient) -> None:
    me = await _owner(client, "alias1@example.com")
    built = (await me.get("/api/v1/compliance/overview")).json()
    alias = (await me.get(me.h("/overview"))).json()
    assert alias == built

    member = built["members"][0]
    plan = (await me.get(me.h(f"/members/{member['id']}/plan"))).json()
    assert plan["id"] == member["id"] and plan["documents"] == member["documents"]
    assert_problem(await me.get(me.h(f"/members/{uuid.uuid4()}/plan")), 404, "tenant_forbidden")

    briefing = await send(me, "POST", me.h("/briefings"))
    assert briefing.status_code == 200
    assert briefing.json()["sentence"] == (await me.get("/api/v1/compliance/briefing")).json()["sentence"]

    doc = (await me.get(me.h("/documents"))).json()[0]
    await send(me, "DELETE", me.h(f"/documents/{doc['id']}"))
    assert (await me.get(me.h("/actions"), status="pending")).json() == \
        (await me.get("/api/v1/compliance/actions", status="pending")).json()


async def test_aliases_refuse_another_household(client: AsyncClient) -> None:
    me = await _owner(client, "alias2@example.com")
    other = await _owner(client, "alias3@example.com")
    for path in ("/overview", "/actions", f"/members/{uuid.uuid4()}/plan"):
        assert_problem(await other.get(me.h(path)), 404, "tenant_forbidden")
    assert_problem(await send(other, "POST", me.h("/briefings")), 404, "tenant_forbidden")
    _override_llm([LLMResponse(text="Hi.", tool_calls=[])])
    assert_problem(await send(other, "POST", me.h("/agent/messages"), {"text": "hello"}), 404, "tenant_forbidden")


async def test_agent_and_reader_aliases(client: AsyncClient) -> None:
    me = await _owner(client, "alias4@example.com")
    _override_llm([LLMResponse(text="Hello from the alias.", tool_calls=[])])
    reply = await send(me, "POST", me.h("/agent/messages"), {"text": "hello"})
    assert reply.status_code == 200 and reply.json()["reply"] == "Hello from the alias."

    class FakeVision:
        async def extract_json(self, **kwargs):
            return {"doc_type": "passport", "readable": True, "quality_issues": [], "confidence": 0.95,
                    "full_name": "Synthetic Person", "issue_date": "2022-02-01", "expiry_date": "2032-02-01"}

    app.dependency_overrides[get_llm_provider] = lambda: FakeVision()
    image = base64.b64encode(b"\xff\xd8fake-jpeg").decode()
    read = await send(me, "POST", me.h("/documents/extract"), {"image_base64": image})
    assert read.status_code == 200 and read.json()["status"] == "ok"
    unsigned = await client.post(me.h("/documents/extract"), json={"image_base64": image}, headers=me.auth)
    assert unsigned.status_code == 401


@pytest.fixture(autouse=True)
def _clean_rate_limits():
    rate_limit.reset_rate_limits()
    yield
    rate_limit.reset_rate_limits()
