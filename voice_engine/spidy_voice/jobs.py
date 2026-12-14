"""Training jobs for the admin API: one worker thread, one job at a time, state kept as JSON.

A job turns a consented speaker's uploaded recordings into a voice:

  prepare (clean, cut, check; transcribe for fine-tune routes)
    -> check there is enough clean speech for the route
    -> train (fine-tune routes only; needs a GPU)
    -> voice create
    -> speak a test sentence (proves the voice works before SPIDY uses it)

Every step runs the CLI in a subprocess, so a heavy engine never loads into the
server process and a crash in training cannot take the server down. Logs go to
data/jobs/<id>.log and never contain the recordings' text.
"""

from __future__ import annotations

import importlib.util
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import consent
from .config import get_settings, torch_device
from .engines.chatterbox import MULTI as CHATTERBOX_LANGS
from .engines.xtts import LANGS as XTTS_LANGS


@dataclass(frozen=True)
class Route:
    key: str
    engine: str
    kind: str              # zero-shot | instant | fine-tune | mock
    min_seconds: int
    languages: tuple[str, ...]  # empty = any language the speaker records in
    licence: str
    gpu: bool = False

    @property
    def transcribe(self) -> bool:
        return self.kind == "fine-tune"


# min_seconds are Assumptions, the same as prepare.NEEDS, except ElevenLabs IVC (its docs: 1-2 min).
ROUTES: dict[str, Route] = {r.key: r for r in (
    Route("xtts", "xtts", "zero-shot", 10, XTTS_LANGS,
          "Coqui Public Model Licence: NON-COMMERCIAL use only"),
    Route("chatterbox", "chatterbox", "zero-shot", 10, CHATTERBOX_LANGS,
          "MIT (output carries an inaudible PerTh watermark)"),
    Route("elevenlabs", "elevenlabs", "instant", 60, (),
          "ElevenLabs terms; voice data is sent to ElevenLabs (outside the UAE)"),
    Route("xtts-finetune", "xtts", "fine-tune", 10 * 60, XTTS_LANGS,
          "Coqui Public Model Licence: NON-COMMERCIAL use only", gpu=True),
    Route("piper", "piper", "fine-tune", 30 * 60, (),
          "piper-tts GPL-3.0; check the base checkpoint's dataset licence", gpu=True),
    Route("fake", "fake", "mock", 10, (), "MOCK: a sine tone, not a voice"),
)}


def availability(route: Route) -> tuple[bool, str | None]:
    """Can this server run the route right now? (False, why) if not."""
    s = get_settings()
    has = importlib.util.find_spec
    if route.key == "fake":
        return (True, None) if s.allow_fake_engine else (False, "mock engine is off (VOICE_ALLOW_FAKE_ENGINE)")
    if route.engine == "xtts":
        if not has("TTS"):
            return False, "coqui-tts is not installed on the voice server"
        if os.environ.get("COQUI_TOS_AGREED") != "1":
            return False, "the server owner has not accepted the XTTS non-commercial licence (COQUI_TOS_AGREED=1)"
    if route.engine == "chatterbox" and not has("chatterbox"):
        return False, "chatterbox-tts is not installed on the voice server"
    if route.engine == "elevenlabs" and not (has("httpx") and s.elevenlabs_api_key):
        return False, "ELEVENLABS_API_KEY is not set on the voice server"
    if route.engine == "piper":
        if not (s.piper_train_python and s.piper_base_ckpt):
            return False, "Piper training is not set up (VOICE_PIPER_TRAIN_PYTHON, VOICE_PIPER_BASE_CKPT)"
        if not has("piper") and not has("piper_tts"):
            return False, "piper-tts is not installed on the voice server"
    if route.transcribe and not has("faster_whisper"):
        return False, "faster-whisper is needed to transcribe the recordings for fine-tuning"
    if route.gpu and torch_device(s.device) != "cuda":
        return False, "fine-tuning needs an NVIDIA GPU on the voice server"
    return True, None


def capabilities() -> list[dict]:
    out = []
    for r in ROUTES.values():
        ok, why = availability(r)
        if r.key == "fake" and not ok:
            continue  # the mock route is only listed where it is switched on
        out.append({"route": r.key, "engine": r.engine, "kind": r.kind, "min_seconds": r.min_seconds,
                    "languages": list(r.languages), "licence": r.licence, "gpu": r.gpu,
                    "available": ok, "unavailable_reason": why})
    return out


