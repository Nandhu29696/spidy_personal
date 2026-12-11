"""Personal voice V1 and V2 (ADR 0025, ADR 0041, ADR 0042): the analyser, consent, profiles,
the store, takes of the script lines and their quality, the progress meter.
Synthetic audio and synthetic accounts only: no real voice is used (D-V2)."""

import base64
import math
import os
import random
import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models.voice import VoiceConsentRecord, VoiceKey, VoiceProfile, VoiceQualityReport, VoiceRecording
from app.household.service import build_export
from app.ops.data_key import rotate, verify
from app.security import fieldcrypt
from app.security.fieldcrypt import KeyRing, LocalKeyProvider
from app.voice import audio, recordings
from app.voice.audio import analyse, make_wav, read_wav
from app.voice.consent import STATEMENT
from app.voice.fake import FakeVoiceProvider
from app.voice.store import LocalEncryptedStore, REPOSITORY, open_sealed, voice_dek
from tests.test_data_key_rotation import _factory
from tests.test_household import _owner

V = "/api/v1/me/voice"
RATE = 48_000


# --------------------------------------------------------------------------- synthetic signals

def tone_with_pauses(seconds: float = 4.0, rate: int = RATE, amplitude: int = 6000, hz: int = 220) -> list[int]:
    rng = random.Random(7)
    out = []
    for i in range(int(seconds * rate)):
        on = (i / rate) % 0.75 < 0.5  # 0.5 s of tone, 0.25 s of near-silence
        hiss = rng.randint(-20, 20)
        out.append(int(amplitude * math.sin(2 * math.pi * hz * i / rate)) + hiss if on else hiss)
    return out


def wav_b64(samples, rate: int = RATE) -> str:
    return base64.b64encode(make_wav(samples, rate)).decode()


def verdict(samples, rate: int = RATE, *, min_seconds: float = 2.0, max_seconds: float = 20.0):
    return analyse(read_wav(make_wav(samples, rate)), min_seconds=min_seconds, max_seconds=max_seconds)


def test_the_analyser_on_generated_signals() -> None:
    good = verdict(tone_with_pauses())
    assert good.verdict == "accepted", good
    assert 0.5 < good.speech_ratio < 0.8 and good.snr_db > 30 and good.clipped_ratio == 0
    assert good.single_speaker is None  # not checked before V4

    silence = verdict([0] * RATE * 3)
    assert silence.verdict == "rejected" and {"too_quiet", "too_little_speech"} <= set(silence.reasons)

    rng = random.Random(1)
    noise = verdict([rng.randint(-3000, 3000) for _ in range(RATE * 3)])
    assert noise.verdict == "rejected" and "too_little_speech" in noise.reasons  # no louder stretches

    clipped = verdict([32767 if s > 0 else -32768 for s in tone_with_pauses()])
    assert "clipping" in clipped.reasons

    assert "too_short" in verdict(tone_with_pauses(1.0)).reasons
    assert "too_long" in verdict(tone_with_pauses(4.0), max_seconds=3).reasons
    low = tone_with_pauses(3.0, rate=8000)
    assert "low_sample_rate" in verdict(low, rate=8000).reasons

    with pytest.raises(audio.AudioUnreadable):
        read_wav(b"not a wav file at all")


async def test_the_fake_provider_is_a_labelled_mock() -> None:
    fake = FakeVoiceProvider()
    assert fake.info.is_mock and not fake.info.cross_border
    voice = await fake.create_voice("Test", [make_wav(tone_with_pauses(1.0))], tier="instant")
    pcm = read_wav(await fake.synthesize(voice, "Your visa expires soon."))
    assert pcm.duration_s > 0.5 and fake.calls[0][0] == "create_voice"
    await fake.delete_voice(voice)
    assert voice not in fake.voices


# --------------------------------------------------------------------------- the API

@pytest.fixture
def voice_on(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "voice_enabled", True)
    monkeypatch.setattr(settings, "voice_store_dir", str(tmp_path / "voice"))
    return tmp_path / "voice"


def consent_body(**over) -> dict:
    body = {"version": STATEMENT.version, "purpose": "voice_clone", "typed_name": "omar  HADDAD",
            "spoken": {"mime_type": "audio/wav", "base64": wav_b64(tone_with_pauses())}}
    body.update(over)
    return body


