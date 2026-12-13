"""Runs the web checks against a scratch build of the app (tracker W62).

Usage, from the repo root, with the backend's Python (it needs the backend's
packages and `websockets`):

    backend/.venv/Scripts/python webcheck/run.py                 # Windows
    backend/.venv/bin/python webcheck/run.py --chrome google-chrome

Steps:
1. exports the Expo web app to `<out>/web` (`EXPO_PUBLIC_SPIDY_API_URL=same-origin`);
   `--web DIR` reuses an export instead;
2. migrates a new SQLite database, `<out>/webcheck.db`;
3. starts the backend with a MOCK chat model on `--port` (default 8002), serving the export;
4. runs each check in its own headless Chrome profile and records the results;
5. stops the backend and Chrome, writes `<out>/results.json` and `<out>/summary.md`,
   and exits 1 if any check failed.

Synthetic data only. Nothing calls Gemini or any other outside service. The
export never goes into `app/dist`.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from webcheck.harness import Chrome, Context, open_page  # noqa: E402

CHECKS = ["core", "chat", "session", "voice", "learn", "caught", "demo"]
# "demo" needs the judge-demo build and server (ADR 0048), so it runs on its own.
DEMO_CHECK = "demo"
WINDOWS_CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe"


def _export(out: Path, demo: bool = False) -> Path:
    web = out / "web"
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if npx is None:
        raise SystemExit("npx not found: install Node 22, or pass --web with an existing export")
    env = {**os.environ, "EXPO_PUBLIC_SPIDY_API_URL": "same-origin", "EXPO_PUBLIC_SPIDY_DEMO": "1" if demo else "0"}
    print("Exporting the web app ...", flush=True)
    subprocess.run([npx, "expo", "export", "--platform", "web", "--output-dir", str(web)],
                   cwd=ROOT / "app", env=env, check=True, stdout=subprocess.DEVNULL)
    return web


def _server_env(db: Path, web: Path, port: int, demo: bool = False) -> dict:
    origin = f"http://localhost:{port}"
    voice_store = db.parent / "voice_store"  # under --out, which must be outside the repository
    return {**os.environ,
            "PYTHONPATH": str(ROOT / "backend"),
            "GEMINI_API_KEY": "",  # the model is a MOCK; never the real key
            "SPIDY_EMBEDDINGS_PROVIDER": "off",
            "SPIDY_DATABASE_URL": f"sqlite+aiosqlite:///{db.as_posix()}",
            # A throwaway SQLite file, allowed for checks only (ADR 0045). Whatever the
            # local .env names, migrations and the server stay on it, never on the
            # hosted database, and objects stay in the local folder, never in Supabase.
            "SPIDY_ALLOW_SQLITE": "true",
            "SPIDY_OPS_DATABASE_URL": "",
            "SPIDY_AUTH_DATABASE_URL": "",
            "SPIDY_WORKER_DATABASE_URL": "",
            "SPIDY_OBJECT_STORE": "local",
            "SPIDY_WEB_DIST": str(web),
            "SPIDY_CORS_ORIGINS": origin,
            "SPIDY_WEBAUTHN_ORIGINS": origin,
            "SPIDY_WEBAUTHN_RP_ID": "localhost",
            "SPIDY_WORKER_MODE": "inline",
            "SPIDY_NONCE_CACHE_BACKEND": "memory",
            "SPIDY_STATE_BACKEND": "memory",
            # Personal voice on, with synthetic audio only (ADR 0041, D-V2) and the MOCK provider.
            "SPIDY_VOICE_ENABLED": "true",
            "SPIDY_VOICE_STORE_DIR": str(voice_store),
            "SPIDY_VOICE_PROVIDER": "fake",
            "SPIDY_DEMO_MODE": "true" if demo else "false",
            "WEBCHECK_PORT": str(port)}


def synthetic_microphone(out: Path) -> Path:
    """A 6-second WAV for Chrome to play as the microphone: a 220 Hz tone in half-second
    bursts with short gaps. Synthetic: no voice is recorded (D-V2)."""
    import math
    import wave
    from array import array

    rate, path = 48_000, out / "synthetic-microphone.wav"
    samples = array("h", (int(6000 * math.sin(2 * math.pi * 220 * i / rate)) if (i / rate) % 0.75 < 0.5 else 0
                          for i in range(6 * rate)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


def _wait_healthy(port: int, proc: subprocess.Popen) -> None:
    for _ in range(120):
        if proc.poll() is not None:
            raise SystemExit("the backend stopped while starting")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)
            return
        except Exception:  # noqa: BLE001 - still starting
            time.sleep(0.5)
    raise SystemExit("the backend did not answer /health")


async def _run_check(name: str, chrome_exe: str, url: str, db: Path, out: Path, port: int) -> list[dict]:
    module = importlib.import_module(f"webcheck.checks.{name}")
    check_out = out / name
    check_out.mkdir(parents=True, exist_ok=True)
    chrome = Chrome(chrome_exe, check_out / "profile", port, fake_audio=synthetic_microphone(out))
    ctx = None
    try:
        ws, page = await open_page(chrome, check_out)
        async with ws:
            ctx = Context(page=page, url=url, db_path=db, out=check_out, check_name=name)
            try:
                await module.run(ctx)
            except Exception as e:  # noqa: BLE001 - a crash is a failed check, with its trace
                ctx.check("ran to the end", False, f"{type(e).__name__}: {e}")
                (check_out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            errors = await page.page_errors()
            ctx.check("no page errors", not errors, "; ".join(errors)[:300])
        return ctx.results
    finally:
        chrome.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("checks", nargs="*", default=CHECKS, help=f"which checks (default: {' '.join(CHECKS)})")
    ap.add_argument("--chrome", default=WINDOWS_CHROME if Path(WINDOWS_CHROME).exists() else "google-chrome")
    ap.add_argument("--port", type=int, default=8002, help="the backend's port (not 8001, 8081 or 8010)")
    ap.add_argument("--out", type=Path, default=None, help="results folder (default: a new temporary folder)")
    ap.add_argument("--web", type=Path, default=None, help="reuse this web export instead of exporting")
    args = ap.parse_args()
    unknown = [c for c in args.checks if c not in CHECKS]
    if unknown:
        raise SystemExit(f"unknown checks: {unknown}; choose from {CHECKS}")
    if args.checks == CHECKS:  # the default: every check that runs on the ordinary build
        args.checks = [c for c in CHECKS if c != DEMO_CHECK]
    demo = DEMO_CHECK in args.checks
    if demo and len(args.checks) > 1:
        raise SystemExit("run the demo check on its own: it needs the judge-demo build (ADR 0048)")

    out = (args.out or Path(tempfile.gettempdir()) / f"spidy-webcheck-{time.strftime('%Y%m%d-%H%M%S')}").resolve()
    out.mkdir(parents=True, exist_ok=True)
    web = args.web.resolve() if args.web else _export(out, demo)
    db = out / "webcheck.db"
    db.unlink(missing_ok=True)
    env = _server_env(db, web, args.port, demo)
    print("Migrating a new database ...", flush=True)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log = open(out / "server.log", "w", encoding="utf-8")
    server = subprocess.Popen([sys.executable, str(ROOT / "webcheck" / "mock_server.py")], cwd=ROOT / "backend",
                              env=env, stdout=log, stderr=subprocess.STDOUT)
    results: list[dict] = []
    try:
        _wait_healthy(args.port, server)
        url = f"http://localhost:{args.port}/"
        for i, name in enumerate(args.checks):
            results += asyncio.run(_run_check(name, args.chrome, url, db, out, 9340 + i))
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()

    passed = sum(r["ok"] for r in results)
    (out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Web checks, {time.strftime('%d %b %Y %H:%M')}", "",
             f"**{passed} / {len(results)} passed.** MOCK chat model, synthetic data, headless Chrome.", "",
             "| Check | Result | Note |", "|---|---|---|"]
    lines += [f"| {r['check']}: {r['name']} | {'pass' if r['ok'] else '**FAIL**'} | {r['note']} |" for r in results]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{passed}/{len(results)} passed. Results in {out}", flush=True)
    return 0 if results and passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
