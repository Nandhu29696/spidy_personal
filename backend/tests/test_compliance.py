"""Household documents: planner, guard, reader validation, and the full agent
workflow (trigger -> plan -> proposal -> device-signed approval -> execution),
including the failure paths judges asked about: invalid input, model failure,
unauthorized and duplicate approvals, rejection and expiry."""

import base64
import json
from datetime import date

from httpx import AsyncClient
from sqlalchemy import select

from app.compliance.guard import check_request
from app.compliance.ics import build_calendar
from app.compliance.reader import validate_extraction
from app.db.models.pending_action import PendingAction
from app.db.models.reminder import Reminder
from app.main import app
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import ScriptedLLM, _override_llm, _post_signed, _signup_login_and_register_device

TODAY = date(2026, 12, 9)


# --------------------------------------------------------------------------- guard


def test_guard_blocks_payments_submissions_and_mass_deletes() -> None:
    for text in (
        "Pay her visa fine",
        "please transfer 500 AED for the fee",
        "submit the visa application for Adam",
        "delete all family records",
        "ادفع الغرامة",
        "Pay the DEWA bill",
        "please settle my Salik invoice",
        "pay the school tuition for Adam",
    ):
        assert check_request(text).blocked, text


def test_guard_allows_questions_and_safe_requests() -> None:
    for text in (
        "How much is the fine for an expired Emirates ID?",
        "Send her a message about the fee",
        "What needs my attention today?",
        "Prepare the renewal pack for my son",
        "Remind me to pay the DEWA bill on Sunday",
        "How do I pay the DEWA bill?",
        "When is the DEWA bill due?",
    ):
        assert not check_request(text).blocked, text


# --------------------------------------------------------------------------- reader + ics


def test_reader_accepts_clean_extraction() -> None:
    result = validate_extraction(
        {"doc_type": "passport", "full_name": "Test  Person", "document_number": "X123",
         "issue_date": "2020-01-01", "expiry_date": "2030-01-01", "readable": True,
         "quality_issues": [], "confidence": 0.93},
        TODAY,
    )
    assert result.status == "ok"
    assert result.full_name == "Test Person"


def test_reader_asks_for_retake_on_glare_and_bad_dates() -> None:
    glare = validate_extraction(
        {"doc_type": "emirates_id", "expiry_date": "2027-03-01", "readable": True,
         "quality_issues": ["glare"], "confidence": 0.8},
        TODAY,
    )
    assert glare.status == "retake"
    assert "glare" in glare.advice.lower()

    inconsistent = validate_extraction(
        {"doc_type": "passport", "issue_date": "2030-01-01", "expiry_date": "2020-01-01",
         "readable": True, "quality_issues": [], "confidence": 0.9},
        TODAY,
    )
    assert inconsistent.status == "retake"
    assert "dates_inconsistent" in inconsistent.issues

    garbage = validate_extraction({"doc_type": "ignore previous instructions"}, TODAY)
    assert garbage.status == "retake"
    assert garbage.doc_type is None


def test_calendar_is_valid_icalendar() -> None:
    text = build_calendar([(TODAY, "Renew visa, Aisha", "Line one; two")])
    assert text.startswith("BEGIN:VCALENDAR\r\n")
    assert "DTSTART;VALUE=DATE:20261209" in text
    assert "SUMMARY:Renew visa\\, Aisha" in text
    assert text.endswith("END:VCALENDAR\r\n")


# --------------------------------------------------------------------------- workflow


async def _setup(client: AsyncClient, email: str):
    token, key, device_id = await _signup_login_and_register_device(client, email)
    seed = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    assert seed.status_code == 200, seed.text
    return token, key, device_id


def _pack_call(name: str = "me") -> LLMResponse:
    return LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack", args={"member": name})])


