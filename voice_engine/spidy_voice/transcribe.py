"""Speech-to-text for dataset transcripts and the consent check (faster-whisper, MIT).

Optional: `pip install faster-whisper`. Whisper accuracy varies by language, so
always review `metadata.csv` by ear before training, especially for Tamil.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .config import get_settings, torch_device


@lru_cache(maxsize=2)
def _model(size: str):
    from faster_whisper import WhisperModel  # ImportError tells the caller it is not installed

    device = "cuda" if torch_device(get_settings().device) == "cuda" else "cpu"
    return WhisperModel(size, device=device, compute_type="float16" if device == "cuda" else "int8")


def transcribe_file(path: str | Path, language: str | None = None) -> str:
    # Decode with ffmpeg ourselves (16 kHz mono float32) instead of faster-whisper's PyAV path,
    # which breaks with some PyAV releases and some phone/WhatsApp formats.
    from .audio import decode

    model = _model(get_settings().whisper_model)
    segments, _ = model.transcribe(decode(path, 16000), language=None if language in (None, "auto") else language,
                                   beam_size=5, vad_filter=False)
    return " ".join(s.text.strip() for s in segments).strip()
