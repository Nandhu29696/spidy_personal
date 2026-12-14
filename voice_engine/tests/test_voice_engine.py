import io
import json

import numpy as np
import pytest
import soundfile as sf

from conftest import TOKEN, synthetic_speech


# ---------------------------------------------------------------- audio checks

def test_quality_accepts_clean_and_rejects_bad():
    from spidy_voice import audio

    sr = 22050
    clean = synthetic_speech(6, sr)[: sr * 6]
    assert audio.analyse(clean, sr).verdict == "accepted"

    silent = np.zeros(sr * 5, np.float32)
    assert "too_quiet" in audio.analyse(silent, sr).reasons

    clipped = np.clip(clean * 40, -1, 1)
    assert "clipping" in audio.analyse(clipped, sr).reasons

    noisy = clean + np.random.default_rng(1).normal(0, 0.2, len(clean)).astype(np.float32)
    assert "noisy" in audio.analyse(noisy, sr).reasons


def test_split_speech_makes_clips_within_limits():
    from spidy_voice import audio

    sr = 22050
    x = synthetic_speech(60, sr)
    clips = audio.split_speech(x, sr, min_len=2, max_len=12)
    assert len(clips) >= 4
    for s, e in clips:
        assert 2 * sr - 1 <= (e - s) <= (12 + 0.4) * sr


def test_text_chunks_respect_limit():
    from spidy_voice.speak import chunks

    text = "First sentence. " * 30 + "A" * 50 + ", " + "word " * 80
    parts = chunks(text, 120)
    assert all(len(p) <= 121 for p in parts)
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")


# ---------------------------------------------------------------- consent

def test_nothing_works_without_consent(data_dir, recordings):
    from spidy_voice import consent, prepare

    with pytest.raises(consent.ConsentError):
        prepare.prepare("nobody", inputs=[recordings], transcribe=False)


def test_consent_record_is_tamper_evident(speaker):
    from spidy_voice import consent

    c = consent.require(speaker)
    (c.path.parent / c.data["audio_file"]).write_bytes(b"swapped")
    with pytest.raises(consent.ConsentError, match="missing or changed"):
        consent.require(speaker)


def test_cannot_overwrite_active_consent(speaker, consent_audio):
    from spidy_voice import consent

    with pytest.raises(consent.ConsentError, match="already exists"):
        consent.create(speaker, full_name="X", owner="Y", relationship="z", audio=consent_audio, check_transcript=False)


def test_transcript_match_score():
    from spidy_voice.consent import transcript_matches

    line = "I, Test Speaker, agree that SPIDY may create an AI copy of my voice to read its replies to Owner."
    assert transcript_matches(line.lower(), line) > 0.95
    assert transcript_matches("hello how are you today", line) < 0.3


# ---------------------------------------------------------------- dataset

