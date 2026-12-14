"""The voice server's admin API, as SPIDY's backend uses it to train a speaker's voice (ADR 0052).

- `HttpEngineAdmin`: the team's SPIDY Voice server (voice_engine/spidy_voice/admin.py), with
  the admin token that stays on the backend.
- `FakeEngineAdmin`: an in-memory MOCK for tests and for the `fake` provider. It checks
  nothing it hears and its "voices" are the fake provider's tone.
"""

from __future__ import annotations

import base64
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx

from app.core.config import get_settings


class EngineAdminError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class EngineAdmin(Protocol):
    is_mock: bool

    async def capabilities(self) -> dict: ...
    async def create_speaker(self, speaker: str, *, full_name: str, owner: str, relationship: str,
                             consent_wav: bytes) -> dict: ...
    async def add_recording(self, speaker: str, name: str, wav: bytes) -> dict: ...
    async def delete_recording(self, speaker: str, name: str) -> None: ...
    async def train(self, speaker: str, *, route: str, voice: str, language: str) -> dict: ...
    async def job(self, job_id: str) -> dict: ...
    async def revoke(self, speaker: str, *, purge: bool = True) -> dict: ...


class HttpEngineAdmin:
    is_mock = False

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        s = get_settings()
        self._url = (s.voice_engine_url or "").rstrip("/")
        self._token = s.voice_engine_admin_token or ""
        self._timeout = s.voice_engine_timeout_seconds
        self._transport = transport

    async def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        if not (self._url and self._token):
            raise EngineAdminError("in-app voice training is not configured on this server")
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                r = await c.request(method, f"{self._url}/v1/admin{path}", json=body,
                                    headers={"Authorization": f"Bearer {self._token}"})
        except httpx.HTTPError as e:
            raise EngineAdminError(f"the voice server could not be reached ({type(e).__name__})") from e
        if r.status_code >= 400:
            detail = ""
            try:
                detail = str(r.json().get("detail", ""))[:400]
            except ValueError:
                pass
            raise EngineAdminError(detail or f"the voice server answered {r.status_code}", r.status_code)
        return r.json() if r.content else {}

    async def capabilities(self) -> dict:
        return await self._call("GET", "/capabilities")

    async def create_speaker(self, speaker, *, full_name, owner, relationship, consent_wav):
        return await self._call("POST", "/speakers", {
            "speaker": speaker, "full_name": full_name, "owner": owner, "relationship": relationship,
            "consent_wav_b64": base64.b64encode(consent_wav).decode()})

    async def add_recording(self, speaker, name, wav):
        return await self._call("POST", f"/speakers/{speaker}/recordings",
                                {"name": name, "wav_b64": base64.b64encode(wav).decode()})

    async def delete_recording(self, speaker, name):
        await self._call("DELETE", f"/speakers/{speaker}/recordings/{name}")

    async def train(self, speaker, *, route, voice, language):
        return await self._call("POST", f"/speakers/{speaker}/train",
                                {"route": route, "voice": voice, "language": language})

    async def job(self, job_id):
        return await self._call("GET", f"/jobs/{job_id}")

    async def revoke(self, speaker, *, purge=True):
        return await self._call("POST", f"/speakers/{speaker}/revoke", {"purge": purge})


SPOKEN_LINE = "I, {full_name}, agree that SPIDY may create an AI copy of my voice to read its replies to {owner}."
STATEMENT = (
    "I, {full_name}, agree that my voice recordings may be used to create a synthetic AI copy of my voice. "
    "It will be used only by SPIDY, a personal AI assistant, to read its replies to {owner}. "
    "It must not be used to speak as me to anyone else. I can withdraw this consent at any time, "
    "and my voice will then stop being used and can be deleted."
)


@dataclass
class FakeEngineAdmin:
    """MOCK voice server. Jobs finish at once; the `fake` route needs 10 s of takes."""
    is_mock: bool = True
    speakers: dict[str, dict] = field(default_factory=dict)
    jobs: dict[str, dict] = field(default_factory=dict)
    calls: list[tuple] = field(default_factory=list)

    async def capabilities(self) -> dict:
        return {"routes": [{"route": "fake", "engine": "fake", "kind": "mock", "min_seconds": 10, "languages": [],
                            "licence": "MOCK: a sine tone, not a voice", "gpu": False, "available": True,
                            "unavailable_reason": None}],
                "consent": {"statement": STATEMENT, "spoken_line": SPOKEN_LINE, "version": "spidy-voice-consent/1",
                            "check": "optional"}, "max_upload_mb": 25}

    async def create_speaker(self, speaker, *, full_name, owner, relationship, consent_wav):
        self.calls.append(("create_speaker", speaker))
        if speaker in self.speakers and self.speakers[speaker]["active"]:
            raise EngineAdminError("an active consent already exists for this speaker", 422)
        self.speakers[speaker] = {"active": True, "recordings": {}, "voices": set()}
        return {"speaker": speaker, "record_sha256": uuid.uuid4().hex * 2, "consent_check": "not_checked (MOCK)",
                "score": None}

    def _sp(self, speaker: str) -> dict:
        sp = self.speakers.get(speaker)
        if not sp or not sp["active"]:
            raise EngineAdminError("no consent in force for this speaker", 403)
        return sp

    async def add_recording(self, speaker, name, wav):
        self.calls.append(("add_recording", speaker, name))
        self._sp(speaker)["recordings"][name] = len(wav)
        return {"name": name, "seconds": None}

    async def delete_recording(self, speaker, name):
        self.calls.append(("delete_recording", speaker, name))
        self.speakers.get(speaker, {}).get("recordings", {}).pop(name, None)

    async def train(self, speaker, *, route, voice, language):
        self.calls.append(("train", speaker, route, voice))
        sp = self._sp(speaker)
        if route != "fake":
            raise EngineAdminError(f"route {route} is not available on the MOCK voice server", 409)
        job_id = "j" + uuid.uuid4().hex[:16]
        sp["voices"].add(voice)
        self.jobs[job_id] = {"id": job_id, "speaker": speaker, "route": route, "voice": voice, "state": "succeeded",
                             "step": None, "error": None, "accepted_seconds": None}
        return {**self.jobs[job_id], "state": "queued"}

    async def job(self, job_id):
        if job_id not in self.jobs:
            raise EngineAdminError("job not found", 404)
        return self.jobs[job_id]

    async def revoke(self, speaker, *, purge=True):
        self.calls.append(("revoke", speaker, purge))
        sp = self.speakers.pop(speaker, None)
        return {"speaker": speaker, "revoked": True, "purged": purge,
                "voices_removed": len(sp["voices"]) if sp else 0}


@lru_cache
def _fake() -> FakeEngineAdmin:
    return FakeEngineAdmin()


def get_engine_admin() -> EngineAdmin | None:
    """The admin client for this server's voice provider, or None when in-app training is off."""
    s = get_settings()
    if s.voice_provider == "fake":
        return _fake()
    if s.voice_provider == "selfhosted" and s.voice_engine_url and s.voice_engine_admin_token:
        return HttpEngineAdmin()
    return None
