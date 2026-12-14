"""Engine registry. Engines are created lazily so a missing optional package only matters when used."""

from __future__ import annotations

from functools import lru_cache

from .base import Engine, EngineUnavailable, UnsupportedLanguage

NAMES = ("xtts", "piper", "chatterbox", "elevenlabs", "fake")

__all__ = ["Engine", "EngineUnavailable", "UnsupportedLanguage", "NAMES", "get_engine"]


@lru_cache
def get_engine(name: str) -> Engine:
    if name == "xtts":
        from .xtts import XttsEngine as E
    elif name == "piper":
        from .piper import PiperEngine as E
    elif name == "chatterbox":
        from .chatterbox import ChatterboxEngine as E
    elif name == "elevenlabs":
        from .elevenlabs import ElevenLabsEngine as E
    elif name == "fake":
        from .fake import FakeEngine as E
    else:
        raise EngineUnavailable(f"unknown engine {name!r}; choose one of {', '.join(NAMES)}")
    return E()
