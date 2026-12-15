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
    remote_training: bool = False          # the admin API SPIDY uses to train voices from the app
    admin_token: str | None = None         # separate secret for that API (>= 32 characters)
    allow_fake_engine: bool = False        # offer the MOCK tone engine as a route (tests, wiring checks)
    max_upload_mb: int = 25
    piper_train_python: str | None = None  # python of the piper1-gpl training venv (GPU machine)
    piper_base_ckpt: str | None = None     # base .ckpt Piper fine-tunes from

    @property
    def speakers_dir(self) -> Path:
        return self.data_dir / "speakers"

    @property
    def voices_dir(self) -> Path:
        return self.data_dir / "voices"

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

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
        remote_training=_flag("VOICE_REMOTE_TRAINING"),
        admin_token=os.environ.get("VOICE_ADMIN_TOKEN") or None,
        allow_fake_engine=_flag("VOICE_ALLOW_FAKE_ENGINE"),
        max_upload_mb=int(os.environ.get("VOICE_MAX_UPLOAD_MB", "25")),
        piper_train_python=os.environ.get("VOICE_PIPER_TRAIN_PYTHON") or None,
        piper_base_ckpt=os.environ.get("VOICE_PIPER_BASE_CKPT") or None,
    )


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def torch_device(pref: str) -> str:
    if pref in ("cpu", "cuda"):
        return pref
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"