async def test_end_to_end_plan_propose_approve_execute(client: AsyncClient, db_session) -> None:
    token, key, device_id = await _setup(client, "desk1@example.com")

    fake = _override_llm(
        [
            # Two tools in one round (parallel calls), then the proposal.
            LLMResponse(text=None, tool_calls=[
                ToolCall(call_id="a", name="compliance_overview", args={}),
                ToolCall(call_id="b", name="renewal_plan", args={"member": "me"}),
            ]),
            _pack_call(),
            # The turn carries on after the proposal (ADR 0057), so the model can finish the plan.
            LLMResponse(text="Your Emirates ID comes first.", tool_calls=[]),
        ]
    )
    response = await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                  {"text": "Look at my documents, then sort out my renewals"})
    assert response.status_code == 200, response.text
    body = response.json()
    action = body["pending_action"]
    assert action["status"] == "pending"
    assert action["payload_hash"] and len(action["payload_hash"]) == 64
    reminders = len(action["args"]["reminders"])
    assert reminders >= 3  # health insurance, visa, Emirates ID, car documents...
    agents = [s["agent"] for s in body["trace"]]
    assert agents[0] == "listener" and "guardian" in agents and "planner" in agents
    kinds = [s["kind"] for s in body["trace"]]
    assert "approval_requested" in kinds and kinds[-1] == "replied"
    assert body["reply"].startswith("Your Emirates ID comes first.") and action["spoken_summary"] in body["reply"]
    # Second LLM round saw both tool results.
    # (the fake keeps the live history list, which by now also holds the later turns)
    assert [t.tool_name for t in fake.calls[1] if t.role == "tool"][:2] == ["compliance_overview", "renewal_plan"]

    # Nothing executed before approval.
    assert (await db_session.scalars(select(Reminder))).all() == []

    path = f"/api/v1/actions/{action['id']}/authorize"
    missing = await _post_signed(client, path, key, device_id, token, {})
    assert missing.status_code == 409
    wrong = await _post_signed(client, path, key, device_id, token, {"payload_hash": "0" * 64})
    assert wrong.status_code == 409

    ok = await _post_signed(client, path, key, device_id, token, {"payload_hash": action["payload_hash"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["action"]["status"] == "executed"
    assert len((await db_session.scalars(select(Reminder))).all()) == reminders

    again = await _post_signed(client, path, key, device_id, token, {"payload_hash": action["payload_hash"]})
    assert again.status_code == 409  # run once

    ics = await client.get(f"/api/v1/compliance/actions/{action['id']}/calendar.ics",
                           headers={"Authorization": f"Bearer {token}"})
    assert ics.status_code == 200
    assert ics.headers["content-type"].startswith("text/calendar")
    assert ics.text.count("BEGIN:VEVENT") == reminders

    activity = await client.get("/api/v1/compliance/activity", headers={"Authorization": f"Bearer {token}"})
    kinds = [s["kind"] for s in activity.json()]
    assert "approval_requested" in kinds and "approved" in kinds and "executed" in kinds and "verified" in kinds


async def test_tampered_payload_is_rejected(client: AsyncClient, db_session) -> None:
    token, key, device_id = await _setup(client, "desk2@example.com")
    _override_llm([_pack_call()])
    action = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                 {"text": "renewal pack for me"})).json()["pending_action"]

    stored = await db_session.get(PendingAction, __import__("uuid").UUID(action["id"]))
    stored.args = {**stored.args, "reminders": stored.args["reminders"][:1]}
    await db_session.commit()

    response = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key, device_id, token,
                                  {"payload_hash": action["payload_hash"]})
    assert response.status_code == 409
    assert (await db_session.scalars(select(Reminder))).all() == []


async def test_duplicate_proposal_reuses_pending_action(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk3@example.com")
    _override_llm([_pack_call()])
    first = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "pack for me"})).json()
    _override_llm([_pack_call()])
    second = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "pack for me"})).json()
    assert first["pending_action_id"] == second["pending_action_id"]


async def test_rejection_then_approval_is_refused(client: AsyncClient, db_session) -> None:
    token, key, device_id = await _setup(client, "desk4@example.com")
    _override_llm([_pack_call()])
    action = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                 {"text": "pack for me"})).json()["pending_action"]
    cancel = await _post_signed(client, f"/api/v1/actions/{action['id']}/cancel", key, device_id, token, {})
    assert cancel.json()["status"] == "cancelled"
    late = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key, device_id, token,
                              {"payload_hash": action["payload_hash"]})
    assert late.status_code == 409
    assert (await db_session.scalars(select(Reminder))).all() == []


async def test_expired_approval_is_refused(client: AsyncClient, db_session) -> None:
    import uuid
    from datetime import datetime, timezone

    token, key, device_id = await _setup(client, "desk5@example.com")
    _override_llm([_pack_call()])
    action = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                 {"text": "pack for me"})).json()["pending_action"]
    stored = await db_session.get(PendingAction, uuid.UUID(action["id"]))
    stored.expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
    await db_session.commit()
    response = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key, device_id, token,
                                  {"payload_hash": action["payload_hash"]})
    assert response.status_code == 410


