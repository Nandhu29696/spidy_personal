"""Coqui XTTS-v2 through the maintained idiap fork (`pip install coqui-tts`).

Two modes:
- zero-shot: speaks in the voice of a few reference clips, no training;
- finetuned: loads a checkpoint from `spidy-voice train xtts` (needs a GPU to train).

Licence: the code is MPL-2.0, but the XTTS-v2 WEIGHTS are under the Coqui Public
Model License: non-commercial use only. This engine refuses to load until you
have read that licence and set COQUI_TOS_AGREED=1 yourself.
https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np

from ..config import get_settings, torch_device
from .base import Engine, EngineUnavailable

LANGS = ("en", "es", "fr", "de", "it", "pt", "pl", "tr", "ru", "nl", "cs", "ar", "zh-cn", "ja", "hu", "ko", "hi")
BASE_MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"
HF = "https://huggingface.co/coqui/XTTS-v2/resolve/main/"


def _require_licence() -> None:
    if os.environ.get("COQUI_TOS_AGREED") != "1":
        raise EngineUnavailable(
            "XTTS-v2 weights are licensed for NON-COMMERCIAL use only (Coqui Public Model License). "
            "Read https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt and, if you accept it, "
            "set COQUI_TOS_AGREED=1.")


class XttsEngine(Engine):
    name = "xtts"
    languages = LANGS
    commercial_use = "No: XTTS-v2 weights are non-commercial (CPML). Personal use and evaluation only."
    native_speed = True
    max_chunk_chars = 220  # the model's text limit per call is about 250 characters for English

    def __init__(self) -> None:
        self._models: dict[str, object] = {}
        self._latents: dict[str, tuple] = {}

    def create(self, voice_dir: Path, dataset_dir: Path, opts: dict) -> dict:
        refs = sorted((dataset_dir / "reference").glob("ref_*.wav"))[: int(opts.get("refs", 3))]
        if not refs:
            raise EngineUnavailable("no reference clips; run `spidy-voice prepare` first")
        (voice_dir / "refs").mkdir(parents=True, exist_ok=True)
        kept = []
        for r in refs:
            shutil.copy2(r, voice_dir / "refs" / r.name)
            kept.append(f"refs/{r.name}")
        cfg = {"mode": "zero-shot", "refs": kept, "temperature": float(opts.get("temperature", 0.7))}
        run = opts.get("checkpoint")
        if run:  # a finetuned run from `spidy-voice train xtts`
            run = Path(run)
            ckpt = run if run.is_file() else _best_checkpoint(run)
            base = Path(opts.get("base_dir") or ckpt.parent.parent / "base")
            (voice_dir / "model").mkdir(exist_ok=True)
            shutil.copy2(ckpt, voice_dir / "model" / "model.pth")
            for f in ("config.json", "vocab.json"):
                shutil.copy2(base / f, voice_dir / "model" / f)
            cfg.update(mode="finetuned", model_dir="model")
        return cfg

    def _model(self, voice):
        key = voice.config.get("model_dir") and str(voice.path(voice.config["model_dir"])) or "base"
        if key in self._models:
            return self._models[key]
        _require_licence()
        try:
            import torch  # noqa: F401
        except ImportError as e:
            raise EngineUnavailable("install the xtts extra: pip install -r requirements-xtts.txt") from e
        device = torch_device(get_settings().device)
        if key == "base":
            from TTS.api import TTS

            model = TTS(BASE_MODEL).to(device).synthesizer.tts_model
        else:
            from TTS.tts.configs.xtts_config import XttsConfig
            from TTS.tts.models.xtts import Xtts

            d = Path(key)
            config = XttsConfig()
            config.load_json(str(d / "config.json"))
            model = Xtts.init_from_config(config)
            model.load_checkpoint(config, checkpoint_path=str(d / "model.pth"), vocab_path=str(d / "vocab.json"),
                                  use_deepspeed=False)
            model.to(device)
        model.eval()
        self._models[key] = model
        return model

    def synthesize(self, voice, text, language, speed):
        self.check_language(language)
        model = self._model(voice)
        if voice.name not in self._latents:
            refs = [str(voice.path(r)) for r in voice.config["refs"]]
            self._latents[voice.name] = model.get_conditioning_latents(audio_path=refs)
        gpt_cond_latent, speaker_embedding = self._latents[voice.name]
        out = model.inference(text, language, gpt_cond_latent, speaker_embedding,
                              temperature=voice.config.get("temperature", 0.7), speed=speed)
        wav = out["wav"]
        wav = wav.cpu().numpy() if hasattr(wav, "cpu") else np.asarray(wav)
        return wav.astype(np.float32).reshape(-1), 24000


def _best_checkpoint(run_dir: Path) -> Path:
    for pattern in ("best_model.pth", "best_model_*.pth", "checkpoint_*.pth"):
        found = sorted(run_dir.rglob(pattern), key=lambda p: p.stat().st_mtime)
        if found:
            return found[-1]
    raise EngineUnavailable(f"no checkpoint found under {run_dir}")
