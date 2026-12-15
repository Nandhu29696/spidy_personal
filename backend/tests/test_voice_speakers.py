"""Training a consenting speaker's voice from the app (ADR 0052).
MOCK voice server (FakeEngineAdmin) and synthetic audio only: no real voice is used."""

import base64
import json
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.voice import VoiceSpeaker, VoiceSpeakerTake
from app.voice import engine_admin, speak
from app.voice.engine_admin import EngineAdminError, HttpEngineAdmin
from app.voice.fake import FakeVoiceProvider
from tests.test_household import _owner
from tests.test_voice import tone_with_pauses, wav_b64
from tests.test_voice_speak import _thread

SP = "/api/v1/me/voice/speakers"
EMAIL = "speaker-owner@example.com"


@pytest.fixture
def training_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_enabled", True)
    monkeypatch.setattr(s, "voice_provider", "fake")
    monkeypatch.setattr(s, "voice_engine_users", f"{EMAIL},second@example.com")
    engine_admin._fake.cache_clear()
    provider = FakeVoiceProvider()
    monkeypatch.setattr(speak, "get_voice_provider", lambda: provider)
    monkeypatch.setattr("app.voice.speakers.get_voice_provider", lambda: provider)
    yield provider
    engine_admin._fake.cache_clear()


def clip(hz: int = 220, seconds: float = 4.0) -> dict:
    return {"mime_type": "audio/wav", "base64": wav_b64(tone_with_pauses(seconds, hz=hz))}


def speaker_body(**over) -> dict:
    body = {"display_name": "Her voice", "full_name": "Test Speaker", "relationship": "partner", "language": "en",
            "attest": True, "consent": clip(200)}
    body.update(over)
    return body


async def test_off_unless_turned_on_for_the_account(client) -> None:
    me = await _owner(client, "speaker-off@example.com")
    assert (await me.get(f"{SP}/options")).json() == {"available": False}
    r = await me.send("POST", SP, speaker_body())
    assert r.status_code == 404 and r.json()["code"] == "voice_not_enabled"


async def test_from_consent_to_a_voice_that_reads_replies(client, db_session, training_on) -> None:
    me = await _owner(client, EMAIL)
    opts = (await me.get(f"{SP}/options")).json()
    assert opts["available"] and opts["is_mock"] and opts["routes"][0]["route"] == "fake"
    assert "{full_name}" in opts["consent"]["spoken_line"] and opts["script"]["en"]

    # the owner must attest she agreed; the consent clip must be usable audio
    assert (await me.send("POST", SP, speaker_body(attest=False))).status_code == 422
    bad = await me.send("POST", SP, speaker_body(consent={"mime_type": "audio/wav",
                                                          "base64": wav_b64([0] * 48_000 * 4)}))
    assert bad.status_code == 422 and bad.json()["code"] == "recording_unusable"

    made = await me.send("POST", SP, speaker_body())
    assert made.status_code == 201, made.text
    sid = made.json()["id"]
    assert made.json()["state"] == "collecting" and made.json()["takes"] == 0

    # too little audio to train yet
    first = await me.send("POST", f"{SP}/{sid}/takes", {"script_line_id": opts["script"]["en"][0]["id"],
                                                        "audio": clip(230)})
    assert first.status_code == 201, first.text
    assert (await me.send("POST", f"{SP}/{sid}/takes", {"audio": clip(230)})).json()["code"] == "recording_duplicate"
    early = await me.send("POST", f"{SP}/{sid}/train", {"route": "fake"})
    assert early.status_code == 409 and early.json()["code"] == "voice_needs_more_audio"
    for hz in (240, 250):
        assert (await me.send("POST", f"{SP}/{sid}/takes", {"audio": clip(hz)})).status_code == 201
    assert (await me.send("POST", f"{SP}/{sid}/train", {"route": "piper"})).json()["code"] == "voice_route_unavailable"

    started = await me.send("POST", f"{SP}/{sid}/train", {"route": "fake"})
    assert started.status_code == 202 and started.json()["state"] == "training"
    assert (await me.send("POST", f"{SP}/{sid}/takes", {"audio": clip(260)})).json()["code"] == "voice_training"
    done = (await me.get(f"{SP}/{sid}/job")).json()
    assert done["state"] == "ready" and done["active"] is True and done["job"]["state"] == "succeeded"

    heard = (await me.send("POST", f"{SP}/{sid}/preview", {})).json()
    assert heard["ai_generated"] and base64.b64decode(heard["base64"])[:4] == b"RIFF"

    # SPIDY's replies are now read in her trained voice
    row = await db_session.scalar(select(VoiceSpeaker).where(VoiceSpeaker.id == uuid.UUID(sid)))
    mid = await _thread(db_session, EMAIL, "what is due?", "Lina's visa is due in March.")
    r = await client.post("/api/v1/me/voice/speak", json={"message_id": str(mid)}, headers=me.auth)
    assert r.status_code == 200, r.text
    assert training_on.calls[-1][1] == row.engine_voice == f"{row.engine_speaker}-fake"

    # removing her voice withdraws consent on the voice server and forgets her name here
    gone = await me.send("DELETE", f"{SP}/{sid}")
    assert gone.status_code == 200 and gone.json()["voices_removed"] == 1
    assert ("revoke", row.engine_speaker, True) in engine_admin._fake().calls
    await db_session.refresh(row)
    assert row.state == "removed" and row.full_name == "" and row.active is False
    assert not (await db_session.scalars(select(VoiceSpeakerTake).where(VoiceSpeakerTake.speaker_id == row.id))).all()
    assert (await me.get(SP)).json() == []
    await client.post("/api/v1/me/voice/speak", json={"message_id": str(mid)}, headers=me.auth)
    assert training_on.calls[-1][1] == "fake-voice"  # back to the server's own voice


