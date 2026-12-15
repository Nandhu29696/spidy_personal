"""Admin API: speaker consent, uploads, training jobs and revocation, with the MOCK engine only."""

import base64
import io
import time

import pytest
import soundfile as sf

from conftest import TOKEN, synthetic_speech

ADMIN = "a" * 40
H = {"Authorization": f"Bearer {ADMIN}"}


def wav_b64(seconds: float, seed: int = 0) -> str:
    buf = io.BytesIO()
    sf.write(buf, synthetic_speech(seconds, seed=seed), 22050, format="WAV", subtype="PCM_16")
    return base64.b64encode(buf.getvalue()).decode()


@pytest.fixture
def admin(data_dir, monkeypatch):
    from fastapi.testclient import TestClient

    from spidy_voice import admin as adm
    from spidy_voice import config, server

    monkeypatch.setenv("VOICE_REMOTE_TRAINING", "true")
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("VOICE_ALLOW_FAKE_ENGINE", "true")
    monkeypatch.setenv("VOICE_CONSENT_CHECK", "optional")
    config.get_settings.cache_clear()
    server._hits.clear()
    adm._hits.clear()
    with TestClient(server.app) as c:
        yield c
    config.get_settings.cache_clear()


def make_speaker(c, sid="s0123456789abcdef"):
    r = c.post("/v1/admin/speakers", headers=H, json={
        "speaker": sid, "full_name": "Test Speaker", "owner": "Owner", "relationship": "partner",
        "consent_wav_b64": wav_b64(6, seed=9)})
    assert r.status_code == 201, r.text
    return sid


def wait_job(c, job_id, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/v1/admin/jobs/{job_id}", headers=H).json()
        if j["state"] in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(0.3)
    raise AssertionError(f"job {job_id} did not finish: {j}")


def test_admin_api_is_hidden_when_off(data_dir):
    from fastapi.testclient import TestClient

    from spidy_voice import server

    with TestClient(server.app) as c:
        assert c.get("/v1/admin/capabilities", headers=H).status_code == 404


def test_admin_needs_its_own_token(admin):
    assert admin.get("/v1/admin/capabilities").status_code == 401
    assert admin.get("/v1/admin/capabilities", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 401
    caps = admin.get("/v1/admin/capabilities", headers=H).json()
    routes = {r["route"]: r for r in caps["routes"]}
    assert routes["fake"]["available"] is True
    assert routes["xtts"]["licence"].startswith("Coqui")
    assert "{full_name}" in caps["consent"]["spoken_line"]


def test_admin_token_must_differ_from_api_token(data_dir, monkeypatch):
    from fastapi.testclient import TestClient

    from spidy_voice import config, server

    monkeypatch.setenv("VOICE_REMOTE_TRAINING", "true")
    monkeypatch.setenv("VOICE_ADMIN_TOKEN", TOKEN)
    config.get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="different"):
        with TestClient(server.app):
            pass


def test_consent_check_is_required_by_default(admin, monkeypatch):
    import importlib.util

    monkeypatch.setenv("VOICE_CONSENT_CHECK", "required")
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda n, *a: None if n == "faster_whisper" else real(n, *a))
    r = admin.post("/v1/admin/speakers", headers=H, json={
        "speaker": "s1", "full_name": "Test Speaker", "owner": "Owner", "relationship": "partner",
        "consent_wav_b64": wav_b64(6)})
    assert r.status_code in (422, 503)


def test_uploads_need_consent_and_valid_wav(admin):
    r = admin.post("/v1/admin/speakers/nobody-here/recordings", headers=H, json={"name": "t1", "wav_b64": wav_b64(5)})
    assert r.status_code == 403
    sid = make_speaker(admin)
    bad = base64.b64encode(b"not audio at all").decode()
    assert admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H,
                      json={"name": "t1", "wav_b64": bad}).status_code == 422
    assert admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H,
                      json={"name": "../evil", "wav_b64": wav_b64(5)}).status_code == 422
    r = admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H, json={"name": "t1", "wav_b64": wav_b64(5)})
    assert r.status_code == 201 and r.json()["seconds"] > 4
    s = admin.get(f"/v1/admin/speakers/{sid}", headers=H).json()
    assert s["recordings"] == 1 and s["consent_active"] is True
    assert admin.delete(f"/v1/admin/speakers/{sid}/recordings/t1", headers=H).status_code == 204
    assert admin.get(f"/v1/admin/speakers/{sid}", headers=H).json()["recordings"] == 0


def test_train_job_builds_a_working_voice(admin):
    sid = make_speaker(admin)
    for i in range(2):
        admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H,
                   json={"name": f"take{i}", "wav_b64": wav_b64(20, seed=i)})
    r = admin.post(f"/v1/admin/speakers/{sid}/train", headers=H,
                   json={"route": "fake", "voice": f"{sid}-fake", "language": "en"})
    assert r.status_code == 202, r.text
    assert admin.post(f"/v1/admin/speakers/{sid}/train", headers=H,
                      json={"route": "fake", "voice": f"{sid}-fake"}).status_code in (202, 409)
    job = wait_job(admin, r.json()["id"])
    assert job["state"] == "succeeded", job
    assert job["accepted_seconds"] >= 10
    tts = admin.post("/v1/tts", headers={"Authorization": f"Bearer {TOKEN}"},
                     json={"voice": f"{sid}-fake", "text": "Hello."})
    assert tts.status_code == 200 and tts.headers["x-ai-generated"] == "true"


def test_train_fails_clearly_when_too_little_speech(admin):
    sid = make_speaker(admin)
    admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H, json={"name": "t", "wav_b64": wav_b64(3)})
    r = admin.post(f"/v1/admin/speakers/{sid}/train", headers=H, json={"route": "fake", "voice": "v-short"})
    job = wait_job(admin, r.json()["id"])
    assert job["state"] == "failed" and ("clean speech" in job["error"] or "no recordings" in job["error"].lower()
                                         or "clips" in job["error"])


def test_unavailable_routes_are_refused(admin):
    sid = make_speaker(admin)
    r = admin.post(f"/v1/admin/speakers/{sid}/train", headers=H, json={"route": "piper", "voice": "v1"})
    assert r.status_code == 409
    r = admin.post(f"/v1/admin/speakers/{sid}/train", headers=H, json={"route": "nope", "voice": "v1"})
    assert r.status_code == 422


def test_revoke_with_purge_deletes_everything(admin, data_dir):
    sid = make_speaker(admin)
    for i in range(2):
        admin.post(f"/v1/admin/speakers/{sid}/recordings", headers=H,
                   json={"name": f"take{i}", "wav_b64": wav_b64(20, seed=i)})
    job = wait_job(admin, admin.post(f"/v1/admin/speakers/{sid}/train", headers=H,
                                     json={"route": "fake", "voice": f"{sid}-fake"}).json()["id"])
    assert job["state"] == "succeeded"
    r = admin.post(f"/v1/admin/speakers/{sid}/revoke", headers=H, json={"purge": True})
    assert r.status_code == 200 and r.json()["voices_removed"] == 1
    assert not (data_dir / "speakers" / sid).exists()
    assert not (data_dir / "voices" / f"{sid}-fake").exists()
    assert admin.post("/v1/tts", headers={"Authorization": f"Bearer {TOKEN}"},
                      json={"voice": f"{sid}-fake", "text": "Hello."}).status_code == 404
    log = (data_dir / "audit.jsonl").read_text(encoding="utf-8")
    assert "consent_revoked" in log and "Test Speaker" not in log
