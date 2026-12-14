"""Training wrappers. Both need an NVIDIA GPU in practice; run them on a GPU machine
(a rented GPU server is fine), then copy the result to the VPS that serves the voice.

- XTTS-v2 fine-tune: adapted from the idiap coqui-tts recipe
  recipes/ljspeech/xtts_v2/train_gpt_xtts.py (same hyper-parameters).
- Piper fine-tune: runs `python -m piper_tts.train fit` from a piper1-gpl checkout
  (docs/TRAINING.md), then exports ONNX.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

from . import consent
from .engines.xtts import HF, _require_licence


def _dataset(speaker: str) -> tuple[Path, dict]:
    consent.require(speaker)
    ds = consent.speaker_dir(speaker) / "dataset"
    report = ds / "report.json"
    if not report.is_file():
        raise RuntimeError("no dataset yet; run `spidy-voice prepare` first")
    r = json.loads(report.read_text(encoding="utf-8"))
    if not r.get("transcribed"):
        raise RuntimeError("the dataset has no transcripts. Install faster-whisper and re-run prepare, "
                           "or fill the text column of metadata.csv and piper.csv yourself.")
    empty = [c["id"] for c in r["clips"] if not c["text"].strip()]
    if empty:
        raise RuntimeError(f"{len(empty)} clips have no transcript (e.g. {empty[:3]}); fix or delete them first")
    return ds, r


# ----------------------------------------------------------------------------- XTTS


def train_xtts(speaker: str, out_dir: Path, *, language: str = "en", epochs: int = 10, batch_size: int = 3,
               grad_accum: int = 84, workers: int = 4) -> Path:
    _require_licence()
    ds, report = _dataset(speaker)
    from trainer import Trainer, TrainerArgs
    from TTS.config.shared_configs import BaseDatasetConfig
    from TTS.tts.configs.xtts_config import XttsAudioConfig
    from TTS.tts.datasets import load_tts_samples
    from TTS.tts.layers.xtts.trainer.gpt_trainer import GPTArgs, GPTTrainer, GPTTrainerConfig
    from TTS.utils.manage import ModelManager

    out_dir = Path(out_dir).resolve()
    base = out_dir / "base"
    base.mkdir(parents=True, exist_ok=True)
    needed = ["dvae.pth", "mel_stats.pth", "vocab.json", "model.pth", "config.json"]
    missing = [HF + f for f in needed if not (base / f).is_file()]
    if missing:
        ModelManager._download_model_files(missing, str(base), progress_bar=True)

    n = report["accepted_clips"]
    dataset = BaseDatasetConfig(formatter="ljspeech", dataset_name=report["speaker"], path=str(ds),
                                meta_file_train=str(ds / "metadata.csv"), language=language)
    model_args = GPTArgs(
        max_conditioning_length=132300, min_conditioning_length=66150, debug_loading_failures=False,
        max_wav_length=255995, max_text_length=200, mel_norm_file=str(base / "mel_stats.pth"),
        dvae_checkpoint=str(base / "dvae.pth"), xtts_checkpoint=str(base / "model.pth"),
        tokenizer_file=str(base / "vocab.json"), gpt_num_audio_tokens=1026, gpt_start_audio_token=1024,
        gpt_stop_audio_token=1025, gpt_use_masking_gt_prompt_approach=True, gpt_use_perceiver_resampler=True)
    ref = [str(ds / "reference" / "ref_01.wav")]
    config = GPTTrainerConfig(
        output_path=str(out_dir), model_args=model_args, run_name=f"xtts_ft_{report['speaker']}",
        project_name="spidy_voice", run_description="SPIDY personal voice fine-tune (consented speaker)",
        datasets=[dataset], dashboard_logger="tensorboard", audio=XttsAudioConfig(
            sample_rate=22050, dvae_sample_rate=22050, output_sample_rate=24000),
        epochs=epochs, batch_size=batch_size, batch_group_size=48, eval_batch_size=batch_size,
        num_loader_workers=workers, eval_split_max_size=256, eval_split_size=max(0.05, 2 / max(n, 2)),
        print_step=50, plot_step=100, log_model_step=1000, save_step=10000, save_n_checkpoints=1,
        save_checkpoints=True, print_eval=False, optimizer="AdamW", optimizer_wd_only_on_weights=True,
        optimizer_params={"betas": [0.9, 0.96], "eps": 1e-8, "weight_decay": 1e-2}, lr=5e-06,
        lr_scheduler="MultiStepLR",
        lr_scheduler_params={"milestones": [50000 * 18, 150000 * 18, 300000 * 18], "gamma": 0.5, "last_epoch": -1},
        test_sentences=[{"text": "Good morning. You have three things to look at today.", "speaker_wav": ref,
                         "language": language}])
    model = GPTTrainer(config)
    train_samples, eval_samples = load_tts_samples(config, eval_split=True,
                                                   eval_split_max_size=config.eval_split_max_size,
                                                   eval_split_size=config.eval_split_size)
    trainer = Trainer(TrainerArgs(restore_path=None, skip_train_epoch=False, start_with_eval=False,
                                  grad_accum_steps=grad_accum),
                      config, output_path=str(out_dir), model=model, train_samples=train_samples,
                      eval_samples=eval_samples)
    trainer.fit()
    return out_dir


# ----------------------------------------------------------------------------- Piper

ESPEAK = {"en": "en-us", "ta": "ta", "hi": "hi"}


def piper_commands(speaker: str, out_dir: Path, *, base_ckpt: Path, language: str = "en",
                   espeak_voice: str | None = None, epochs: int = 2000, batch_size: int = 16,
                   python: str = "python3") -> list[list[str]]:
    ds, report = _dataset(speaker)
    out_dir = Path(out_dir).resolve()
    voice = f"{language}-{report['speaker']}-medium"
    fit = [python, "-m", "piper_tts.train", "fit",
           "--data.voice_name", voice,
           "--data.csv_path", str(ds / "piper.csv"),
           "--data.audio_dir", str(ds / "wavs"),
           "--model.sample_rate", "22050",
           "--data.espeak_voice", espeak_voice or ESPEAK.get(language, language),
           "--data.cache_dir", str(out_dir / "cache"),
           "--data.config_path", str(out_dir / f"{voice}.onnx.json"),
           "--data.batch_size", str(batch_size),
           "--model.warmstart_ckpt", str(Path(base_ckpt).resolve()),
           "--trainer.max_epochs", str(epochs),
           "--trainer.default_root_dir", str(out_dir / "lightning")]
    export = [python, "-m", "piper_tts.train.export_onnx",
              "--checkpoint", str(out_dir / "lightning" / "LAST_CHECKPOINT.ckpt"),
              "--output-file", str(out_dir / f"{voice}.onnx")]
    return [fit, export]


def train_piper(speaker: str, out_dir: Path, *, dry_run: bool = False, **kw) -> Path:
    out_dir = Path(out_dir).resolve()
    fit, export = piper_commands(speaker, out_dir, **kw)
    if dry_run:
        print("Run on the GPU machine, inside the piper1-gpl training venv:\n")
        print(" ".join(shlex.quote(a) for a in fit))
        print("\nthen export the newest checkpoint (lightning/**/checkpoints/last.ckpt):\n")
        print(" ".join(shlex.quote(a) for a in export))
        return out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(fit, check=True, env={**os.environ})
    last = sorted((out_dir / "lightning").rglob("last.ckpt"), key=lambda p: p.stat().st_mtime)
    if not last:
        raise RuntimeError("training finished without a last.ckpt")
    export[export.index("--checkpoint") + 1] = str(last[-1])
    subprocess.run(export, check=True)
    return out_dir
