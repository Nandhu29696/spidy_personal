"""`SelfHostedVoiceProvider`: the team's own SPIDY Voice server (voice_engine/, ADR 0051).

The voice is built on that server, from recordings of one speaker who recorded
her own consent: with its CLI, or from the app through the server's admin API
(app/voice/engine_admin.py and app/voice/speakers.py, ADR 0052). This provider
only asks the server to speak, with a bearer token that stays on the backend;
`create_voice` and `delete_voice` are not offered here.
"""

from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.voice.provider import ProviderInfo


class VoiceEngineError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class SelfHostedVoiceProvider:
    supports_mp3 = True

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        s = get_settings()
        self._url = (s.voice_engine_url or "").rstrip("/")
        self._token = s.voice_engine_token or ""
        self._timeout = s.voice_engine_timeout_seconds
        self._transport = transport
        self.info = ProviderInfo(name="selfhosted", region=s.voice_engine_region,
                                 languages=(s.voice_engine_language,), tiers=("trained",), is_mock=False,
                                 cross_border=s.voice_engine_cross_border)

    async def create_voice(self, name: str, samples: list[bytes], *, tier: str) -> str:
        raise NotImplementedError("voices are built on the voice server with its CLI (voice_engine/README.md)")

    async def synthesize(self, voice_id: str, text: str, *, speed: float = 1.0, fmt: str = "wav",
                         language: str | None = None) -> bytes:
        if not (self._url and self._token):
            raise VoiceEngineError("the voice server is not configured")
        body = {"voice": voice_id, "text": text, "speed": speed, "format": fmt,
                "language": language or get_settings().voice_engine_language}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                r = await c.post(f"{self._url}/v1/tts", json=body, headers={"Authorization": f"Bearer {self._token}"})
        except httpx.HTTPError as e:
            raise VoiceEngineError(f"the voice server could not be reached ({type(e).__name__})") from e
        if r.status_code != 200:
            detail = ""
            try:
                detail = str(r.json().get("detail", ""))[:200]
            except ValueError:
                pass
            raise VoiceEngineError(f"the voice server answered {r.status_code}: {detail}", r.status_code)
        if r.headers.get("x-ai-generated") != "true":
            raise VoiceEngineError("the voice server did not label the audio as AI-generated")
        return r.content

    async def delete_voice(self, voice_id: str) -> None:
        raise NotImplementedError("delete or revoke the voice on the voice server (`consent revoke`, `voice delete`)")