async def test_limits_and_isolation(client, training_on, monkeypatch) -> None:
    me = await _owner(client, EMAIL)
    other = await _owner(client, "second@example.com")
    ids = []
    for hz in (300, 310):
        r = await me.send("POST", SP, speaker_body(consent=clip(hz)))
        assert r.status_code == 201
        ids.append(r.json()["id"])
    third = await me.send("POST", SP, speaker_body(consent=clip(320)))
    assert third.status_code == 409 and third.json()["code"] == "voice_speaker_limit"
    # another account cannot see or change my speakers
    assert (await other.get(f"{SP}/{ids[0]}")).status_code == 404
    assert (await other.send("DELETE", f"{SP}/{ids[0]}")).status_code == 404
    assert (await other.get(SP)).json() == []
    # a voice that is not trained cannot be used or previewed
    assert (await me.send("POST", f"{SP}/{ids[0]}/use")).json()["code"] == "voice_not_ready"
    assert (await me.send("POST", f"{SP}/{ids[0]}/preview", {})).json()["code"] == "voice_not_ready"


async def test_cross_border_server_needs_the_owners_acceptance(client, training_on, monkeypatch) -> None:
    me = await _owner(client, EMAIL)
    monkeypatch.setattr(get_settings(), "voice_engine_cross_border", True)
    monkeypatch.setattr(engine_admin._fake(), "is_mock", False)
    r = await me.send("POST", SP, speaker_body())
    assert r.status_code == 422 and r.json()["code"] == "cross_border_required"
    assert (await me.send("POST", SP, speaker_body(accept_transfer=True))).status_code == 201


async def test_voice_server_refusing_the_consent_line(client, training_on, monkeypatch) -> None:
    me = await _owner(client, EMAIL)

    async def refuse(*a, **k):
        raise EngineAdminError("the recording does not match the consent line (score 0.1)", 422)

    monkeypatch.setattr(engine_admin._fake(), "create_speaker", refuse)
    r = await me.send("POST", SP, speaker_body())
    assert r.status_code == 422 and r.json()["code"] == "consent_not_heard"
    assert (await me.get(SP)).json() == []


async def test_http_admin_client(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "voice_engine_url", "https://voice.test")
    monkeypatch.setattr(s, "voice_engine_admin_token", "A" * 40)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["authorization"] == "Bearer " + "A" * 40
        if request.url.path == "/v1/admin/speakers":
            body = json.loads(request.content)
            assert body["speaker"] == "sabc" and base64.b64decode(body["consent_wav_b64"]) == b"RIFFxx"
            return httpx.Response(201, json={"speaker": "sabc", "record_sha256": "f" * 64, "consent_check": "passed"})
        if request.url.path.endswith("/train"):
            return httpx.Response(409, json={"detail": "fine-tuning needs an NVIDIA GPU on the voice server"})
        return httpx.Response(200, json={"id": "j1", "state": "running"})

    admin = HttpEngineAdmin(transport=httpx.MockTransport(handler))
    made = await admin.create_speaker("sabc", full_name="T", owner="O", relationship="partner", consent_wav=b"RIFFxx")
    assert made["consent_check"] == "passed"
    with pytest.raises(EngineAdminError) as e:
        await admin.train("sabc", route="piper", voice="v", language="en")
    assert e.value.status == 409 and "GPU" in str(e.value)
    assert (await admin.job("j1"))["state"] == "running"
    assert [r.url.path for r in seen] == ["/v1/admin/speakers", "/v1/admin/speakers/sabc/train", "/v1/admin/jobs/j1"]