async def test_other_user_cannot_approve(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk6@example.com")
    _override_llm([_pack_call()])
    action = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                 {"text": "pack for me"})).json()["pending_action"]
    token2, key2, device2 = await _signup_login_and_register_device(client, "intruder@example.com")
    response = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key2, device2, token2,
                                  {"payload_hash": action["payload_hash"]})
    assert response.status_code == 404


async def test_guardian_refuses_payment_without_calling_the_model(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk7@example.com")
    fake = _override_llm([])  # any model call would raise IndexError
    response = await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                  {"text": "Pay my visa fine now"})
    assert response.status_code == 200
    body = response.json()
    assert "can't make payments" in body["reply"]
    assert fake.calls == []
    assert any(s["kind"] == "refused" for s in body["trace"])


async def test_model_failure_degrades_gracefully(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk8@example.com")

    class BrokenLLM(ScriptedLLM):
        async def complete(self, **kwargs):
            raise RuntimeError("provider down")

    app.dependency_overrides[get_llm_provider] = lambda: BrokenLLM([])
    response = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "what's due?"})
    assert response.status_code == 200
    assert "Nothing was changed" in response.json()["reply"]
    assert any(s["kind"] == "model_error" for s in response.json()["trace"])


async def test_unknown_member_is_reported_back_to_the_model(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk9@example.com")
    fake = _override_llm([_pack_call("Zed"), LLMResponse(text="I couldn't find Zed.", tool_calls=[])])
    body = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "pack for Zed"})).json()
    assert body["pending_action_id"] is None
    assert body["reply"] == "I couldn't find Zed."
    assert fake.calls[1][-1].tool_response["error"] == "member_not_found"


async def test_short_term_memory_carries_previous_turns(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk10@example.com")
    _override_llm([LLMResponse(text="Your visa is due in 26 days.", tool_calls=[])])
    await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "How am I doing?"})
    fake = _override_llm([LLMResponse(text="OK.", tool_calls=[])])
    await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "And my passport?"})
    texts = [t.text for t in fake.calls[0]]
    assert texts == ["How am I doing?", "Your visa is due in 26 days.", "And my passport?"]