async def test_voice_is_off_unless_turned_on(client) -> None:
    me = await _owner(client, "voice-off@example.com")
    got = (await me.get(f"{V}/consent")).json()
    assert got["enabled"] is False and got["statement"]["version"] == STATEMENT.version and got["synthetic_only"]
    for method, path, body in (("POST", f"{V}/profiles", {"name": "x"}), ("POST", f"{V}/consent", consent_body())):
        r = await me.send(method, path, body)
        assert r.status_code == 404 and r.json()["code"] == "voice_not_enabled", r.text
    assert (await me.get(f"{V}/profiles")).json()["code"] == "voice_not_enabled"


async def test_consent_rules(client, db_session, voice_on) -> None:
    me = await _owner(client, "voice-consent@example.com")
    got = (await me.get(f"{V}/consent")).json()
    assert got["enabled"] and got["voice_clone"]["granted"] is False
    assert got["provider"]["name"] == "fake" and got["provider"]["is_mock"] is True

    async def refused(body, status, code):
        r = await me.send("POST", f"{V}/consent", body)
        assert r.status_code == status and r.json()["code"] == code, r.text
        return r.json()

    await refused(consent_body(version="voice-clone/0"), 422, "consent_version_stale")
    await refused(consent_body(typed_name="Lina Haddad"), 422, "consent_name_mismatch")
    await refused(consent_body(spoken=None), 422, "spoken_consent_required")
    bad = await refused(consent_body(spoken={"mime_type": "audio/wav", "base64": wav_b64([0] * RATE * 3)}),
                        422, "recording_unusable")
    assert "too_quiet" in bad["quality"]["reasons"]
    await refused(consent_body(spoken={"mime_type": "audio/wav", "base64": base64.b64encode(b"x" * 64).decode()}),
                  415, "unsupported_audio")
    await refused(consent_body(purpose="voice_clone_cross_border"), 409, "voice_consent_required")
    assert not (await db_session.scalars(select(VoiceConsentRecord))).all()  # nothing stored for a refusal

    given = await me.send("POST", f"{V}/consent", consent_body())
    assert given.status_code == 201, given.text
    assert (await me.get(f"{V}/consent")).json()["voice_clone"]["granted"] is True
    # The fake provider keeps nothing abroad, so the cross-border consent is not needed yet.
    await refused(consent_body(purpose="voice_clone_cross_border"), 422, "cross_border_not_needed")

    record = (await db_session.scalars(select(VoiceConsentRecord))).one()
    assert record.statement_sha256 == STATEMENT.sha256 and record.typed_name == "omar  HADDAD"
    assert record.ip_hash and len(record.ip_hash) == 64 and record.device_id is not None


async def test_the_spoken_clip_is_encrypted_and_never_in_a_row(client, db_session, voice_on) -> None:
    me = await _owner(client, "voice-store@example.com")
    clip = make_wav(tone_with_pauses())
    body = consent_body(spoken={"mime_type": "audio/wav", "base64": base64.b64encode(clip).decode()})
    assert (await me.send("POST", f"{V}/consent", body)).status_code == 201
    record = (await db_session.scalars(select(VoiceConsentRecord))).one()
    path = voice_on / record.spoken_object_key
    stored = path.read_bytes()
    assert b"RIFF" not in stored and b"WAVE" not in stored and clip[44:200] not in stored
    key_row = await db_session.get(VoiceKey, record.user_id)
    assert key_row is not None and key_row.dek_key_version == fieldcrypt.key_provider().key_version
    store = LocalEncryptedStore(voice_on)
    assert await store.get(db_session, record.user_id, record.spoken_object_key) == clip
    # Bound to its name and to its owner: moved or opened with another user's key, it does not open.
    other = os.urandom(32)  # any other key
    with pytest.raises(Exception):
        open_sealed(other, record.spoken_object_key, stored)
    with pytest.raises(Exception):
        open_sealed(await voice_dek(db_session, record.user_id), record.spoken_object_key + "x", stored)
    # No audio in any voice row: no row holds bytes but the wrapped key.
    for model in (VoiceConsentRecord, VoiceProfile):
        for row in (await db_session.scalars(select(model))).all():
            assert not any(isinstance(v, bytes) for v in vars(row).values())


def test_the_store_refuses_a_folder_in_the_repository() -> None:
    with pytest.raises(ValueError):
        LocalEncryptedStore(REPOSITORY / "voice_store")


