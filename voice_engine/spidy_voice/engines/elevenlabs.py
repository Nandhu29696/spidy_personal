"""ElevenLabs Instant Voice Cloning (IVC) through its public API. Needs a paid plan (Starter or above).

- create: POST /v1/voices/add with the speaker's best clips;
- speak:  POST /v1/text-to-speech/{voice_id} (model eleven_multilingual_v2 by default);
- delete: DELETE /v1/voices/{voice_id}.

The recordings are uploaded to ElevenLabs (US) and the voice lives there. Their
policy requires the speaker's explicit, informed consent. Professional Voice
Cloning (PVC) is NOT offered here: ElevenLabs only lets the speaker clone her own
voice on her own account and share it.
https://elevenlabs.io/docs/api-reference/voices/ivc/create
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np

from .. import audio
from ..config import get_settings
from .base import Engine, EngineUnavailable

API = "https://api.elevenlabs.io"


def _key() -> str:
    key = get_settings().elevenlabs_api_key
    if not key:
        raise EngineUnavailable("set ELEVENLABS_API_KEY in the environment (.env), never in code")
    return key


class ElevenLabsEngine(Engine):
    name = "elevenlabs"
    languages = ()  # multilingual models cover English, Tamil, Hindi and more
    commercial_use = "Yes on paid plans, under ElevenLabs' terms. Voice data is stored by ElevenLabs (US)."
    native_speed = True
    max_chunk_chars = 2000

    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        import httpx

        clips = sorted((dataset_dir / "wavs").glob("*.wav"))
        refs = sorted((dataset_dir / "reference").glob("ref_*.wav"))
        chosen = (refs + [c for c in clips if c.name not in {r.name for r in refs}])[: int(opts.get("files", 10))]
        if not chosen:
            raise EngineUnavailable("no clips; run `spidy-voice prepare` first")
        files = [("files", (p.name, p.read_bytes(), "audio/wav")) for p in chosen]
        r = httpx.post(f"{API}/v1/voices/add", headers={"xi-api-key": _key()}, timeout=120,
                       data={"name": opts.get("display_name") or voice_dir.name,
                             "description": "SPIDY personal voice (consented speaker)",
                             "remove_background_noise": "false"}, files=files)
        if r.status_code >= 400:
            raise EngineUnavailable(f"ElevenLabs refused the clone ({r.status_code}): {r.text[:300]}")
        body = r.json()
        return {"voice_id": body["voice_id"], "requires_verification": body.get("requires_verification"),
                "model_id": opts.get("model_id", "eleven_multilingual_v2"), "uploaded_files": len(chosen)}

    def synthesize(self, voice, text, language, speed):
        import httpx

        cfg = voice.config
        r = httpx.post(f"{API}/v1/text-to-speech/{cfg['voice_id']}", params={"output_format": "mp3_44100_128"},
                       headers={"xi-api-key": _key()}, timeout=60,
                       json={"text": text, "model_id": cfg.get("model_id", "eleven_multilingual_v2"),
                             "voice_settings": {"stability": 0.5, "similarity_boost": 0.85,
                                                "speed": max(0.7, min(1.2, speed))}})
        if r.status_code >= 400:
            raise EngineUnavailable(f"ElevenLabs TTS failed ({r.status_code}): {r.text[:300]}")
        x = _decode_mp3(r.content, 44100)
        return x, 44100

    def delete(self, voice) -> None:
        import httpx

        r = httpx.delete(f"{API}/v1/voices/{voice.config['voice_id']}", headers={"xi-api-key": _key()}, timeout=30)
        if r.status_code not in (200, 204, 404):
            raise EngineUnavailable(f"ElevenLabs could not delete the voice ({r.status_code}): {r.text[:200]}")


def _decode_mp3(data: bytes, sr: int) -> np.ndarray:
    import subprocess

    out = subprocess.run([audio.ffmpeg_path(), "-v", "error", "-f", "mp3", "-i", "-", "-ac", "1", "-ar", str(sr),
                          "-f", "f32le", "-"], input=data, capture_output=True, check=False)
    if out.returncode != 0:
        raise EngineUnavailable("could not decode ElevenLabs audio")
    return np.frombuffer(io.BytesIO(out.stdout).getvalue(), dtype=np.float32).copy()