# ----------------------------------------------------------------------------- job records

TERMINAL = ("succeeded", "failed", "cancelled")
_JOB_ID = re.compile(r"j[0-9a-f]{16}")


class JobError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _path(job_id: str) -> Path:
    if not _JOB_ID.fullmatch(job_id):
        raise JobError(404, "job not found")
    return get_settings().jobs_dir / f"{job_id}.json"


def load(job_id: str) -> dict:
    p = _path(job_id)
    if not p.is_file():
        raise JobError(404, "job not found")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(job: dict) -> None:
    p = _path(job["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, indent=2), encoding="utf-8")
    tmp.replace(p)


def _update(job_id: str, **fields) -> dict:
    with _lock:
        job = load(job_id)
        job.update(fields)
        _save(job)
        return job


def all_jobs() -> list[dict]:
    d = get_settings().jobs_dir
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("j*.json"))] if d.is_dir() else []


def active_for(speaker: str) -> dict | None:
    sid = consent.speaker_id(speaker)
    return next((j for j in all_jobs() if j["speaker"] == sid and j["state"] not in TERMINAL), None)


# ----------------------------------------------------------------------------- worker

_lock = threading.RLock()
_queue: "queue.Queue[str]" = queue.Queue()
_worker: threading.Thread | None = None
_running: dict[str, subprocess.Popen] = {}
_cancelled: set[str] = set()


def start_worker() -> None:
    """Start the worker (idempotent). Jobs left running by a previous process are marked failed;
    queued ones are queued again."""
    global _worker
    with _lock:
        if _worker and _worker.is_alive():
            return
        for j in all_jobs():
            if j["state"] == "running":
                j.update(state="failed", error="the voice server restarted during this job; start it again",
                         finished_at=_now())
                _save(j)
            elif j["state"] == "queued":
                _queue.put(j["id"])
        _worker = threading.Thread(target=_loop, name="spidy-voice-jobs", daemon=True)
        _worker.start()


def submit(speaker: str, route_key: str, voice: str, language: str) -> dict:
    route = ROUTES.get(route_key)
    if route is None:
        raise JobError(422, f"unknown route {route_key!r}")
    ok, why = availability(route)
    if not ok:
        raise JobError(409, why or "route unavailable")
    if route.languages and language not in route.languages:
        raise JobError(422, f"{route.key} does not speak {language!r}")
    from .voices import voice_name

    voice_name(voice)
    c = consent.require(speaker)
    with _lock:
        if active_for(speaker):
            raise JobError(409, "this speaker already has a training job in progress")
        job = {"id": "j" + uuid.uuid4().hex[:16], "speaker": c.data["speaker_id"], "route": route.key,
               "voice": voice, "language": language, "state": "queued", "step": None,
               "consent_record_sha256": c.record_sha256, "created_at": _now(), "started_at": None,
               "finished_at": None, "error": None, "accepted_seconds": None}
        _save(job)
    _queue.put(job["id"])
    start_worker()
    return job


def cancel_for(speaker: str) -> None:
    """Stop the speaker's queued or running job (used when consent is revoked)."""
    job = active_for(speaker)
    if not job:
        return
    with _lock:
        _cancelled.add(job["id"])
        proc = _running.get(job["id"])
    if proc and proc.poll() is None:
        proc.kill()
    if job["state"] == "queued":
        _update(job["id"], state="cancelled", finished_at=_now(), error="consent was withdrawn")


def _loop() -> None:
    while True:
        job_id = _queue.get()
        try:
            _run(job_id)
        except Exception as e:  # noqa: BLE001 - a broken job must never stop the worker
            try:
                _update(job_id, state="failed", error=f"internal error: {type(e).__name__}", finished_at=_now())
            except Exception:  # noqa: BLE001
                pass
        finally:
            _queue.task_done()


class _Stop(Exception):
    pass


