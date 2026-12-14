import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TOKEN = "t" * 40


def synthetic_speech(seconds: float = 30.0, sr: int = 22050, seed: int = 0) -> np.ndarray:
    """Tone bursts shaped like phrases (0.6-2.5 s) with pauses, over a quiet noise floor.
    Synthetic only: no real person's voice is used in tests."""
    rng = np.random.default_rng(seed)
    out = []
    total = 0.0
    while total < seconds:
        dur = rng.uniform(1.5, 3.0)
        t = np.arange(int(sr * dur)) / sr
        f0 = rng.uniform(170, 240)
        envelope = 0.5 + 0.5 * np.abs(np.sin(2 * np.pi * rng.uniform(2, 5) * t))
        burst = 0.25 * envelope * (np.sin(2 * np.pi * f0 * t) + 0.3 * np.sin(4 * np.pi * f0 * t))
        pause = np.zeros(int(sr * rng.uniform(0.45, 0.8)))
        out += [burst, pause]
        total += dur + len(pause) / sr
    x = np.concatenate(out).astype(np.float32)
    return x + rng.normal(0, 0.0005, len(x)).astype(np.float32)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VOICE_API_TOKEN", TOKEN)
    monkeypatch.setenv("VOICE_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setenv("VOICE_RATE_PER_MINUTE", "1000")
    from spidy_voice import config
    from spidy_voice.engines import get_engine

    config.get_settings.cache_clear()
    get_engine.cache_clear()
    yield tmp_path / "data"
    config.get_settings.cache_clear()


@pytest.fixture
def consent_audio(tmp_path):
    from spidy_voice import audio

    p = tmp_path / "consent.wav"
    audio.write_wav(p, synthetic_speech(6, seed=9), 22050)
    return p


@pytest.fixture
def speaker(data_dir, consent_audio):
    from spidy_voice import consent

    consent.create("test-speaker", full_name="Test Speaker", owner="Owner", relationship="partner",
                   audio=consent_audio, check_transcript=False)
    return "test-speaker"


@pytest.fixture
def recordings(tmp_path):
    from spidy_voice import audio

    d = tmp_path / "rec"
    for i in range(2):
        audio.write_wav(d / f"take{i}.wav", synthetic_speech(40, seed=i), 22050)
    return d
