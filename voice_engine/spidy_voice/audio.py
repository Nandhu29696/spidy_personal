"""Audio helpers: decode anything with ffmpeg, measure quality, split speech.

Everything works on mono float32 numpy arrays in [-1, 1]. The thresholds are
Targets, chosen to be safe for voice cloning; tune them on real recordings.
"""

from __future__ import annotations

import io
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".mpeg", ".mp4", ".ogg", ".opus", ".flac", ".aac", ".webm", ".amr", ".3gp"}
FRAME_MS = 20

# Quality Targets (not measured on real voices yet).
MIN_RMS_DB = -40.0       # quieter than this is "too_quiet"
MAX_RMS_DB = -8.0        # louder than this is "too_loud"
CLIP_LEVEL = 0.999       # samples at or above this count as clipped
MAX_CLIPPED = 0.001      # more than 0.1% clipped samples is "clipping"
MIN_SNR_DB = 15.0        # below this the clip is "noisy" and rejected
WARN_SNR_DB = 25.0       # below this the clip is accepted with a "some_noise" warning
MIN_SPEECH_RATIO = 0.45  # share of frames that are speech


def ffmpeg_path() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is not installed or not on PATH; install it first (see README).")
    return exe


def decode(path: str | Path, sr: int) -> np.ndarray:
    """Decode any audio/video file to mono float32 at `sr` Hz."""
    cmd = [ffmpeg_path(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
           "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"ffmpeg could not decode {Path(path).name}: {out.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(out.stdout, dtype=np.float32).copy()


def write_wav(path: str | Path, x: np.ndarray, sr: int) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.clip(x, -1.0, 1.0), sr, subtype="PCM_16")


def wav_bytes(x: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.clip(x, -1.0, 1.0), sr, subtype="PCM_16", format="WAV")
    return buf.getvalue()


def to_mp3(wav: bytes) -> bytes:
    cmd = [ffmpeg_path(), "-v", "error", "-nostdin", "-f", "wav", "-i", "-", "-codec:a", "libmp3lame", "-q:a", "3",
           "-f", "mp3", "-"]
    out = subprocess.run(cmd, input=wav, capture_output=True, check=False)
    if out.returncode != 0:
        raise RuntimeError("ffmpeg could not encode mp3")
    return out.stdout


def db(v: np.ndarray | float) -> np.ndarray | float:
    return 20 * np.log10(np.maximum(v, 1e-10))


def frame_rms_db(x: np.ndarray, sr: int, frame_ms: int = FRAME_MS) -> np.ndarray:
    n = max(1, int(sr * frame_ms / 1000))
    usable = len(x) // n * n
    if usable == 0:
        return np.array([db(np.sqrt(np.mean(x ** 2)) if len(x) else 0.0)])
    frames = x[:usable].reshape(-1, n)
    return db(np.sqrt(np.mean(frames ** 2, axis=1)))


def speech_mask(levels: np.ndarray) -> tuple[np.ndarray, float]:
    """Frames 10 dB above the quiet floor (10th percentile) count as speech."""
    floor = float(np.percentile(levels, 10))
    return levels > max(floor + 10.0, -60.0), floor


@dataclass
class Quality:
    duration_s: float
    rms_db: float
    peak_db: float
    clipped_ratio: float
    speech_ratio: float
    snr_db: float
    verdict: str = "accepted"  # accepted | rejected
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        for k in ("duration_s", "rms_db", "peak_db", "speech_ratio", "snr_db"):
            d[k] = round(d[k], 2)
        d["clipped_ratio"] = round(d["clipped_ratio"], 5)
        return d


def analyse(x: np.ndarray, sr: int, *, min_s: float = 1.5, max_s: float = 20.0) -> Quality:
    duration = len(x) / sr
    if len(x) == 0:
        return Quality(0, -100, -100, 0, 0, 0, "rejected", ["empty"])
    levels = frame_rms_db(x, sr)
    mask, floor = speech_mask(levels)
    speech_db = float(np.median(levels[mask])) if mask.any() else float(levels.max())
    q = Quality(
        duration_s=duration,
        rms_db=float(db(np.sqrt(np.mean(x ** 2)))),
        peak_db=float(db(np.max(np.abs(x)))),
        clipped_ratio=float(np.mean(np.abs(x) >= CLIP_LEVEL)),
        speech_ratio=float(mask.mean()),
        snr_db=speech_db - floor,
    )
    if duration < min_s:
        q.reasons.append("too_short")
    if duration > max_s:
        q.reasons.append("too_long")
    if q.rms_db < MIN_RMS_DB:
        q.reasons.append("too_quiet")
    if q.rms_db > MAX_RMS_DB:
        q.reasons.append("too_loud")
    if q.clipped_ratio > MAX_CLIPPED:
        q.reasons.append("clipping")
    if q.snr_db < MIN_SNR_DB:
        q.reasons.append("noisy")
    elif q.snr_db < WARN_SNR_DB:
        q.warnings.append("some_noise")
    if q.speech_ratio < MIN_SPEECH_RATIO:
        q.reasons.append("too_little_speech")
    if q.reasons:
        q.verdict = "rejected"
    return q


def normalise(x: np.ndarray, sr: int, target_rms_db: float = -20.0, peak_cap_db: float = -1.0) -> np.ndarray:
    """Bring speech to a steady level without clipping."""
    levels = frame_rms_db(x, sr)
    mask, _ = speech_mask(levels)
    speech_rms = 10 ** (float(np.median(levels[mask])) / 20) if mask.any() else float(np.sqrt(np.mean(x ** 2)))
    gain = 10 ** (target_rms_db / 20) / max(speech_rms, 1e-6)
    peak = float(np.max(np.abs(x))) * gain
    cap = 10 ** (peak_cap_db / 20)
    if peak > cap:
        gain *= cap / peak
    return (x * gain).astype(np.float32)


def split_speech(x: np.ndarray, sr: int, *, min_len: float = 2.0, max_len: float = 12.0,
                 min_silence: float = 0.30, pad: float = 0.15) -> list[tuple[int, int]]:
    """Cut a long recording at pauses into clips of `min_len`..`max_len` seconds (sample ranges)."""
    levels = frame_rms_db(x, sr)
    mask, _ = speech_mask(levels)
    hop = int(sr * FRAME_MS / 1000)
    min_sil_frames = max(1, int(min_silence * 1000 / FRAME_MS))

    # speech regions, bridging pauses shorter than min_silence
    regions: list[list[int]] = []
    i, n = 0, len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        start = i
        gap = 0
        j = i
        while j < n and gap < min_sil_frames:
            gap = 0 if mask[j] else gap + 1
            j += 1
        end = j - gap
        regions.append([start, end])
        i = j

    # merge regions into clips no longer than max_len, splitting very long regions at their quietest frame
    clips: list[tuple[int, int]] = []
    max_f = int(max_len * 1000 / FRAME_MS)
    min_f = int(min_len * 1000 / FRAME_MS)
    cur: list[int] | None = None
    for s, e in regions:
        while e - s > max_f:  # one region longer than a clip: cut at the quietest point in its second half
            lo = s + max_f // 2
            cut = lo + int(np.argmin(levels[lo:s + max_f]))
            clips.append((s, cut))
            s = cut
        if cur is None:
            cur = [s, e]
        elif e - cur[0] <= max_f:
            cur[1] = e
        else:
            clips.append((cur[0], cur[1]))
            cur = [s, e]
    if cur is not None:
        clips.append((cur[0], cur[1]))

    p = int(pad * sr)
    out = []
    for s, e in clips:
        if e - s < min_f:
            continue
        out.append((max(0, s * hop - p), min(len(x), e * hop + p)))
    return out
