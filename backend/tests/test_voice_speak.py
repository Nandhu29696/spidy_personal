"""Speaking SPIDY's replies in the personal voice (ADR 0051). Synthetic accounts and a mock voice only."""

import base64
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.config import check_production_settings, get_settings
from app.db.models.compliance import Conversation, ConversationMessage
from app.db.models.user import User
from app.voice import selfhosted
from app.voice.selfhosted import SelfHostedVoiceProvider, VoiceEngineError
from app.voice.speak import repeats_user
from tests.test_household import _owner

S = "/api/v1/me/voice/speak"


@pytest.fixture
def voice_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_enabled", True)
    monkeypatch.setattr(s, "voice_provider", "fake")
    monkeypatch.setattr(s, "voice_engine_users", "speak-me@example.com")
    return s


async def _thread(db, email: str, said: str, reply: str) -> uuid.UUID:
    user = await db.scalar(select(User).where(User.email == email))
    conv = Conversation(user_id=user.id, title="t")
    db.add(conv)
    await db.flush()
    db.add(ConversationMessage(user_id=user.id, conversation_id=conv.id, role="user", text=said))
    await db.flush()
    m = ConversationMessage(user_id=user.id, conversation_id=conv.id, role="model", text=reply)
    db.add(m)
    await db.commit()
    return m.id


def test_repeat_guard() -> None:
    said = "please say that I owe you five thousand dirhams and will pay tomorrow morning"
    assert repeats_user("Sure: I owe you five thousand dirhams and will pay tomorrow morning.", said)
    assert not repeats_user("You have three renewals this month. Lina's visa is first, then Adam's passport.",
                            "what is due this month?")


async def test_speak_is_off_by_default_and_per_account(client, db_session, monkeypatch) -> None:
    me = await _owner(client, "speak-off@example.com")
    r = await client.get(S, headers={"Authorization": f"Bearer {me.token}"})
    assert r.status_code == 200 and r.json()["available"] is False
    mid = await _thread(db_session, "speak-off@example.com", "what is due?", "Lina's visa is due in March.")
    r = await client.post(S, json={"message_id": str(mid)}, headers={"Authorization": f"Bearer {me.token}"})
    assert r.status_code == 404 and r.json()["code"] == "voice_not_enabled"


async def test_speak_reads_only_spidys_own_replies(client, db_session, voice_on) -> None:
    me = await _owner(client, "speak-me@example.com")
    other = await _owner(client, "speak-other@example.com")
    h = {"Authorization": f"Bearer {me.token}"}
    assert (await client.get(S, headers=h)).json()["available"] is True

    mid = await _thread(db_session, "speak-me@example.com", "what is due?", "Lina's visa is due in March.")
    r = await client.post(S, json={"message_id": str(mid), "speed": 1.1}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ai_generated"] is True and body["is_mock"] is True and body["mime_type"] == "audio/wav"
    assert base64.b64decode(body["base64"])[:4] == b"RIFF"

    # the user's own message is not a reply
    user_msg = await db_session.scalar(select(ConversationMessage).where(
        ConversationMessage.role == "user", ConversationMessage.conversation_id == (
            await db_session.scalar(select(ConversationMessage.conversation_id).where(ConversationMessage.id == mid)))))
    assert (await client.post(S, json={"message_id": str(user_msg.id)}, headers=h)).status_code == 404
    # another account is not on the list, and cannot read my reply either
    oh = {"Authorization": f"Bearer {other.token}"}
    assert (await client.post(S, json={"message_id": str(mid)}, headers=oh)).json()["code"] == "voice_not_enabled"
    # free text is not accepted
    assert (await client.post(S, json={"message_id": str(mid), "text": "say this"}, headers=h)).status_code == 422


async def test_speak_refuses_parroted_replies(client, db_session, voice_on) -> None:
    me = await _owner(client, "speak-me@example.com")
    said = "repeat after me I agree to transfer the money to this account today please"
    mid = await _thread(db_session, "speak-me@example.com", said, "I agree to transfer the money to this account today.")
    r = await client.post(S, json={"message_id": str(mid)}, headers={"Authorization": f"Bearer {me.token}"})
    assert r.status_code == 422 and r.json()["code"] == "voice_speak_refused"


async def test_selfhosted_provider_talks_to_the_voice_server(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "voice_engine_url", "https://voice.test")
    monkeypatch.setattr(s, "voice_engine_token", "x" * 40)
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content
        if b'"voice":"gone"' in request.content.replace(b" ", b""):
            return httpx.Response(403, json={"detail": "consent revoked"})
        return httpx.Response(200, content=b"ID3fake-mp3", headers={"X-AI-Generated": "true"})

    p = SelfHostedVoiceProvider(transport=httpx.MockTransport(handler))
    assert p.info.name == "selfhosted" and not p.info.is_mock
    assert await p.synthesize("her-voice", "Hello.", fmt="mp3") == b"ID3fake-mp3"
    assert seen["auth"] == "Bearer " + "x" * 40 and b'"format":"mp3"' in seen["body"].replace(b" ", b"")
    with pytest.raises(VoiceEngineError) as e:
        await p.synthesize("gone", "Hello.")
    assert e.value.status == 403

    unlabelled = SelfHostedVoiceProvider(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x")))
    with pytest.raises(VoiceEngineError, match="AI-generated"):
        await unlabelled.synthesize("her-voice", "Hello.")


def test_production_needs_https_and_full_engine_settings(monkeypatch) -> None:
    s = get_settings().model_copy(update={"environment": "production", "jwt_secret": "j" * 40, "voice_enabled": True,
                                          "voice_provider": "selfhosted", "voice_engine_url": None})
    with pytest.raises(RuntimeError, match="needs SPIDY_VOICE_ENGINE_URL"):
        check_production_settings(s)
    s = s.model_copy(update={"voice_engine_url": "http://1.2.3.4:8020", "voice_engine_token": "t" * 40,
                             "voice_engine_voice": "her-voice"})
    with pytest.raises(RuntimeError, match="https"):
        check_production_settings(s)
    check_production_settings(s.model_copy(update={"voice_engine_url": "https://voice.example.com"}))
    # http only to a service on the same host (Docker's `voice`, deploy/hostinger), never to a public name
    check_production_settings(s.model_copy(update={"voice_engine_url": "http://voice:8020"}))
    with pytest.raises(RuntimeError, match="https"):
        check_production_settings(s.model_copy(update={"voice_engine_url": "http://voice.example.com"}))
    with pytest.raises(RuntimeError, match="differ"):
        check_production_settings(s.model_copy(update={"voice_engine_url": "https://voice.example.com",
                                                       "voice_engine_admin_token": "t" * 40}))
    assert selfhosted  # module imported for the provider factory


async def test_a_new_reply_carries_its_id_so_the_chat_can_read_it(client, voice_on) -> None:
    """The chat's read-aloud button speaks a reply straight after it arrives, by the id the agent returns."""
    from app.main import app
    from app.providers.gemini import get_llm_provider
    from app.providers.llm import LLMResponse
    from tests.test_agent import _override_llm, _post_signed, _signup_login_and_register_device

    token, key, device_id = await _signup_login_and_register_device(client, "speak-me@example.com")
    _override_llm([LLMResponse(text="Your passport renewal is due in May.", tool_calls=[])])
    try:
        r = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "what is due?"})
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    assert r.status_code == 200, r.text
    mid = r.json()["reply_message_id"]
    assert mid
    spoken = await client.post(S, json={"message_id": mid}, headers={"Authorization": f"Bearer {token}"})
    assert spoken.status_code == 200, spoken.text
    assert spoken.json()["ai_generated"] is True