def test_prepare_builds_dataset(speaker, recordings):
    from spidy_voice import consent, prepare

    r = prepare.prepare(speaker, inputs=[recordings], transcribe=False)
    ds = consent.speaker_dir(speaker) / "dataset"
    assert r["accepted_clips"] >= 6
    assert r["accepted_seconds"] > 40
    assert len(list((ds / "wavs").glob("*.wav"))) == r["accepted_clips"]
    assert (ds / "reference" / "ref_01.wav").is_file()
    lines = (ds / "metadata.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == r["accepted_clips"] and lines[0].count("|") == 2
    assert (ds / "piper.csv").read_text(encoding="utf-8").splitlines()[0].split("|")[0].endswith(".wav")
    zero_shot = next(x for x in r["readiness"] if x["route"].startswith("zero-shot"))
    assert zero_shot["ok"] is True
    assert "Is there enough" in (ds / "report.md").read_text(encoding="utf-8")


def test_training_refuses_untranscribed_dataset(speaker, recordings):
    from spidy_voice import prepare, train

    prepare.prepare(speaker, inputs=[recordings], transcribe=False)
    with pytest.raises(RuntimeError, match="no transcripts"):
        train.piper_commands(speaker, recordings / "out", base_ckpt=recordings / "base.ckpt")


def test_piper_commands_follow_upstream_flags(speaker, recordings):
    from spidy_voice import consent, prepare, train

    prepare.prepare(speaker, inputs=[recordings], transcribe=False)
    ds = consent.speaker_dir(speaker) / "dataset"
    rep = json.loads((ds / "report.json").read_text(encoding="utf-8"))
    rep["transcribed"] = True
    for c in rep["clips"]:
        c["text"] = "hello there"
    (ds / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    fit, export = train.piper_commands(speaker, recordings / "out", base_ckpt=recordings / "base.ckpt", language="ta")
    assert fit[1:4] == ["-m", "piper_tts.train", "fit"]
    assert fit[fit.index("--data.espeak_voice") + 1] == "ta"
    assert "--model.warmstart_ckpt" in fit and "--trainer.max_epochs" in fit
    assert export[1:3] == ["-m", "piper_tts.train.export_onnx"]


# ---------------------------------------------------------------- voices + server

@pytest.fixture
def fake_voice(speaker, recordings):
    from spidy_voice import cli, prepare

    prepare.prepare(speaker, inputs=[recordings], transcribe=False)
    assert cli.main(["voice", "create", "--name", "her-voice", "--speaker", speaker, "--engine", "fake"]) == 0
    return "her-voice"


@pytest.fixture
def client(data_dir):
    from fastapi.testclient import TestClient

    from spidy_voice import server

    server._hits.clear()
    with TestClient(server.app) as c:
        yield c


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_server_requires_token(client, fake_voice):
    assert client.get("/health").status_code == 200
    assert client.get("/v1/voices").status_code == 401
    assert client.get("/v1/voices", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.post("/v1/tts", json={"voice": fake_voice, "text": "hi"})
    assert r.status_code == 401


def test_tts_returns_labelled_audio(client, fake_voice, data_dir):
    r = client.post("/v1/tts", headers=AUTH, json={"voice": fake_voice, "text": "Good morning. Three tasks today."})
    assert r.status_code == 200, r.text
    assert r.headers["x-ai-generated"] == "true"
    x, sr = sf.read(io.BytesIO(r.content))
    assert sr == 16000 and len(x) > sr * 0.5
    log = (data_dir / "audit.jsonl").read_text(encoding="utf-8")
    assert '"event": "tts"' in log and "Good morning" not in log  # the text is never logged


def test_tts_limits(client, fake_voice):
    assert client.post("/v1/tts", headers=AUTH, json={"voice": "nope", "text": "x"}).status_code == 404
    assert client.post("/v1/tts", headers=AUTH, json={"voice": fake_voice, "text": "x" * 5000}).status_code == 413
    assert client.post("/v1/tts", headers=AUTH, json={"voice": fake_voice, "text": "x", "speed": 3}).status_code == 422


def test_revoking_consent_stops_the_voice_at_once(client, fake_voice, speaker):
    from spidy_voice import consent

    assert client.post("/v1/tts", headers=AUTH, json={"voice": fake_voice, "text": "hello"}).status_code == 200
    consent.revoke(speaker)
    r = client.post("/v1/tts", headers=AUTH, json={"voice": fake_voice, "text": "hello"})
    assert r.status_code == 403 and "revoked" in r.json()["detail"]
    listed = client.get("/v1/voices", headers=AUTH).json()
    assert listed[0]["usable"] is False


def test_voice_pinned_to_its_consent_record(fake_voice, speaker, consent_audio):
    """Replacing consent (revoke + new record) does not silently re-enable old voices."""
    from spidy_voice import consent, voices

    consent.revoke(speaker)
    consent.create(speaker, full_name="Test Speaker", owner="Owner", relationship="partner", audio=consent_audio,
                   check_transcript=False)
    with pytest.raises(consent.ConsentError, match="older consent"):
        voices.load(fake_voice)


def test_server_refuses_to_start_without_strong_token(monkeypatch, data_dir):
    from fastapi.testclient import TestClient

    from spidy_voice import config, server

    monkeypatch.setenv("VOICE_API_TOKEN", "short")
    config.get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="at least 32"):
        with TestClient(server.app):
            pass


def test_xtts_refuses_without_licence_acceptance(monkeypatch):
    from spidy_voice.engines import EngineUnavailable
    from spidy_voice.engines.xtts import _require_licence

    monkeypatch.delenv("COQUI_TOS_AGREED", raising=False)
    with pytest.raises(EngineUnavailable, match="NON-COMMERCIAL"):
        _require_licence()


def test_cli_say_writes_audio(fake_voice, tmp_path):
    from spidy_voice import cli

    out = tmp_path / "hello.wav"
    assert cli.main(["say", "--voice", fake_voice, "--text", "Hello there.", "--out", str(out)]) == 0
    assert out.stat().st_size > 1000