async def test_profiles_need_consent_and_stay_their_owners(client, voice_on) -> None:
    me = await _owner(client, "voice-prof@example.com")
    other = await _owner(client, "voice-prof2@example.com")
    r = await me.send("POST", f"{V}/profiles", {"name": "My voice"})
    assert r.status_code == 409 and r.json()["code"] == "voice_consent_required"
    assert (await me.get(f"{V}/script")).json()["code"] == "voice_consent_required"
    assert (await me.send("POST", f"{V}/consent", consent_body())).status_code == 201

    script = (await me.get(f"{V}/script")).json()
    assert len(script["lines"]) >= 20 and {line["category"] for line in script["lines"]} == set(script["categories"])
    assert (await me.get(f"{V}/script", lang="ar")).json()["code"] == "script_language_unavailable"

    made = await me.send("POST", f"{V}/profiles", {"name": "My voice", "languages": ["en", "ar"]})
    assert made.status_code == 201, made.text
    profile = made.json()
    assert profile["state"] == "draft" and profile["languages"] == ["en", "ar"] and profile["provider"] == "fake"
    assert profile["progress"] == {"accepted_seconds": 0, "target_seconds": 180, "categories_covered": 0,
                                   "categories_needed": 8, "categories_total": 10, "accepted_takes": 0, "covered": []}
    assert (await me.send("POST", f"{V}/profiles", {"name": "Second"})).status_code == 201
    third = await me.send("POST", f"{V}/profiles", {"name": "Third"})
    assert third.status_code == 409 and third.json()["code"] == "voice_profile_limit"

    # Another account: 404, never 403, whether it has consent or not.
    assert (await other.send("POST", f"{V}/consent", consent_body())).status_code == 201
    assert (await other.get(f"{V}/profiles/{profile['id']}")).status_code == 404
    assert (await other.send("DELETE", f"{V}/profiles/{profile['id']}")).status_code == 404
    assert (await other.get(f"{V}/profiles")).json() == []

    gone = await me.send("DELETE", f"{V}/profiles/{profile['id']}")
    assert gone.status_code == 200 and gone.json()["state"] == "deleted"
    assert (await me.get(f"{V}/profiles/{profile['id']}")).status_code == 404
    assert [p["name"] for p in (await me.get(f"{V}/profiles")).json()] == ["Second"]
    assert (await me.send("POST", f"{V}/profiles", {"name": "Third"})).status_code == 201  # the limit freed


async def test_withdrawing_consent_switches_every_voice_off(client, db_session, voice_on) -> None:
    me = await _owner(client, "voice-withdraw@example.com")
    assert (await me.send("POST", f"{V}/consent", consent_body())).status_code == 201
    made = [(await me.send("POST", f"{V}/profiles", {"name": n})).json()["id"] for n in ("A", "B")]
    out = await me.send("DELETE", f"{V}/consent/voice_clone")
    assert out.status_code == 200 and sorted(out.json()["deactivated_profiles"]) == sorted(made)
    states = {str(p.id): p.state for p in (await db_session.scalars(select(VoiceProfile))).all()}
    assert set(states.values()) == {"inactive"}
    assert (await me.get(f"{V}/consent")).json()["voice_clone"]["granted"] is False
    assert (await me.get(f"{V}/profiles")).json()["code"] == "voice_consent_required"
    # Append-only: the grant is still there, followed by the withdrawal.
    rows = (await db_session.scalars(select(VoiceConsentRecord).order_by(VoiceConsentRecord.created_at))).all()
    assert [r.granted for r in rows] == [True, False]
    assert (await me.send("DELETE", f"{V}/consent/nonsense")).status_code == 404
    # The export (L4, ADR 0017) carries the records and profiles, never the audio.
    data = (await build_export(db_session, rows[0].user_id))["voice"]
    assert [c["granted"] for c in data["consents"]] == [True, False] and data["consents"][0]["spoken_clip_kept"]
    assert {p["state"] for p in data["profiles"]} == {"inactive"}
    assert "base64" not in str(data) and "RIFF" not in str(data)