def _cli(job_id: str, args: list[str]) -> None:
    if job_id in _cancelled:
        raise _Stop()
    s = get_settings()
    log = s.jobs_dir / f"{job_id}.log"
    env = {**os.environ, "VOICE_DATA_DIR": str(s.data_dir), "PYTHONUNBUFFERED": "1"}
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n$ spidy-voice {' '.join(a for a in args[:2])} ...\n")
        fh.flush()
        proc = subprocess.Popen([sys.executable, "-m", "spidy_voice", *args], stdout=fh, stderr=subprocess.STDOUT,
                                env=env, cwd=str(Path(__file__).resolve().parents[1]))
        with _lock:
            _running[job_id] = proc
        try:
            code = proc.wait()
        finally:
            with _lock:
                _running.pop(job_id, None)
    if job_id in _cancelled:
        raise _Stop()
    if code != 0:
        raise RuntimeError(_last_error(log) or f"step failed (exit {code})")


def _last_error(log: Path) -> str | None:
    lines = [ln.strip() for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.startswith("error:"):
            return ln[6:].strip()[:300]
    return lines[-1][:300] if lines else None


def _run(job_id: str) -> None:
    job = load(job_id)
    if job["state"] != "queued":
        return
    route = ROUTES[job["route"]]
    sp, voice, lang = job["speaker"], job["voice"], job["language"]
    _update(job_id, state="running", started_at=_now(), step="prepare")
    s = get_settings()
    try:
        consent.require(sp, job["consent_record_sha256"])
        _cli(job_id, ["prepare", "--speaker", sp, "--language", lang]
             + ([] if route.transcribe else ["--no-transcribe"]))
        report = json.loads((consent.speaker_dir(sp) / "dataset" / "report.json").read_text(encoding="utf-8"))
        secs = float(report["accepted_seconds"])
        _update(job_id, accepted_seconds=secs)
        if secs < route.min_seconds:
            raise RuntimeError(f"only {secs:.0f} s of clean speech was accepted; {route.key} needs "
                               f"{route.min_seconds} s. Record more takes and train again.")

        create = ["voice", "create", "--name", voice, "--speaker", sp, "--engine", route.engine,
                  "--languages", lang]
        run_dir = s.runs_dir / job_id
        if route.key == "xtts-finetune":
            _update(job_id, step="train")
            _cli(job_id, ["train", "xtts", "--speaker", sp, "--out", str(run_dir), "--language", lang])
            create += ["--checkpoint", str(run_dir)]
        elif route.key == "piper":
            _update(job_id, step="train")
            _cli(job_id, ["train", "piper", "--speaker", sp, "--out", str(run_dir), "--language", lang,
                          "--base-ckpt", s.piper_base_ckpt or "", "--python", s.piper_train_python or ""])
            onnx = sorted(run_dir.glob("*.onnx"))
            if not onnx:
                raise RuntimeError("Piper training finished without an exported .onnx")
            create += ["--onnx", str(onnx[-1]), "--base-checkpoint", Path(s.piper_base_ckpt or "").name]
        elif route.key == "elevenlabs":
            create += ["--display-name", f"spidy-{sp}"]

        _update(job_id, step="create")
        _remove_voice(voice)
        _cli(job_id, create)

        _update(job_id, step="test")
        sample = s.jobs_dir / f"{job_id}.test.wav"
        _cli(job_id, ["say", "--voice", voice, "--text", TEST_SENTENCE.get(lang, TEST_SENTENCE["en"]),
                      "--language", lang, "--out", str(sample)])
        sample.unlink(missing_ok=True)
        _update(job_id, state="succeeded", step=None, finished_at=_now())
    except _Stop:
        _remove_voice(voice)
        _update(job_id, state="cancelled", finished_at=_now(), error="consent was withdrawn")
    except Exception as e:  # noqa: BLE001
        _update(job_id, state="failed", finished_at=_now(), error=str(e)[:500])
    finally:
        _cancelled.discard(job_id)
        shutil.rmtree(s.runs_dir / job_id / "cache", ignore_errors=True)


TEST_SENTENCE = {"en": "This is a short test of the new voice.", "hi": "यह नई आवाज़ का एक छोटा परीक्षण है।",
                 "ta": "இது புதிய குரலின் ஒரு சிறிய சோதனை."}


def _remove_voice(name: str) -> None:
    from . import voices
    from .engines import get_engine

    try:
        v = voices.load(name, check_consent=False)
    except voices.VoiceError:
        return
    try:
        get_engine(v.engine).delete(v)
    except Exception:  # noqa: BLE001 - provider cleanup is best effort; the local voice is removed anyway
        pass
    voices.delete(name)
