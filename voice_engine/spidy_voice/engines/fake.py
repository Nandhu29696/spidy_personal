"""MOCK engine for tests and wiring checks: it clones nothing and speaks a tone."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .base import Engine


class FakeEngine(Engine):
    name = "fake"
    languages = ()
    commercial_use = "MOCK: a sine tone, not a voice"
    native_speed = True

    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        return {"pitch_hz": 180 + int(hashlib.sha256(str(voice_dir).encode()).hexdigest()[:2], 16) % 60}

    def synthesize(self, voice, text, language, speed):
        sr = 16000
        seconds = max(0.2, min(10.0, 0.06 * len(text) / speed))
        t = np.arange(int(sr * seconds)) / sr
        return (0.25 * np.sin(2 * np.pi * voice.config.get("pitch_hz", 200) * t)).astype(np.float32), sr
