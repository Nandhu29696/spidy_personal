"""Resemble AI Chatterbox (`pip install chatterbox-tts`), MIT licence, zero-shot from one clip.

Models: "english" (500M), "turbo" (350M, English), "nano" (110M, English, CPU-friendly),
"multilingual" (500M, 23 languages incl. Hindi; no Tamil).
Every output carries Resemble's PerTh audio watermark.
Note: upstream says Chatterbox is retired research and no longer maintained (Aug 2026).
https://github.com/resemble-ai/chatterbox
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from ..config import get_settings, torch_device
from .base import Engine, EngineUnavailable

MULTI = ("ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms", "nl", "no", "pl", "pt",
         "ru", "sv", "sw", "tr", "zh")


class ChatterboxEngine(Engine):
    name = "chatterbox"
    languages = ()  # depends on the model; checked per voice
    commercial_use = "Yes: code and weights are MIT. Outputs are watermarked (PerTh). No longer maintained upstream."
    native_speed = False
    max_chunk_chars = 300

    def __init__(self) -> None:
        self._models: dict[str, object] = {}

    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        refs = sorted((dataset_dir / "reference").glob("ref_*.wav"))
        if not refs:
            raise EngineUnavailable("no reference clips; run `spidy-voice prepare` first")
        model = opts.get("model", "multilingual")
        if model not in ("english", "turbo", "nano", "multilingual"):
            raise EngineUnavailable("chatterbox model must be english, turbo, nano or multilingual")
        (voice_dir / "refs").mkdir(parents=True, exist_ok=True)
        shutil.copy2(refs[0], voice_dir / "refs" / refs[0].name)
        return {"model": model, "ref": f"refs/{refs[0].name}", "exaggeration": float(opts.get("exaggeration", 0.5)),
                "cfg_weight": float(opts.get("cfg_weight", 0.5))}

    def _model(self, kind: str):
        if kind in self._models:
            return self._models[kind]
        device = torch_device(get_settings().device)
        try:
            if kind == "multilingual":
                from chatterbox.mtl_tts import ChatterboxMultilingualTTS

                try:
                    m = ChatterboxMultilingualTTS.from_pretrained(device=device, t3_model="v3")
                except TypeError:  # older package without the V3 switch
                    m = ChatterboxMultilingualTTS.from_pretrained(device=device)
            elif kind in ("turbo", "nano"):
                from chatterbox.tts_turbo import ChatterboxTurboTTS

                m = ChatterboxTurboTTS.from_pretrained(device=device, **({"nano": True} if kind == "nano" else {}))
            else:
                from chatterbox.tts import ChatterboxTTS

                m = ChatterboxTTS.from_pretrained(device=device)
        except ImportError as e:
            raise EngineUnavailable(f"chatterbox model {kind!r} is not available in the installed package: {e}") from e
        self._models[kind] = m
        return m

    def synthesize(self, voice, text, language, speed):
        kind = voice.config["model"]
        if kind == "multilingual":
            if language not in MULTI:
                from .base import UnsupportedLanguage

                raise UnsupportedLanguage(f"chatterbox multilingual does not speak {language!r}")
        elif language != "en":
            from .base import UnsupportedLanguage

            raise UnsupportedLanguage(f"chatterbox {kind} speaks English only")
        m = self._model(kind)
        kwargs = {"audio_prompt_path": str(voice.path(voice.config["ref"]))}
        if kind == "multilingual":
            kwargs["language_id"] = language
        if kind in ("english", "multilingual"):
            kwargs.update(exaggeration=voice.config.get("exaggeration", 0.5), cfg_weight=voice.config.get("cfg_weight", 0.5))
        wav = m.generate(text, **kwargs)
        wav = wav.detach().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav)
        return wav.astype(np.float32).reshape(-1), int(m.sr)
