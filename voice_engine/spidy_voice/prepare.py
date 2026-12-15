"""Turn raw recordings of one speaker into a clean training dataset.

raw recordings (any format)  ->  decode (ffmpeg, mono, 22.05 kHz)
  -> cut at pauses into 2-12 s clips -> quality check each clip
  -> level-normalise accepted clips -> transcribe (faster-whisper, optional)
  -> dataset/wavs/*.wav, metadata.csv (LJSpeech: id|text|text), piper.csv (id.wav|text),
     reference/ref_*.wav (best clips for zero-shot engines), report.json, report.md
"""

from __future__ import annotations

import csv
import json
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import audio, consent

# How much clean speech each route wants. Verified figures cite the provider; the rest are Assumptions.
NEEDS = [
    ("zero-shot clone (XTTS / Chatterbox reference)", 10, "Assumption: 10 s minimum, 1-3 min of the best clips is better"),
    ("ElevenLabs instant clone (IVC)", 60, "Assumption: 1-2 min of clean speech"),
    ("XTTS-v2 fine-tune", 10 * 60, "Assumption: 10 min minimum, 30-60 min recommended"),
    ("Piper fine-tune", 30 * 60, "Assumption: 30 min minimum, 1-2 h recommended; Piper's docs only give examples"),
    ("ElevenLabs professional clone (PVC)", 30 * 60, "ElevenLabs docs: at least 30 min, 2-3 h for best results"),
]


def _raw_files(raw_dir: Path) -> list[Path]:
    return sorted(p for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() in audio.AUDIO_EXTS)


def prepare(speaker: str, *, inputs: list[Path] | None = None, language: str = "en", transcribe: bool = True,
            sr: int = 22050, min_len: float = 2.0, max_len: float = 12.0, n_refs: int = 5) -> dict:
    con = consent.require(speaker)  # nothing is processed without the speaker's consent
    sdir = consent.speaker_dir(speaker)
    raw_dir = sdir / "raw"
    if inputs:  # copy given files into raw/ so the dataset can always be rebuilt from one place
        raw_dir.mkdir(parents=True, exist_ok=True)
        for p in inputs:
            for f in ([p] if p.is_file() else _raw_files(p)):
                shutil.copy2(f, raw_dir / f.name)
    files = _raw_files(raw_dir) if raw_dir.is_dir() else []
    if not files:
        raise FileNotFoundError(f"no recordings found in {raw_dir}. Put audio files there or pass --input.")

    out = sdir / "dataset"
    if out.exists():
        shutil.rmtree(out)
    (out / "wavs").mkdir(parents=True)
    (out / "reference").mkdir()

    clips, rejected, warnings, sources = [], Counter(), Counter(), []
    for f in files:
        x = audio.decode(f, sr)
        whole = audio.analyse(x, sr, min_s=0, max_s=1e9)
        sources.append({"file": f.name, "duration_s": round(len(x) / sr, 1), "snr_db": round(whole.snr_db, 1),
                        "clipped_ratio": round(whole.clipped_ratio, 5)})
        for k, (s, e) in enumerate(audio.split_speech(x, sr, min_len=min_len, max_len=max_len)):
            seg = x[s:e]
            q = audio.analyse(seg, sr, min_s=min_len * 0.75, max_s=max_len + 1)
            if q.verdict != "accepted":
                rejected.update(q.reasons)
                continue
            warnings.update(q.warnings)
            cid = f"{_slug(f.stem)}_{k:04d}"
            audio.write_wav(out / "wavs" / f"{cid}.wav", audio.normalise(seg, sr), sr)
            clips.append({"id": cid, "source": f.name, "start_s": round(s / sr, 2), **q.as_dict(), "text": ""})

    if transcribe and clips:
        try:
            from .transcribe import transcribe_file

            for c in clips:
                c["text"] = transcribe_file(out / "wavs" / f"{c['id']}.wav", language=language)
        except ImportError:
            transcribe = False

    with (out / "metadata.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="|", quoting=csv.QUOTE_NONE, escapechar="\\")
        for c in clips:
            t = c["text"].replace("|", " ")
            w.writerow([c["id"], t, t])
    with (out / "piper.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="|", quoting=csv.QUOTE_NONE, escapechar="\\")
        for c in clips:
            w.writerow([f"{c['id']}.wav", c["text"].replace("|", " ")])

    # reference clips for zero-shot engines: the cleanest 6-12 s clips
    pool = [c for c in clips if 6 <= c["duration_s"] <= 12] or clips
    refs = sorted(pool, key=lambda c: -c["snr_db"])[:n_refs]
    for i, c in enumerate(refs, 1):
        shutil.copy2(out / "wavs" / f"{c['id']}.wav", out / "reference" / f"ref_{i:02d}.wav")

    total = float(sum(c["duration_s"] for c in clips))
    report = {
        "speaker": con.data["speaker_id"],
        "consent_record_sha256": con.record_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "language": language,
        "sample_rate": sr,
        "sources": sources,
        "accepted_clips": len(clips),
        "accepted_seconds": round(total, 1),
        "rejected_reasons": dict(rejected),
        "warnings": dict(warnings),
        "transcribed": bool(transcribe and clips),
        "reference_clips": [f"ref_{i:02d}.wav" for i in range(1, len(refs) + 1)],
        "readiness": [{"route": r, "needs_s": n, "ok": total >= n, "basis": b} for r, n, b in NEEDS],
        "clips": clips,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.md").write_text(_report_md(report), encoding="utf-8")
    return report


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in s).strip("_")[:40] or "clip"


def _report_md(r: dict) -> str:
    mins = r["accepted_seconds"] / 60
    lines = [
        f"# Voice dataset report: {r['speaker']}", "",
        f"- Created: {r['created_at']}",
        f"- Clean speech accepted: **{mins:.1f} min** in {r['accepted_clips']} clips",
        f"- Transcribed: {'yes (review metadata.csv by ear)' if r['transcribed'] else 'no (install faster-whisper)'}",
        f"- Rejected clip reasons: {r['rejected_reasons'] or 'none'}",
        f"- Warnings on accepted clips: {r['warnings'] or 'none'}", "",
        "## Is there enough for each route?", "",
        "| Route | Needs | Ready | Basis |", "|---|---|---|---|",
    ]
    for x in r["readiness"]:
        need = f"{x['needs_s'] // 60} min" if x["needs_s"] >= 60 else f"{x['needs_s']} s"
        lines.append(f"| {x['route']} | {need} | {'yes' if x['ok'] else 'no'} | {x['basis']} |")
    lines += ["", "## Source recordings", "", "| File | Length (s) | Noise margin (dB) | Clipped |", "|---|---|---|---|"]
    for s in r["sources"]:
        lines.append(f"| {s['file']} | {s['duration_s']} | {s['snr_db']} | {s['clipped_ratio']:.3%} |")
    lines += ["", "Noise margin under 25 dB means audible background noise; under 15 dB the clip is rejected.",
              "Clipping above 0.1% means the microphone was overloaded: record further away or lower the gain."]
    return "\n".join(lines) + "\n"


def mean_snr(report: dict) -> float:
    clips = report.get("clips") or []
    return float(np.mean([c["snr_db"] for c in clips])) if clips else 0.0
