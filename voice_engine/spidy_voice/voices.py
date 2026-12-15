"""Voice manifests: data/voices/<name>/voice.json.

A voice is one engine's model of one consenting speaker. The manifest pins the
consent record it was built under; if that consent is revoked or replaced, the
voice stops working until it is rebuilt.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import consent
from .config import get_settings


class VoiceError(RuntimeError):
    pass


@dataclass
class Voice:
    data: dict
    dir: Path

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def engine(self) -> str:
        return self.data["engine"]

    @property
    def config(self) -> dict:
        return self.data.get("config", {})

    @property
    def languages(self) -> list[str]:
        return self.data.get("languages", [])

    def path(self, rel: str) -> Path:
        return self.dir / rel


def voice_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", name):
        raise VoiceError("voice names use lowercase letters, digits, - and _ (max 48)")
    return name


def voice_dir(name: str) -> Path:
    return get_settings().voices_dir / voice_name(name)


def save(name: str, *, speaker: str, engine: str, languages: list[str], config: dict, notes: dict) -> Voice:
    c = consent.require(speaker)
    d = voice_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    data = {
        "name": name, "speaker": c.data["speaker_id"], "engine": engine, "languages": languages,
        "consent_record_sha256": c.record_sha256, "created_at": datetime.now(timezone.utc).isoformat(),
        "ai_generated_disclosure": True, "config": config, "notes": notes,
    }
    (d / "voice.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return Voice(data, d)


def load(name: str, *, check_consent: bool = True) -> Voice:
    d = voice_dir(name)
    f = d / "voice.json"
    if not f.is_file():
        raise VoiceError(f"voice {name!r} not found")
    v = Voice(json.loads(f.read_text(encoding="utf-8")), d)
    if check_consent:
        consent.require(v.data["speaker"], v.data["consent_record_sha256"])
    return v


def list_all() -> list[dict]:
    root = get_settings().voices_dir
    out = []
    for f in sorted(root.glob("*/voice.json")) if root.is_dir() else []:
        data = json.loads(f.read_text(encoding="utf-8"))
        try:
            consent.require(data["speaker"], data["consent_record_sha256"])
            ok, why = True, None
        except consent.ConsentError as e:
            ok, why = False, str(e)
        out.append({"name": data["name"], "engine": data["engine"], "languages": data["languages"],
                    "speaker": data["speaker"], "usable": ok, "blocked_reason": why,
                    "commercial_use": data.get("notes", {}).get("commercial_use")})
    return out


def delete(name: str) -> None:
    shutil.rmtree(voice_dir(name), ignore_errors=False)
