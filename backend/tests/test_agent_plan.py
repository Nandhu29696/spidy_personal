"""The agent keeps working after a proposal (several approvals in one turn, the plan kept), and every approved
action is read back before SPIDY calls it checked. Scripted model; synthetic Haddad family."""

import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.agent import arabic
from app.db.models.reminder import Reminder
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm, _post_signed
from tests.test_compliance import _setup

WAITING = arabic.fixed("waiting_list", "en")


def _pack(member: str, call_id: str) -> ToolCall:
    return ToolCall(call_id=call_id, name="prepare_renewal_pack", args={"member": member})


async def _ask(client, auth, text: str):
    token, key, device_id = auth
    response = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": text})
    assert response.status_code == 200, response.text
    return response.json()


async def _approve(client, auth, action: dict):
    token, key, device_id = auth
    return await _post_signed(client, f"/api/v1/actions/{action['id']}/authorize", key, device_id, token,
                              {"payload_hash": action["payload_hash"]})


async def test_two_packs_in_one_turn_keep_the_plan_and_list_both(client: AsyncClient, db_session) -> None:
    auth = await _setup(client, "plan1@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="o", name="compliance_overview", args={})]),
        LLMResponse(text=None, tool_calls=[_pack("Adam", "a"), _pack("me", "b")]),
        LLMResponse(text="First Adam: his passport has expired. Then your own renewals.", tool_calls=[]),
    ])
    body = await _ask(client, auth, "Review the family's renewals and set reminders")

    actions = body["pending_actions"]
    assert len(actions) == 2 and len({a["id"] for a in actions}) == 2
    assert body["pending_action"]["id"] == actions[0]["id"]  # older clients still get the first
    assert all(a["status"] == "pending" and len(a["payload_hash"]) == 64 for a in actions)
    # The model's plan is kept, then the exact list written by code.
    assert body["reply"].startswith("First Adam: his passport has expired.")
    assert WAITING in body["reply"]
    for action in actions:
        assert action["spoken_summary"] in body["reply"]
    # The model was told each pack is waiting, not done, and was asked once more for the plan.
    told = [t.tool_response for t in fake.calls[2] if t.role == "tool" and t.tool_name == "prepare_renewal_pack"]
    assert [r["status"] for r in told] == ["waiting_for_approval", "waiting_for_approval"]
    kinds = [s["kind"] for s in body["trace"]]
    assert kinds.count("approval_requested") == 2 and kinds[-1] == "replied"
    assert (await db_session.scalars(select(Reminder))).all() == []  # nothing ran before approval


async def test_proposals_survive_a_model_failure_after_them(client: AsyncClient) -> None:
    auth = await _setup(client, "plan2@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")])])  # no further reply scripted
    body = await _ask(client, auth, "Sort out my renewals, then tell me about them")  # more than the pack: the model answers
    assert len(body["pending_actions"]) == 1
    assert body["reply"].startswith(WAITING)  # not "please rephrase": the approval stands
    assert arabic.fixed("model_error", "en") not in body["reply"]


async def test_at_most_five_approvals_per_turn(client: AsyncClient) -> None:
    auth = await _setup(client, "plan3@example.com")
    calls = [ToolCall(call_id=f"t{i}", name="task_create", args={"title": f"Library book {i}", "member": "Adam"})
             for i in range(7)]
    fake = _override_llm([LLMResponse(text=None, tool_calls=calls), LLMResponse(text="Added for Adam.", tool_calls=[])])
    body = await _ask(client, auth, "Add seven tasks for Adam")
    assert len(body["pending_actions"]) == 5
    refused = [t.tool_response for t in fake.calls[1] if t.role == "tool" and t.tool_response.get("error")]
    assert [r["error"] for r in refused] == ["too_many_approvals", "too_many_approvals"]


async def test_same_proposal_twice_is_one_approval(client: AsyncClient) -> None:
    auth = await _setup(client, "plan4@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a"), _pack("me", "b")]),
                   LLMResponse(text="Your pack is ready.", tool_calls=[])])
    body = await _ask(client, auth, "Sort out my renewals")
    assert len(body["pending_actions"]) == 1
    assert body["reply"].count("• ") == 1


async def test_approved_pack_is_read_back_and_verified(client: AsyncClient) -> None:
    auth = await _setup(client, "plan5@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Ready.", tool_calls=[])])
    action = (await _ask(client, auth, "Sort out my renewals"))["pending_action"]
    ok = await _approve(client, auth, action)
    assert ok.status_code == 200, ok.text
    out = ok.json()
    assert out["action"]["status"] == "executed"
    check = out["action"]["result"]["verification"]
    assert check["status"] == "verified" and "problems" not in check
    assert any(s["kind"] == "verified" and s["agent"] == "guardian" for s in out["trace"])


async def test_missing_reminder_is_reported_unverified(client: AsyncClient, db_session, monkeypatch) -> None:
    """If a reminder the tool reported is not there on read-back, SPIDY must not call it done."""
    from app.compliance import service as compliance_service

    real = compliance_service.execute_pack

    async def loses_one(db, user_id, pack):
        result = await real(db, user_id, pack)
        result["reminder_ids"] = result["reminder_ids"][:-1] + [str(uuid.uuid4())]
        return result

    monkeypatch.setattr(compliance_service, "execute_pack", loses_one)
    auth = await _setup(client, "plan6@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), LLMResponse(text="Ready.", tool_calls=[])])
    action = (await _ask(client, auth, "Sort out my renewals"))["pending_action"]
    out = (await _approve(client, auth, action)).json()
    check = out["action"]["result"]["verification"]
    assert check["status"] == "unverified" and any("not found" in p for p in check["problems"])
    assert "couldn't confirm" in out["result_spoken_hint"]
    assert any(s["kind"] == "unverified" for s in out["trace"])


async def test_approved_task_is_read_back(client: AsyncClient) -> None:
    auth = await _setup(client, "plan7@example.com")
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="t", name="task_create",
                                                    args={"title": "Return library book", "member": "Adam"})]),
        LLMResponse(text="Waiting for your confirm.", tool_calls=[]),
    ])
    action = (await _ask(client, auth, "Add a task for Adam"))["pending_action"]
    out = (await _approve(client, auth, action)).json()
    assert out["action"]["result"]["verification"]["status"] == "verified"
