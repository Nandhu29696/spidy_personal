"""The engine contract. Each engine is optional: its packages load only when used."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np

from ..voices import Voice


class EngineUnavailable(RuntimeError):
    """The engine's packages are not installed, or a required setting is missing."""


class UnsupportedLanguage(ValueError):
    pass


class Engine(ABC):
    name: str = ""
    languages: tuple[str, ...] = ()
    commercial_use: str = ""   # one line on licensing, shown in `voices` and the server
    native_speed: bool = False  # False: the server changes speed with ffmpeg atempo
    max_chunk_chars: int = 250  # text is spoken sentence by sentence, in chunks no longer than this

    def check_language(self, language: str) -> None:
        if self.languages and language not in self.languages:
            raise UnsupportedLanguage(f"{self.name} does not speak {language!r}; it supports {', '.join(self.languages)}")

    @abstractmethod
    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        """Build the voice from a prepared dataset; return the manifest `config`."""

    @abstractmethod
    def synthesize(self, voice: Voice, text: str, language: str, speed: float) -> tuple[np.ndarray, int]:
        """Speak one chunk of text; return mono float32 audio and its sample rate."""

    def delete(self, voice: Voice) -> None:
        """Remove anything held outside the voice folder (for example at a provider)."""
