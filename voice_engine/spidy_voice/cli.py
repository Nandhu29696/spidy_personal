"""spidy-voice: consent -> prepare -> (train) -> voice create -> say / serve.

Run `python -m spidy_voice --help` or `python -m spidy_voice <command> --help`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import shutil
import sys
from pathlib import Path

from . import consent, prepare, voices
from .config import get_settings, torch_device
from .engines import NAMES, EngineUnavailable, get_engine


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False) if not isinstance(obj, str) else obj)


def cmd_doctor(_a) -> int:
    s = get_settings()
    checks = {
        "python": sys.version.split()[0],
        "ffmpeg": shutil.which("ffmpeg") or "MISSING (required)",
        "data_dir": str(s.data_dir),
        "api_token_set": bool(s.api_token and len(s.api_token) >= 32),
        "device": torch_device(s.device),
        "faster_whisper (transcripts, consent check)": bool(importlib.util.find_spec("faster_whisper")),
        "engine xtts (coqui-tts)": bool(importlib.util.find_spec("TTS")),
        "engine chatterbox (chatterbox-tts)": bool(importlib.util.find_spec("chatterbox")),
        "engine piper (piper-tts)": bool(importlib.util.find_spec("piper_tts") or importlib.util.find_spec("piper")),
        "engine elevenlabs (httpx + ELEVENLABS_API_KEY)": bool(importlib.util.find_spec("httpx") and s.elevenlabs_api_key),
    }
    _print(checks)
    return 0 if shutil.which("ffmpeg") else 1


def cmd_token(_a) -> int:
    print(secrets.token_urlsafe(32))
    return 0


def cmd_consent(a) -> int:
    if a.action == "line":
        print("Ask the speaker to read this aloud, clearly, and record it:\n")
        print("  " + consent.SPOKEN_LINE.format(full_name=a.full_name, owner=a.owner))
        print("\nShe should also read and agree to the full statement:\n")
        print("  " + consent.STATEMENT.format(full_name=a.full_name, owner=a.owner))
        return 0
    if a.action == "create":
        c = consent.create(a.speaker, full_name=a.full_name, owner=a.owner, relationship=a.relationship,
                           audio=Path(a.audio), language=a.language, check_transcript=not a.no_check)
        _print({"speaker": c.data["speaker_id"], "transcript_check": c.data["transcript_check"]["status"],
                "record_sha256": c.record_sha256})
        return 0
    if a.action == "show":
        _print(consent.load(a.speaker).data)
        return 0
    if a.action == "revoke":
        c = consent.revoke(a.speaker)
        _print({"speaker": c.data["speaker_id"], "revoked_at": c.data["revoked_at"],
                "note": "every voice of this speaker stops working now; delete them with `voice delete`"})
        return 0
    return 2


def cmd_prepare(a) -> int:
    r = prepare.prepare(a.speaker, inputs=[Path(p) for p in a.input or []], language=a.language,
                        transcribe=not a.no_transcribe)
    _print({k: r[k] for k in ("accepted_clips", "accepted_seconds", "rejected_reasons", "warnings", "transcribed",
                              "reference_clips")})
    for x in r["readiness"]:
        print(f"  {'OK ' if x['ok'] else '-- '} {x['route']}")
    print(f"\nFull report: {consent.speaker_dir(a.speaker) / 'dataset' / 'report.md'}")
    return 0


def cmd_voice(a) -> int:
    if a.action == "list":
        _print(voices.list_all())
        return 0
    if a.action == "delete":
        v = voices.load(a.name, check_consent=False)
        get_engine(v.engine).delete(v)
        voices.delete(a.name)
        print(f"deleted voice {a.name}")
        return 0
    # create
    engine = get_engine(a.engine)
    ds = consent.speaker_dir(a.speaker) / "dataset"
    if a.engine != "piper" and not ds.is_dir():
        raise SystemExit("no dataset; run `prepare` first")
    opts = {k: v for k, v in vars(a).items() if v is not None and k not in ("func", "action", "name", "speaker",
                                                                             "engine", "languages")}
    vdir = voices.voice_dir(a.name)
    vdir.mkdir(parents=True, exist_ok=True)
    try:
        cfg = engine.create(vdir, ds, opts)
    except Exception:
        shutil.rmtree(vdir, ignore_errors=True)
        raise
    langs = [x.strip() for x in (a.languages or "en").split(",") if x.strip()]
    v = voices.save(a.name, speaker=a.speaker, engine=a.engine, languages=langs, config=cfg,
                    notes={"commercial_use": engine.commercial_use})
    _print({"voice": v.name, "engine": v.engine, "languages": langs, "licence": engine.commercial_use})
    return 0


def cmd_train(a) -> int:
    from . import train

    if a.engine == "xtts":
        out = train.train_xtts(a.speaker, Path(a.out), language=a.language, epochs=a.epochs,
                               batch_size=a.batch_size or 3, grad_accum=a.grad_accum)
    else:
        if not a.base_ckpt:
            raise SystemExit("--base-ckpt is required for piper (a medium checkpoint from "
                             "https://huggingface.co/datasets/rhasspy/piper-checkpoints; check its licence)")
        out = train.train_piper(a.speaker, Path(a.out), dry_run=a.dry_run, base_ckpt=Path(a.base_ckpt),
                                language=a.language, espeak_voice=a.espeak_voice, epochs=a.epochs,
                                batch_size=a.batch_size or 16, python=a.python)
    print(f"output: {out}")
    return 0


def cmd_say(a) -> int:
    from . import speak

    x, sr = speak.synthesize(a.voice, a.text, language=a.language, speed=a.speed)
    fmt = "mp3" if a.out.lower().endswith(".mp3") else "wav"
    body, _ = speak.encode(x, sr, fmt)
    Path(a.out).write_bytes(body)
    print(f"wrote {a.out} ({len(x) / sr:.1f} s, AI-generated speech)")
    return 0


def cmd_serve(a) -> int:
    import uvicorn

    uvicorn.run("spidy_voice.server:app", host=a.host, port=a.port, proxy_headers=True, forwarded_allow_ips="*")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="spidy-voice", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="check ffmpeg, GPU and which engines are installed").set_defaults(func=cmd_doctor)
    sub.add_parser("token", help="print a new random API token").set_defaults(func=cmd_token)

    c = sub.add_parser("consent", help="the speaker's consent (required before anything else)")
    c.add_argument("action", choices=["line", "create", "show", "revoke"])
    c.add_argument("--speaker", help="short id, e.g. priya")
    c.add_argument("--full-name")
    c.add_argument("--owner", help="whose assistant will use the voice, e.g. Nandha")
    c.add_argument("--relationship", default="partner")
    c.add_argument("--audio", help="recording of the speaker reading the consent line")
    c.add_argument("--language", default="en")
    c.add_argument("--no-check", action="store_true", help="skip the transcript check (not recommended)")
    c.set_defaults(func=cmd_consent)

    pr = sub.add_parser("prepare", help="clean, cut, check and transcribe the recordings into a dataset")
    pr.add_argument("--speaker", required=True)
    pr.add_argument("--input", nargs="*", help="files or folders to add to the speaker's raw recordings")
    pr.add_argument("--language", default="en", help="en, ta, hi ... or auto")
    pr.add_argument("--no-transcribe", action="store_true")
    pr.set_defaults(func=cmd_prepare)

    t = sub.add_parser("train", help="fine-tune a model (GPU machine)")
    t.add_argument("engine", choices=["xtts", "piper"])
    t.add_argument("--speaker", required=True)
    t.add_argument("--out", required=True, help="output folder for the training run")
    t.add_argument("--language", default="en")
    t.add_argument("--epochs", type=int, default=None)
    t.add_argument("--batch-size", type=int)
    t.add_argument("--grad-accum", type=int, default=84, help="xtts only")
    t.add_argument("--base-ckpt", help="piper only: base .ckpt to fine-tune from")
    t.add_argument("--espeak-voice", help="piper only: override the espeak-ng voice (en-us, en-gb, ta, hi)")
    t.add_argument("--python", default="python3", help="piper only: python of the piper1-gpl training venv")
    t.add_argument("--dry-run", action="store_true", help="piper only: print the commands instead of running them")
    t.set_defaults(func=lambda a: cmd_train(_epochs(a)))

    v = sub.add_parser("voice", help="create, list or delete voices")
    v.add_argument("action", choices=["create", "list", "delete"])
    v.add_argument("--name")
    v.add_argument("--speaker")
    v.add_argument("--engine", choices=NAMES)
    v.add_argument("--languages", help="comma list, e.g. en,hi")
    v.add_argument("--refs", type=int, help="xtts: how many reference clips (default 3)")
    v.add_argument("--checkpoint", help="xtts: finetuned run folder or .pth")
    v.add_argument("--base-dir", help="xtts: folder with the base config.json and vocab.json")
    v.add_argument("--temperature", type=float)
    v.add_argument("--model", help="chatterbox: english | turbo | nano | multilingual")
    v.add_argument("--exaggeration", type=float)
    v.add_argument("--cfg-weight", type=float)
    v.add_argument("--onnx", help="piper: exported .onnx")
    v.add_argument("--onnx-config", help="piper: its .onnx.json (default: <onnx>.json)")
    v.add_argument("--base-checkpoint", help="piper: name of the base checkpoint used (for the record)")
    v.add_argument("--base-licence", help="piper: licence of that base checkpoint's dataset")
    v.add_argument("--files", type=int, help="elevenlabs: how many clips to upload (default 10)")
    v.add_argument("--model-id", help="elevenlabs: TTS model (default eleven_multilingual_v2)")
    v.add_argument("--display-name", help="elevenlabs: name shown in the ElevenLabs account")
    v.set_defaults(func=cmd_voice)

    s = sub.add_parser("say", help="speak text into a file")
    s.add_argument("--voice", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--out", default="out.wav")
    s.add_argument("--language", default="en")
    s.add_argument("--speed", type=float, default=1.0)
    s.set_defaults(func=cmd_say)

    sv = sub.add_parser("serve", help="run the HTTP server")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8020)
    sv.set_defaults(func=cmd_serve)
    return p


def _epochs(a):
    if a.epochs is None:
        a.epochs = 10 if a.engine == "xtts" else 2000  # xtts: recipe-style short fine-tune; piper: docs, < ~5 h of audio
    return a


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except (consent.ConsentError, voices.VoiceError, EngineUnavailable, FileNotFoundError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
