"""`FakeVoiceProvider`: a MOCK voice provider for development and tests (ADR 0041).

It clones nothing and sends nothing anywhere. A "voice" is an id made from a
hash of the samples, and speaking returns a sine-wave tone whose length
follows the text. Every call is recorded in `calls`, so tests can check what
would have been sent and deleted. It is labelled as a mock in the API and app.
"""

from __future__ import annotations

import hashlib
import math

from app.voice.audio import make_wav
from app.voice.provider import ProviderInfo

RATE = 16_000


class FakeVoiceProvider:
    info = ProviderInfo(name="fake", region="none", languages=("en", "ar", "hi", "ta"), tiers=("instant",),
                        is_mock=True, cross_border=False)

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.voices: set[str] = set()

    async def create_voice(self, name: str, samples: list[bytes], *, tier: str) -> str:
        digest = hashlib.sha256(b"".join(samples)).hexdigest()[:16]
        voice_id = f"fake-{digest}"
        self.voices.add(voice_id)
        self.calls.append(("create_voice", name, len(samples), tier))
        return voice_id

    async def synthesize(self, voice_id: str, text: str, *, speed: float = 1.0) -> bytes:
        self.calls.append(("synthesize", voice_id, len(text), speed))
        seconds = min(10.0, 0.06 * len(text) / speed) or 0.2
        pitch = 180 + int(hashlib.sha256(voice_id.encode()).hexdigest()[:2], 16) % 60  # each voice its own tone
        n = int(RATE * seconds)
        return make_wav((8000 * math.sin(2 * math.pi * pitch * i / RATE) for i in range(n)), RATE)

    async def delete_voice(self, voice_id: str) -> None:
        self.calls.append(("delete_voice", voice_id))
        self.voices.discard(voice_id)