async def test_rotation_rewraps_voice_keys(client, db_session, voice_on, monkeypatch) -> None:
    a, b = LocalKeyProvider("test-only-key-A-" + "a" * 32), LocalKeyProvider("test-only-key-B-" + "b" * 32)
    monkeypatch.setattr(fieldcrypt, "key_ring", lambda: KeyRing(a))
    me = await _owner(client, "voice-rotate@example.com")
    assert (await me.send("POST", f"{V}/consent", consent_body())).status_code == 201
    record = (await db_session.scalars(select(VoiceConsentRecord))).one()
    user_id, object_key = record.user_id, record.spoken_object_key
    report = await verify(_factory(db_session), KeyRing(a))
    assert report.ok and report.voice_keys == 1, report.lines()
    wrong = await verify(_factory(db_session), KeyRing(b))
    assert not wrong.ok and any(line.startswith("voice key") for line in wrong.failures)

    both = KeyRing(b, (a,))
    done = await rotate(_factory(db_session), both, apply=True)
    assert done.ok and done.voice_rewrapped == 1, done.lines()
    row = await db_session.get(VoiceKey, user_id)
    assert row.dek_key_version == b.key_version
    # The clip still opens with B alone, and a second rotation changes nothing.
    monkeypatch.setattr(fieldcrypt, "key_ring", lambda: KeyRing(b))
    db_session.info.pop("voice.deks", None)
    assert read_wav(await LocalEncryptedStore(voice_on).get(db_session, user_id, object_key))
    assert (await rotate(_factory(db_session), KeyRing(b), apply=True)).voice_rewrapped == 0


# --------------------------------------------------------------------------- V2: takes (ADR 0042)

def take(line_id: str | None, seconds: float = 3.0, hz: int = 220, rate: int = 16_000, **over) -> dict:
    body = {"mime_type": "audio/wav", "base64": wav_b64(tone_with_pauses(seconds, rate=rate, hz=hz), rate),
            "script_line_id": line_id}
    body.update(over)
    return body


async def _consented_profile(me, name: str = "My voice") -> tuple[str, list[dict]]:
    assert (await me.send("POST", f"{V}/consent", consent_body())).status_code == 201
    profile = (await me.send("POST", f"{V}/profiles", {"name": name})).json()
    return profile["id"], (await me.get(f"{V}/script")).json()["lines"]


async def test_takes_are_analysed_kept_encrypted_and_counted(client, db_session, voice_on, monkeypatch) -> None:
    monkeypatch.setattr(recordings, "TARGET_SECONDS", 20)  # 8 short takes instead of 3 minutes
    me = await _owner(client, "voice-takes@example.com")
    other = await _owner(client, "voice-takes2@example.com")
    pid, lines = await _consented_profile(me)
    first = {}
    for line in lines:  # the first line of each category
        first.setdefault(line["category"], line)
    path = f"{V}/profiles/{pid}/recordings"

    r = await me.send("POST", path, take(first["statement"]["id"]))
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["recording"]["status"] == "accepted" and got["recording"]["kept"]
    assert got["recording"]["category"] == "statement" and got["recording"]["quality"]["verdict"] == "accepted"
    assert got["profile"]["state"] == "collecting"
    assert got["profile"]["progress"]["accepted_seconds"] == 3.0 and got["profile"]["progress"]["covered"] == ["statement"]

    # The audio is kept encrypted, bound to its name, and opens to the bytes sent.
    row = await db_session.get(VoiceRecording, uuid.UUID(got["recording"]["id"]))
    user_id, object_key, sent = row.user_id, row.object_key, base64.b64decode(take(first["statement"]["id"])["base64"])
    stored = (voice_on / object_key).read_bytes()
    assert b"RIFF" not in stored and await LocalEncryptedStore(voice_on).get(db_session, user_id, object_key) == sent

    async def refused(body, status, code):
        out = await me.send("POST", path, body)
        assert out.status_code == status and out.json()["code"] == code, out.text

    await refused(take(first["statement"]["id"]), 409, "recording_duplicate")  # the same bytes again
    await refused(take("en-xyz-99"), 422, "script_line_unknown")
    await refused(take(None, base64=base64.b64encode(b"y" * 64).decode()), 415, "unsupported_audio")

    # A rejected take keeps its row and report, never its audio.
    silent = {"mime_type": "audio/wav", "base64": wav_b64([0] * 16_000 * 3, 16_000), "script_line_id": None}
    bad = await me.send("POST", path, silent)
    assert bad.status_code == 201 and bad.json()["recording"]["status"] == "rejected"
    assert not bad.json()["recording"]["kept"] and "too_quiet" in bad.json()["recording"]["quality"]["reasons"]
    assert bad.json()["profile"]["progress"]["accepted_takes"] == 1

    # Seven more categories, 3 s each: 24 s over 8 categories meets the (lowered) targets.
    hz = 240
    for category in ("question", "numbers", "dates", "excited", "calm", "fast", "slow"):
        hz += 20
        last = await me.send("POST", path, take(first[category]["id"], hz=hz))
        assert last.status_code == 201, last.text
    profile = last.json()["profile"]
    assert profile["state"] == "ready_to_train" and profile["progress"]["categories_covered"] == 8
    listed = (await me.get(path)).json()
    assert len(listed) == 9 and [t["status"] for t in listed].count("rejected") == 1

    # Another account sees none of it.
    assert (await other.send("POST", f"{V}/consent", consent_body())).status_code == 201
    assert (await other.get(path)).status_code == 404
    assert (await other.send("POST", path, take(first["calm"]["id"], hz=999))).status_code == 404
    assert (await other.send("DELETE", f"{path}/{listed[0]['id']}")).status_code == 404

    # Deleting one take removes its audio and row at once and the profile goes back to collecting.
    gone = await me.send("DELETE", f"{path}/{listed[0]['id']}")
    assert gone.status_code == 204
    assert not (voice_on / object_key).exists()
    assert await db_session.get(VoiceQualityReport, uuid.UUID(listed[0]["id"])) is None
    assert (await me.get(f"{V}/profiles/{pid}")).json()["state"] == "collecting"

    # Training and later states are locked against new takes.
    prof = await db_session.get(VoiceProfile, uuid.UUID(pid))
    prof.state = "training"
    await db_session.commit()
    locked = await me.send("POST", path, take(first["names"]["id"], hz=880))
    assert locked.status_code == 409 and locked.json()["code"] == "voice_profile_locked"


