import uuid

from httpx import AsyncClient

from app.main import app
from app.providers.gemini import get_llm_provider
from app.providers.llm import ConversationTurn, LLMResponse, ToolCall, ToolDeclaration
from tests.signing_helper import make_device_keypair, sign_headers


class ScriptedLLM:
    """Fake LLMProvider (Depends override) that returns a scripted sequence
    of responses, one per call to `complete` -- mirrors FakeGoogleOAuthClient
    in tests/test_oauth_google.py."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = responses
        self.calls: list[list[ConversationTurn]] = []
        self.system_prompts: list[str] = []

    async def complete(
        self, *, system_prompt: str, history: list[ConversationTurn], tools: list[ToolDeclaration]
    ) -> LLMResponse:
        self.calls.append(history)
        self.system_prompts.append(system_prompt)
        return self._responses[len(self.calls) - 1]


def _override_llm(responses: list[LLMResponse]) -> ScriptedLLM:
    fake = ScriptedLLM(responses)
    app.dependency_overrides[get_llm_provider] = lambda: fake
    return fake


async def _signup_login_and_register_device(client: AsyncClient, email: str):
    await client.post("/api/v1/auth/signup", json={"email": email, "password": "correct horse battery"})
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct horse battery"})
    access_token = login.json()["access_token"]

    private_key, pubkey_pem = make_device_keypair()
    register = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem, "integrity_token": "tok"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    device_id = register.json()["device"]["id"]
    return access_token, private_key, device_id


async def _post_signed(client, path, private_key, device_id, access_token, json_body):
    import json as jsonlib

    body = jsonlib.dumps(json_body).encode("utf-8")
    headers = sign_headers(private_key, device_id=device_id, method="POST", path=path, body=body)
    headers["Authorization"] = f"Bearer {access_token}"
    headers["Content-Type"] = "application/json"
    return await client.post(path, content=body, headers=headers)


async def test_agent_answers_without_a_tool_call(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "agent1@example.com")
    _override_llm([LLMResponse(text="Hello there.", tool_calls=[])])

    response = await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "hi"}
    )
    assert response.status_code == 200
    assert response.json()["reply"] == "Hello there."
    assert response.json()["pending_action_id"] is None


async def test_agent_executes_level0_tool_then_returns_final_phrasing(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "agent2@example.com")
    fake = _override_llm(
        [
            LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="datetime_now", args={})]),
            LLMResponse(text="It's currently that time.", tool_calls=[]),
        ]
    )

    response = await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "what time is it"}
    )
    assert response.status_code == 200
    assert response.json()["reply"] == "It's currently that time."
    # Second LLM call's history includes the tool's result, not just the raw question.
    assert len(fake.calls) == 2
    assert fake.calls[1][-1].role == "tool"
    assert fake.calls[1][-1].tool_name == "datetime_now"


async def test_agent_level3_tool_creates_pending_action_without_executing(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "agent3@example.com")

    _override_llm(
        [LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="reminder_create", args={
            "title": "Buy milk", "due_at": "2030-01-01T10:00:00+00:00",
        })]), LLMResponse(text="Reminder created.", tool_calls=[])]
    )
    create_response = await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "remind me to buy milk"}
    )
    assert create_response.status_code == 200

    # Look up the created reminder id through the test DB session isn't
    # exposed here, so ask the agent to "delete" via a scripted tool_call
    # instead, using a fabricated id path exercised through the pending-action
    # flow -- what matters is that the delete is NOT executed synchronously.
    _override_llm(
        [LLMResponse(text=None, tool_calls=[ToolCall(call_id="c2", name="reminder_delete", args={"reminder_id": "not-a-real-uuid"})])]
    )
    delete_response = await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "delete that reminder"}
    )
    assert delete_response.status_code == 200
    body = delete_response.json()
    assert body["pending_action_id"] is not None
    assert "Delete reminder" in body["reply"]


async def test_full_reminder_delete_confirmation_flow(client: AsyncClient, db_session) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "agent4@example.com")

    _override_llm(
        [
            LLMResponse(
                text=None,
                tool_calls=[
                    ToolCall(
                        call_id="c1",
                        name="reminder_create",
                        args={"title": "Buy milk", "due_at": "2030-01-01T10:00:00+00:00"},
                    )
                ],
            ),
            LLMResponse(text="Reminder created.", tool_calls=[]),
        ]
    )
    await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "remind me to buy milk"}
    )

    from sqlalchemy import select

    from app.db.models.reminder import Reminder

    reminder = (await db_session.scalars(select(Reminder))).first()
    assert reminder is not None
    assert reminder.status == "active"

    _override_llm(
        [
            LLMResponse(
                text=None,
                tool_calls=[ToolCall(call_id="c2", name="reminder_delete", args={"reminder_id": str(reminder.id)})],
            )
        ]
    )
    delete_response = await _post_signed(
        client, "/api/v1/agent/message", private_key, device_id, access_token, {"text": "delete it"}
    )
    action_id = delete_response.json()["pending_action_id"]
    assert action_id is not None

    # Not executed yet.
    await db_session.refresh(reminder)
    assert reminder.status == "active"

    authorize_response = await _post_signed(
        client, f"/api/v1/actions/{action_id}/authorize", private_key, device_id, access_token, {}
    )
    assert authorize_response.status_code == 200
    assert authorize_response.json()["action"]["status"] == "executed"

    await db_session.refresh(reminder)
    assert reminder.status == "deleted"


async def test_authorize_wrong_device_rejected(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "agent5@example.com")
    other_private_key, _ = make_device_keypair()

    fake_action_id = str(uuid.uuid4())
    headers = sign_headers(
        other_private_key, device_id=device_id, method="POST", path=f"/api/v1/actions/{fake_action_id}/cancel"
    )
    headers["Authorization"] = f"Bearer {access_token}"
    response = await client.post(f"/api/v1/actions/{fake_action_id}/cancel", headers=headers)
    # Signed with the wrong private key for this device_id -> signature check fails first.
    assert response.status_code == 401
