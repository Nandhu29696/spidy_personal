"""The voice server SPIDY calls: POST /v1/tts -> audio in the consented speaker's voice.

Safety by design:
- every call needs the bearer token (VOICE_API_TOKEN, at least 32 characters);
- voices are made on the server: with the CLI, or through the admin API (admin.py), which
  is off by default, needs its own secret and the speaker's recorded consent, so this
  cannot be used as an open cloning service;
- consent is re-checked on every call: revoking it stops the voice at once;
- every response says it is AI-generated (X-AI-Generated header);
- the audit log keeps who/when/how much, never the text.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import admin, consent, jobs, speak, voices
from .config import get_settings
from .engines import EngineUnavailable, UnsupportedLanguage, get_engine

_hits: deque[float] = deque()


def _settings_ok() -> None:
    token = get_settings().api_token
    if not token or len(token) < 32:
        raise RuntimeError("VOICE_API_TOKEN must be set to a random secret of at least 32 characters "
                           "(e.g. python -c \"import secrets; print(secrets.token_urlsafe(32))\")")


@asynccontextmanager
async def _lifespan(_: FastAPI):
    _settings_ok()
    admin.check_settings()
    get_settings().data_dir.mkdir(parents=True, exist_ok=True)
    if get_settings().remote_training:
        jobs.start_worker()
    yield


app = FastAPI(title="SPIDY Voice", version="1.1.0", docs_url=None, redoc_url=None, lifespan=_lifespan)
app.include_router(admin.router)


def auth(request: Request) -> str:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    expected = get_settings().api_token or ""
    if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "missing or wrong bearer token")
    now = time.monotonic()
    while _hits and now - _hits[0] > 60:
        _hits.popleft()
    if len(_hits) >= get_settings().rate_per_minute:
        raise HTTPException(429, "too many requests; try again in a minute")
    _hits.append(now)
    return hashlib.sha256(token.encode()).hexdigest()[:12]


def _audit(event: dict) -> None:
    path: Path = get_settings().audit_log
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), **event}) + "\n")


class TTSRequest(BaseModel):
    voice: str = Field(..., max_length=48)
    text: str = Field(..., min_length=1)
    language: str = Field("en", max_length=8)
    speed: float = Field(1.0, ge=0.7, le=1.3)
    format: Literal["wav", "mp3"] = "wav"


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "voices": len(voices.list_all())}


@app.get("/v1/voices")
def list_voices(_: str = Depends(auth)) -> list[dict]:
    out = voices.list_all()
    for v in out:
        try:
            v["licence"] = get_engine(v["engine"]).commercial_use
        except EngineUnavailable:
            v["licence"] = "engine not installed"
    return out


@app.post("/v1/tts")
async def tts(req: TTSRequest, who: str = Depends(auth)) -> Response:
    if len(req.text) > get_settings().max_chars:
        raise HTTPException(413, f"text longer than {get_settings().max_chars} characters")
    started = time.perf_counter()
    try:
        x, sr = await run_in_threadpool(speak.synthesize, req.voice, req.text, language=req.language, speed=req.speed)
        body, media = await run_in_threadpool(speak.encode, x, sr, req.format)
    except voices.VoiceError as e:
        raise HTTPException(404, str(e)) from e
    except consent.ConsentError as e:
        _audit({"event": "refused_no_consent", "voice": req.voice, "client": who})
        raise HTTPException(403, str(e)) from e
    except UnsupportedLanguage as e:
        raise HTTPException(422, str(e)) from e
    except EngineUnavailable as e:
        raise HTTPException(503, str(e)) from e
    ms = int((time.perf_counter() - started) * 1000)
    seconds = round(len(x) / sr, 2)
    _audit({"event": "tts", "voice": req.voice, "client": who, "chars": len(req.text), "language": req.language,
            "audio_s": seconds, "ms": ms})
    return Response(body, media_type=media, headers={
        "X-AI-Generated": "true", "X-Voice": req.voice, "X-Audio-Seconds": str(seconds), "X-Synthesis-Ms": str(ms),
        "Cache-Control": "no-store"})


PLAYGROUND = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SPIDY Voice</title>
<style>body{font:16px system-ui;max-width:640px;margin:32px auto;padding:0 16px;color:#1D2420;background:#F6F3EE}
input,select,textarea,button{font:inherit;width:100%;box-sizing:border-box;margin:6px 0 14px;padding:10px;
border:1px solid #8C8475;border-radius:10px;background:#fff}button{background:#0E7A6C;color:#fff;border:0;cursor:pointer}
small{color:#5A635E}</style></head><body>
<h1>SPIDY Voice</h1><p><small>Test page. Audio made here is AI-generated speech.</small></p>
<label>Server token<input id="t" type="password" autocomplete="off"></label>
<button onclick="load()">Load voices</button>
<label>Voice<select id="v"></select></label>
<label>Language<input id="l" value="en"></label>
<label>Speed<input id="s" type="number" min="0.7" max="1.3" step="0.05" value="1"></label>
<label>Text<textarea id="x" rows="4">Good morning. You have three important tasks today.</textarea></label>
<button onclick="say()">Speak</button><p id="m"></p><audio id="a" controls></audio>
<script>
const h=()=>({"Authorization":"Bearer "+document.getElementById("t").value,"Content-Type":"application/json"});
const m=t=>document.getElementById("m").textContent=t;
async function load(){const r=await fetch("/v1/voices",{headers:h()});if(!r.ok)return m("Error "+r.status);
const v=await r.json();document.getElementById("v").innerHTML=v.map(x=>`<option ${x.usable?"":"disabled"}>${x.name}</option>`).join("");
m(v.length+" voice(s)");}
async function say(){m("Speaking...");const r=await fetch("/v1/tts",{method:"POST",headers:h(),body:JSON.stringify({
voice:document.getElementById("v").value,text:document.getElementById("x").value,language:document.getElementById("l").value,
speed:parseFloat(document.getElementById("s").value),format:"mp3"})});
if(!r.ok){return m("Error "+r.status+": "+(await r.text()));}
const b=await r.blob();const a=document.getElementById("a");a.src=URL.createObjectURL(b);a.play();
m("Done in "+r.headers.get("X-Synthesis-Ms")+" ms (AI-generated)");}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def playground() -> str:
    return PLAYGROUND
