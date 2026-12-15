"""Reading a WAV take and judging its quality (ADR 0041; voice roadmap V1, V2).

Only PCM WAV is accepted. The app turns what the browser records into 16-bit
PCM WAV before sending it, so the server needs no decoder (no ffmpeg, no ML).

The analyser is energy-based. It measures:
- the level: RMS and peak in dBFS;
- clipping: the share of samples at full scale;
- speech: 20 ms frames louder than the quiet floor by 10 dB, a simple voice
  activity detector;
- noise: the loud frames against the quiet ones, as an SNR estimate.

It cannot tell speech from any other steady sound (a test tone passes as
speech). Telling one speaker from another is V4. Every threshold is a Target
(an Assumption), to be calibrated on synthetic voices in V2.
"""

from __future__ import annotations

import io
import math
import struct
import wave
from array import array
from dataclasses import asdict, dataclass, field

ANALYSER_VERSION = "energy-1"
FRAME_SECONDS = 0.02
FULL_SCALE = 32768.0
SILENCE_DBFS = -90.0

# Targets (Assumptions): calibrated in V2.
MIN_SAMPLE_RATE = 16_000
TOO_QUIET_DBFS = -40.0  # speech RMS below this
TOO_LOUD_DBFS = -3.0  # speech RMS above this
CLIPPING_RATIO = 0.001
MIN_SNR_DB = 15.0
MIN_SPEECH_RATIO = 0.3
SPEECH_OVER_FLOOR_DB = 10.0


class AudioUnreadable(ValueError):
    """Not a PCM WAV file the analyser can read."""


@dataclass
class Pcm:
    sample_rate: int
    channels: int
    samples: array  # mono, 16-bit

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate if self.sample_rate else 0.0


@dataclass
class QualityReport:
    sample_rate: int
    channels: int
    duration_s: float
    rms_dbfs: float
    peak_dbfs: float
    clipped_ratio: float
    snr_db: float
    speech_ratio: float
    verdict: str
    reasons: list[str] = field(default_factory=list)
    single_speaker: bool | None = None  # not checked before V4
    analyser_version: str = ANALYSER_VERSION

    def as_dict(self) -> dict:
        return asdict(self)


def read_wav(data: bytes) -> Pcm:
    """Decode PCM WAV (8, 16, 24 or 32 bit, any channel count) to 16-bit mono."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate, channels, width, frames = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError, struct.error) as exc:
        raise AudioUnreadable(str(exc)) from exc
    if rate <= 0 or channels <= 0 or width not in (1, 2, 3, 4):
        raise AudioUnreadable("unsupported WAV layout")
    count = len(raw) // width
    if width == 2:
        values = array("h", raw[: count * 2])
    elif width == 1:  # unsigned 8-bit
        values = array("h", ((b - 128) << 8 for b in raw))
    elif width == 3:
        values = array("h", (int.from_bytes(raw[i:i + 3], "little", signed=True) >> 8 for i in range(0, count * 3, 3)))
    else:
        values = array("h", (v >> 16 for v in array("i", raw[: count * 4])))
    if channels > 1:  # keep the first channel
        values = values[::channels]
    return Pcm(rate, channels, values)


def _dbfs(value: float) -> float:
    return 20 * math.log10(value / FULL_SCALE) if value > 0 else SILENCE_DBFS


def analyse(pcm: Pcm, *, min_seconds: float, max_seconds: float) -> QualityReport:
    samples = pcm.samples
    n = len(samples)
    frame = max(1, int(pcm.sample_rate * FRAME_SECONDS))
    frame_db: list[float] = []
    for start in range(0, n - frame + 1, frame):
        chunk = samples[start:start + frame]
        frame_db.append(_dbfs(math.sqrt(sum(v * v for v in chunk) / frame)))
    peak = max((abs(v) for v in samples), default=0)
    clipped = sum(1 for v in samples if v >= 32766 or v <= -32767) / n if n else 0.0

    if frame_db:
        floor = sorted(frame_db)[len(frame_db) // 10]  # the quiet floor: the 10th percentile
        speech = [d for d in frame_db if d > max(floor + SPEECH_OVER_FLOOR_DB, -60.0)]
        quiet = [d for d in frame_db if d <= max(floor + SPEECH_OVER_FLOOR_DB, -60.0)]
        speech_ratio = len(speech) / len(frame_db)
        level = _power_mean(speech) if speech else _power_mean(frame_db)
        noise = _power_mean(quiet) if quiet else SILENCE_DBFS
        snr = level - noise if speech else 0.0
    else:
        speech_ratio, level, snr = 0.0, SILENCE_DBFS, 0.0

    reasons = []
    if pcm.duration_s < min_seconds:
        reasons.append("too_short")
    if pcm.duration_s > max_seconds:
        reasons.append("too_long")
    if pcm.sample_rate < MIN_SAMPLE_RATE:
        reasons.append("low_sample_rate")
    if level < TOO_QUIET_DBFS:
        reasons.append("too_quiet")
    elif level > TOO_LOUD_DBFS:
        reasons.append("too_loud")
    if clipped > CLIPPING_RATIO:
        reasons.append("clipping")
    if speech_ratio < MIN_SPEECH_RATIO:
        reasons.append("too_little_speech")
    elif snr < MIN_SNR_DB:
        reasons.append("noisy")
    return QualityReport(
        sample_rate=pcm.sample_rate, channels=pcm.channels, duration_s=round(pcm.duration_s, 2),
        rms_dbfs=round(level, 1), peak_dbfs=round(_dbfs(peak), 1), clipped_ratio=round(clipped, 4),
        snr_db=round(min(snr, 99.0), 1), speech_ratio=round(speech_ratio, 2),
        verdict="rejected" if reasons else "accepted", reasons=reasons)


def _power_mean(levels: list[float]) -> float:
    """The level of the frames together (mean power, back in dB)."""
    return 10 * math.log10(sum(10 ** (d / 10) for d in levels) / len(levels))


def make_wav(samples, sample_rate: int = 48_000) -> bytes:
    """16-bit mono PCM WAV from integer samples (tests, the fake provider)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(array("h", (max(-32768, min(32767, int(v))) for v in samples)).tobytes())
    return buffer.getvalue()
