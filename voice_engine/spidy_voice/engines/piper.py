"""Piper (`pip install piper-tts`, OHF-Voice/piper1-gpl, GPL-3.0): a trained voice that runs fast on CPU.

Piper cannot clone from a clip: you fine-tune a base checkpoint on the speaker's
dataset (`spidy-voice train piper`, GPU, Linux), export it to ONNX, then build
the voice from the .onnx file. Tamil (espeak-ng `ta`) and Hindi (`hi`) work.

Licence: Piper grants no licence over voices. A fine-tuned voice inherits the
dataset licences of its base checkpoint, so for commercial use start from a
CC0/CC-BY base (not a Lessac-derived one).
https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from .base import Engine, EngineUnavailable


def _piper():
    try:
        from piper_tts import PiperVoice, SynthesisConfig  # 1.9+
    except ImportError:
        try:
            from piper import PiperVoice, SynthesisConfig  # before 1.9
        except ImportError as e:
            raise EngineUnavailable("install the piper extra: pip install -r requirements-piper.txt") from e
    return PiperVoice, SynthesisConfig


class PiperEngine(Engine):
    name = "piper"
    languages = ()  # one language per trained voice, set in the manifest
    commercial_use = "Depends on the base checkpoint's dataset licence (use a CC0/CC-BY base for commercial use)."
    native_speed = True
    max_chunk_chars = 400

    def __init__(self) -> None:
        self._voices: dict[str, object] = {}

    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        onnx = Path(opts.get("onnx") or "")
        if not onnx.is_file():
            raise EngineUnavailable("pass --onnx path/to/voice.onnx (from `spidy-voice train piper` and export)")
        cfg_json = Path(opts.get("onnx_config") or f"{onnx}.json")
        if not cfg_json.is_file():
            raise EngineUnavailable(f"missing the voice config {cfg_json} (written during training)")
        (voice_dir / "model").mkdir(parents=True, exist_ok=True)
        shutil.copy2(onnx, voice_dir / "model" / "voice.onnx")
        shutil.copy2(cfg_json, voice_dir / "model" / "voice.onnx.json")
        return {"onnx": "model/voice.onnx", "base_checkpoint": opts.get("base_checkpoint", "unknown"),
                "base_licence": opts.get("base_licence", "unknown: check before commercial use")}

    def synthesize(self, voice, text, language, speed):
        if voice.languages and language not in voice.languages:
            from .base import UnsupportedLanguage

            raise UnsupportedLanguage(f"this Piper voice was trained for {voice.languages}, not {language!r}")
        PiperVoice, SynthesisConfig = _piper()
        if voice.name not in self._voices:
            self._voices[voice.name] = PiperVoice.load(str(voice.path(voice.config["onnx"])))
        pv = self._voices[voice.name]
        parts, sr = [], 22050
        for chunk in pv.synthesize(text, syn_config=SynthesisConfig(length_scale=1.0 / speed)):
            parts.append(chunk.audio_float_array)
            sr = chunk.sample_rate
        return (np.concatenate(parts) if parts else np.zeros(1, np.float32)).astype(np.float32), sr
