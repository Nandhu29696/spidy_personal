"""Consent of the speaker whose voice is cloned.

Nothing can be prepared, trained or spoken for a speaker without a consent
record that the speaker made themselves:
- their full name and how they relate to the account owner;
- a recording of THEM reading the consent line (kept next to the record,
  with its SHA-256 so it cannot be swapped later);
- when a transcriber is installed, a check that the recording says the line.

Revoking is immediate: the server re-checks consent on every request.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings

STATEMENT_VERSION = "spidy-voice-consent/1"
STATEMENT = (
    "I, {full_name}, agree that my voice recordings may be used to create a synthetic AI copy of my voice. "
    "It will be used only by SPIDY, a personal AI assistant, to read its replies to {owner}. "
    "It must not be used to speak as me to anyone else. I can withdraw this consent at any time, "
    "and my voice will then stop being used and can be deleted."
)
SPOKEN_LINE = "I, {full_name}, agree that SPIDY may create an AI copy of my voice to read its replies to {owner}."


class ConsentError(RuntimeError):
    pass


def speaker_id(name: str) -> str:
    sid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not sid:
        raise ConsentError("speaker name must contain letters or digits")
    return sid


def speaker_dir(speaker: str) -> Path:
    return get_settings().speakers_dir / speaker_id(speaker)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", s.lower())


def transcript_matches(transcript: str, line: str) -> float:
    return difflib.SequenceMatcher(None, _words(transcript), _words(line)).ratio()


@dataclass
class Consent:
    data: dict
    path: Path

    @property
    def active(self) -> bool:
        return self.data.get("revoked_at") is None

    @property
    def record_sha256(self) -> str:
        return self.data["record_sha256"]


def create(speaker: str, *, full_name: str, owner: str, relationship: str, audio: Path,
           language: str = "en", check_transcript: bool = True) -> Consent:
    """Record consent. `audio` is the speaker reading SPOKEN_LINE."""
    audio = Path(audio)
    if not audio.is_file():
        raise ConsentError(f"consent recording not found: {audio}")
    d = speaker_dir(speaker) / "consent"
    if (d / "consent.json").exists() and load(speaker).active:
        raise ConsentError("an active consent already exists for this speaker; revoke it first to replace it")
    d.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    kept = d / f"consent_{stamp}{audio.suffix.lower()}"
    shutil.copy2(audio, kept)

    statement = STATEMENT.format(full_name=full_name, owner=owner)
    spoken = SPOKEN_LINE.format(full_name=full_name, owner=owner)
    check = {"status": "not_checked", "score": None, "transcript": None}
    if check_transcript:
        try:
            from .transcribe import transcribe_file

            text = transcribe_file(kept, language=language)
            score = transcript_matches(text, spoken)
            check = {"status": "passed" if score >= 0.75 else "failed", "score": round(score, 3), "transcript": text}
        except ImportError:
            check["status"] = "not_checked (faster-whisper not installed)"
        except Exception:
            kept.unlink(missing_ok=True)
            raise
    if check["status"] == "failed":
        kept.unlink(missing_ok=True)
        raise ConsentError(f"the recording does not match the consent line (score {check['score']}). "
                           f"Heard: {check['transcript']!r}. Ask the speaker to read exactly: {spoken!r}")

    data = {
        "speaker_id": speaker_id(speaker),
        "full_name": full_name,
        "owner": owner,
        "relationship": relationship,
        "statement_version": STATEMENT_VERSION,
        "statement": statement,
        "spoken_line": spoken,
        "audio_file": kept.name,
        "audio_sha256": _sha256_file(kept),
        "transcript_check": check,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "revoked_at": None,
    }
    data["record_sha256"] = hashlib.sha256(
        json.dumps({k: data[k] for k in ("speaker_id", "full_name", "owner", "statement", "audio_sha256",
                                         "created_at")}, sort_keys=True).encode()).hexdigest()
    (d / "consent.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return Consent(data, d / "consent.json")


def load(speaker: str) -> Consent:
    path = speaker_dir(speaker) / "consent" / "consent.json"
    if not path.is_file():
        raise ConsentError(f"no consent recorded for speaker {speaker!r}. Run: spidy-voice consent create ...")
    return Consent(json.loads(path.read_text(encoding="utf-8")), path)


def require(speaker: str, record_sha256: str | None = None) -> Consent:
    """Raise unless the speaker's consent is in force, intact, and (if given) the same record."""
    c = load(speaker)
    if not c.active:
        raise ConsentError(f"consent for {speaker!r} was revoked on {c.data['revoked_at']}")
    audio = c.path.parent / c.data["audio_file"]
    if not audio.is_file() or _sha256_file(audio) != c.data["audio_sha256"]:
        raise ConsentError(f"the consent recording for {speaker!r} is missing or changed")
    if record_sha256 is not None and record_sha256 != c.record_sha256:
        raise ConsentError(f"voice was built under an older consent for {speaker!r}; rebuild it")
    return c


def revoke(speaker: str) -> Consent:
    c = load(speaker)
    if c.active:
        c.data["revoked_at"] = datetime.now(timezone.utc).isoformat()
        c.path.write_text(json.dumps(c.data, indent=2), encoding="utf-8")
    return c
