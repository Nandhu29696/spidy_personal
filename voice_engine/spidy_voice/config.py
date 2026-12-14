"""Settings from environment variables (and an optional .env file next to the data)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    api_token: str | None
    device: str           # "auto" | "cpu" | "cuda"
    max_chars: int
    rate_per_minute: int
    dataset_sr: int
    elevenlabs_api_key: str | None
    whisper_model: str

    @property
    def speakers_dir(self) -> Path:
        return self.data_dir / "speakers"

    @property
    def voices_dir(self) -> Path:
        return self.data_dir / "voices"

    @property
    def audit_log(self) -> Path:
        return self.data_dir / "audit.jsonl"


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(Path(os.environ.get("VOICE_ENV_FILE", ".env")))
    return Settings(
        data_dir=Path(os.environ.get("VOICE_DATA_DIR", "./data")).resolve(),
        api_token=os.environ.get("VOICE_API_TOKEN") or None,
        device=os.environ.get("VOICE_DEVICE", "auto"),
        max_chars=int(os.environ.get("VOICE_MAX_CHARS", "4000")),
        rate_per_minute=int(os.environ.get("VOICE_RATE_PER_MINUTE", "60")),
        dataset_sr=int(os.environ.get("VOICE_DATASET_SR", "22050")),
        elevenlabs_api_key=os.environ.get("ELEVENLABS_API_KEY") or None,
        whisper_model=os.environ.get("VOICE_WHISPER_MODEL", "small"),
    )


def torch_device(pref: str) -> str:
    if pref in ("cpu", "cuda"):
        return pref
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"