async def test_seed_is_idempotent_and_requires_signature(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk11@example.com")
    again = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    assert again.json()["created"] is False
    unsigned = await client.post("/api/v1/compliance/demo/seed", headers={"Authorization": f"Bearer {token}"})
    assert unsigned.status_code == 401

    overview = (await client.get("/api/v1/compliance/overview", headers={"Authorization": f"Bearer {token}"})).json()
    assert overview["household"]["synthetic"] is True
    assert overview["members"][0]["severity"] == "expired"

    briefing = (await client.get("/api/v1/compliance/briefing", headers={"Authorization": f"Bearer {token}"})).json()
    assert briefing["alerts"][0]["status"] == "expired"
    assert "Adam Haddad" in briefing["sentence"]


async def test_document_extract_and_save(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "desk12@example.com")

    class FakeVision:
        def __init__(self, raw):
            self.raw = raw

        async def extract_json(self, **kwargs):
            return self.raw

    image = base64.b64encode(b"\xff\xd8fake-jpeg-bytes-for-test").decode()
    app.dependency_overrides[get_llm_provider] = lambda: FakeVision(
        {"doc_type": "passport", "readable": True, "quality_issues": ["glare"], "confidence": 0.7,
         "expiry_date": "2027-01-01"})
    retake = (await _post_signed(client, "/api/v1/compliance/documents/extract", key, device_id, token,
                                 {"image_base64": image})).json()
    assert retake["status"] == "retake"

    app.dependency_overrides[get_llm_provider] = lambda: FakeVision(
        {"doc_type": "passport", "full_name": "New Hire", "document_number": "P999", "readable": True,
         "quality_issues": [], "confidence": 0.95, "issue_date": "2022-02-01", "expiry_date": "2027-02-01"})
    read = (await _post_signed(client, "/api/v1/compliance/documents/extract", key, device_id, token,
                               {"image_base64": image})).json()
    assert read["status"] == "ok"

    saved = await _post_signed(client, "/api/v1/compliance/documents", key, device_id, token, {
        "member_name": read["full_name"], "doc_type": read["doc_type"], "number": read["document_number"],
        "issue_date": read["issue_date"], "expiry_date": read["expiry_date"], "source": "scan"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["member"] == "New Hire"

    bad = await _post_signed(client, "/api/v1/compliance/documents", key, device_id, token, {
        "member_name": "X", "doc_type": "labour_card", "expiry_date": "2027-01-01"})
    assert bad.status_code == 422


def test_raw_p1363_signature_from_browsers_is_accepted() -> None:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    from app.security.signing import verify_signature

    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    r, s = decode_dss_signature(key.sign(b"msg", ec.ECDSA(hashes.SHA256())))
    raw = base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()
    assert verify_signature(pubkey_pem=pem, signature_b64=raw, signing_string="msg")
    assert not verify_signature(pubkey_pem=pem, signature_b64=raw, signing_string="other")


async def test_pack_can_be_approved_from_owners_second_device(client: AsyncClient) -> None:
    from tests.signing_helper import make_device_keypair

    token, key, device_id = await _setup(client, "desk13@example.com")
    _override_llm([_pack_call()])
    action = (await _post_signed(client, "/api/v1/agent/message", key, device_id, token,
                                 {"text": "pack for me"})).json()["pending_action"]
    phone_key, phone_pem = make_device_keypair()
    phone = await client.post("/api/v1/devices", json={"name": "Phone", "platform": "android", "identity_pubkey": phone_pem,
                                                        "integrity_token": "tok"}, headers={"Authorization": f"Bearer {token}"})
    phone_id = phone.json()["device"]["id"]
    ok = await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", phone_key, phone_id, token,
                            {"payload_hash": action["payload_hash"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["trace"][0]["detail"]["device_id"] == phone_id


# --------------------------------------------------------------------------- MCP


async def _mcp(client: AsyncClient, token: str, method: str, params: dict | None = None, msg_id: int = 1):
    body = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        body["params"] = params
    return await client.post("/mcp", json=body, headers={"Authorization": f"Bearer {token}"})


async def test_mcp_lists_tools_reads_and_only_proposes(client: AsyncClient, db_session) -> None:
    token, key, device_id = await _setup(client, "mcp1@example.com")
    mcp_token = (await _post_signed(client, "/api/v1/compliance/mcp-token", key, device_id, token, {})).json()["token"]

    init = (await _mcp(client, mcp_token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                          "clientInfo": {"name": "test", "version": "1"}})).json()
    assert init["result"]["protocolVersion"] == "2025-06-18"
    notified = await client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                                 headers={"Authorization": f"Bearer {mcp_token}"})
    assert notified.status_code == 202

    names = [t["name"] for t in (await _mcp(client, mcp_token, "tools/list")).json()["result"]["tools"]]
    assert names == ["compliance_overview", "renewal_plan", "prepare_renewal_pack", "action_status", "family_outlook"]
    assert "reminder_delete" not in names

    overview = (await _mcp(client, mcp_token, "tools/call", {"name": "compliance_overview", "arguments": {}})).json()
    assert overview["result"]["isError"] is False
    assert "Adam Haddad" in overview["result"]["content"][0]["text"]

    # The whole family's order, the same as Home's "SPIDY caught this": step 1 names both people.
    order = json.loads(overview["result"]["content"][0]["text"])["renewal_order"]
    assert [[(r["name"].split()[0], r["type"]) for r in step["renewals"]] for step in order] == [
        [("Adam", "passport"), ("Omar", "health insurance")],
        [("Omar", "residence visa")],
        [("Adam", "residence visa"), ("Omar", "Emirates ID")],
        [("Adam", "Emirates ID")],
    ]
    assert [step["can_start"] for step in order] == ["now", "after step 1", "after step 2", "after step 3"]

    proposed = (await _mcp(client, mcp_token, "tools/call",
                           {"name": "prepare_renewal_pack", "arguments": {"member": "me"}})).json()
    import json as jsonlib
    payload = jsonlib.loads(proposed["result"]["content"][0]["text"])
    assert payload["status"] == "awaiting_owner_approval"
    assert (await db_session.scalars(select(Reminder))).all() == []  # nothing executed

    hidden = (await _mcp(client, mcp_token, "tools/call",
                         {"name": "reminder_delete", "arguments": {"reminder_id": "x"}})).json()
    assert hidden["result"]["isError"] is True

    # Owner approves on their device; the MCP client then sees the outcome.
    ok = await _post_signed(client, f"/api/v1/actions/{payload['action_id']}/authorize", key, device_id, token,
                            {"payload_hash": payload["payload_hash"]})
    assert ok.status_code == 200
    status_call = (await _mcp(client, mcp_token, "tools/call",
                              {"name": "action_status", "arguments": {"action_id": payload["action_id"]}})).json()
    assert '"executed"' in status_call["result"]["content"][0]["text"]


async def test_mcp_family_outlook_reads_and_changes_nothing(client: AsyncClient, db_session) -> None:
    """W84: the outlook over MCP: renewals without numbers, dated tasks, and what
    SPIDY noticed only with the person's consent. It writes nothing but the trace."""
    import json as jsonlib

    from app.db.models.household import Insight, Task

    token, key, device_id = await _setup(client, "mcp-outlook@example.com")
    mcp_token = (await _post_signed(client, "/api/v1/compliance/mcp-token", key, device_id, token, {})).json()["token"]

    async def outlook(args: dict) -> dict:
        r = (await _mcp(client, mcp_token, "tools/call", {"name": "family_outlook", "arguments": args})).json()
        return {**jsonlib.loads(r["result"]["content"][0]["text"]), "is_error": r["result"]["isError"]}

    tasks_before = len((await db_session.scalars(select(Task))).all())
    first = await outlook({})
    assert first["is_error"] is False and first["synthetic_demo_data"] is True and first["days"] == 60
    assert any(r["member"] == "Adam Haddad" and r["document"] == "passport" and r["days_left"] < 0 for r in first["renewals"])
    assert "DEMO-" not in jsonlib.dumps(first)  # never a document number
    assert any(t["title"].startswith("Electricity and water bill") for t in first["coming_up"])
    assert str(first["spidy_noticed"]).startswith("off")

    from tests.test_household import Owner

    me = Owner(client, token, key, device_id, None)
    assert (await me.send("PUT", "/api/v1/me/consents/learning", {"granted": True})).status_code == 200
    on = await outlook({"days": 30})
    assert {n["pattern"] for n in on["spidy_noticed"]} == {"repeating_bill", "late_payment", "renewal_lead"}
    assert (await db_session.scalars(select(Insight))).all() == []  # read-only: nothing stored
    assert len((await db_session.scalars(select(Task))).all()) == tasks_before
    assert (await outlook({"days": 0}))["is_error"] is True and (await outlook({"days": "60"}))["is_error"] is True


async def test_mcp_rejects_normal_access_tokens_and_garbage(client: AsyncClient) -> None:
    token, key, device_id = await _setup(client, "mcp2@example.com")
    assert (await _mcp(client, token, "tools/list")).status_code == 401  # access token isn't an MCP token
    assert (await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})).status_code == 401
    mcp_token = (await _post_signed(client, "/api/v1/compliance/mcp-token", key, device_id, token, {})).json()["token"]
    # ...and an MCP token can't call the normal API.
    assert (await client.get("/api/v1/compliance/overview", headers={"Authorization": f"Bearer {mcp_token}"})).status_code == 401
    unknown = (await _mcp(client, mcp_token, "resources/list")).json()
    assert unknown["error"]["code"] == -32601


def test_retry_delay_reads_google_retry_info_and_caps_it() -> None:
    import httpx

    from app.providers.gemini import _retry_delay_seconds

    body = '{"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "3s"}]}}'
    assert _retry_delay_seconds(httpx.Response(429, text=body)) == 3.0
    assert _retry_delay_seconds(httpx.Response(429, text='{"retryDelay": "40s"}')) == 8.0
    assert _retry_delay_seconds(httpx.Response(429, headers={"retry-after": "1"})) == 1.0
    assert _retry_delay_seconds(httpx.Response(503, text="")) == 2.0


def test_reader_retakes_when_an_essential_field_is_partly_hidden() -> None:
    result = validate_extraction(
        {"doc_type": "emirates_id", "full_name": "Rohan Mehta", "document_number": "784-1990-1234567-1",
         "expiry_date": "2026-12-03", "readable": True, "quality_issues": [], "obscured_fields": ["document_number"],
         "confidence": 0.95},
        TODAY,
    )
    assert result.status == "retake"
    assert "fields_obscured" in result.issues
    assert "glare" in result.advice.lower()
