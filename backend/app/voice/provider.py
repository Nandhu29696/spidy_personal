"""The voice provider interface (ADR 0025 D-V1, ADR 0041).

Every provider (ElevenLabs first, self-hosted Chatterbox as the alternative)
sits behind this protocol, so the rest of SPIDY never names one. V1 has only
`FakeVoiceProvider`, a MOCK (app/voice/fake.py). The methods for training,
speaking and deleting are part of the contract now so that the fake can be
tested against it; nothing calls them before V3 and V5.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    region: str  # where voice data would be kept; "none" when nothing leaves the server
    languages: tuple[str, ...]
    tiers: tuple[str, ...]
    is_mock: bool
    cross_border: bool  # needs `voice_clone_cross_border` consent


class VoiceCloneProvider(Protocol):
    info: ProviderInfo

    async def create_voice(self, name: str, samples: list[bytes], *, tier: str) -> str:
        """Train a voice from WAV samples; returns the provider's voice id."""

    async def synthesize(self, voice_id: str, text: str, *, speed: float = 1.0) -> bytes:
        """Speak text in the voice; returns WAV audio."""

    async def delete_voice(self, voice_id: str) -> None:
        """Remove the voice and its samples at the provider."""


def get_voice_provider() -> VoiceCloneProvider:
    from app.core.config import get_settings
    from app.voice.fake import FakeVoiceProvider

    name = get_settings().voice_provider
    if name == "fake":
        return FakeVoiceProvider()
    if name == "selfhosted":
        from app.voice.selfhosted import SelfHostedVoiceProvider

        return SelfHostedVoiceProvider()
    raise ValueError(f"unknown voice provider {name!r}")