async def test_deleting_a_voice_with_takes_is_an_l3_approval(client, db_session, voice_on) -> None:
    me = await _owner(client, "voice-del@example.com")
    pid, lines = await _consented_profile(me)
    assert (await me.send("POST", f"{V}/profiles/{pid}/recordings", take(lines[0]["id"]))).status_code == 201
    proposal = await me.send("DELETE", f"{V}/profiles/{pid}")
    assert proposal.status_code == 202, proposal.text
    action = proposal.json()
    assert action["tool_id"] == "voice_profile_delete" and action["level"] == 3
    assert action["args"]["recordings"] == 1 and "cannot be recovered" in action["spoken_summary"]
    assert (await me.get(f"{V}/profiles/{pid}")).json()["state"] == "collecting"  # nothing happened yet
    key = (await db_session.scalars(select(VoiceRecording))).one().object_key
    assert (voice_on / key).exists()

    done = await me.approve(action)
    assert done.json()["action"]["status"] == "executed", done.text
    assert (await me.get(f"{V}/profiles/{pid}")).status_code == 404
    assert not (voice_on / key).exists()
    db_session.expire_all()
    row = (await db_session.scalars(select(VoiceRecording))).one()
    assert row.status == "deleted" and row.object_key is None and row.deleted_at is not None  # metadata stays


async def test_withdrawal_erases_every_take(client, db_session, voice_on) -> None:
    me = await _owner(client, "voice-wd2@example.com")
    pid, lines = await _consented_profile(me)
    assert (await me.send("POST", f"{V}/profiles/{pid}/recordings", take(lines[0]["id"]))).status_code == 201
    assert (await me.send("POST", f"{V}/profiles/{pid}/recordings", take(lines[1]["id"], hz=330))).status_code == 201
    keys = [r.object_key for r in (await db_session.scalars(select(VoiceRecording))).all()]
    out = await me.send("DELETE", f"{V}/consent/voice_clone")
    assert out.status_code == 200 and out.json()["recordings_erased"] == 2
    assert not any((voice_on / k).exists() for k in keys)
    db_session.expire_all()
    rows = (await db_session.scalars(select(VoiceRecording))).all()
    assert {r.status for r in rows} == {"deleted"} and all(r.object_key is None for r in rows)
    data = (await build_export(db_session, rows[0].user_id))["voice"]
    assert len(data["recordings"]) == 2 and not any(r["audio_kept"] for r in data["recordings"])
    assert {r["verdict"] for r in data["recordings"]} == {"accepted"}
    # An inactive voice with erased takes deletes at once: nothing is left to lose.
    gone = await me.send("DELETE", f"{V}/profiles/{pid}")
    assert gone.status_code == 200 and gone.json()["state"] == "deleted"
