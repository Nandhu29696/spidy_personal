"""Text -> audio for a voice: split into sentence chunks, synthesize, join, adjust speed, encode."""

from __future__ import annotations

import re
import subprocess
import threading

import numpy as np

from . import audio, voices
from .engines import get_engine

_locks: dict[str, threading.Lock] = {}  # one synthesis at a time per engine (GPU models are not thread-safe)


def chunks(text: str, limit: int) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.findall(r"[^.!?।؟]+[.!?।؟]*", text) or [text]
    out, cur = [], ""
    for s in (s.strip() for s in sentences):
        if not s:
            continue
        if len(s) > limit and cur:  # keep order: flush what came before the long sentence
            out.append(cur)
            cur = ""
        while len(s) > limit:  # a very long sentence: cut at the last comma or space before the limit
            cut = max(s.rfind(",", 0, limit), s.rfind(" ", 0, limit))
            cut = cut if cut > limit // 3 else limit
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if cur and len(cur) + 1 + len(s) > limit:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _atempo(x: np.ndarray, sr: int, speed: float) -> np.ndarray:
    cmd = [audio.ffmpeg_path(), "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-",
           "-filter:a", f"atempo={speed:.3f}", "-f", "f32le", "-"]
    out = subprocess.run(cmd, input=x.astype(np.float32).tobytes(), capture_output=True, check=False)
    return np.frombuffer(out.stdout, dtype=np.float32).copy() if out.returncode == 0 else x


def synthesize(voice_name: str, text: str, *, language: str = "en", speed: float = 1.0) -> tuple[np.ndarray, int]:
    voice = voices.load(voice_name)  # re-checks consent on every call
    engine = get_engine(voice.engine)
    lock = _locks.setdefault(engine.name, threading.Lock())
    parts, sr = [], None
    with lock:
        for c in chunks(text, engine.max_chunk_chars):
            x, sr_c = engine.synthesize(voice, c, language, speed if engine.native_speed else 1.0)
            if sr is None:
                sr = sr_c
            parts.append(x)
            parts.append(np.zeros(int(sr * 0.12), np.float32))
    if not parts:
        raise ValueError("nothing to say")
    y = np.concatenate(parts[:-1])
    if not engine.native_speed and abs(speed - 1.0) > 0.01:
        y = _atempo(y, sr, speed)
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak > 0.99:
        y = y * (0.99 / peak)
    return y, sr


def encode(x: np.ndarray, sr: int, fmt: str) -> tuple[bytes, str]:
    wav = audio.wav_bytes(x, sr)
    if fmt == "mp3":
        return audio.to_mp3(wav), "audio/mpeg"
    return wav, "audio/wav"
