import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_router
from app.core import problems
from app.core.config import check_data_key, check_production_settings, get_settings
from app.core.idempotency import IdempotencyMiddleware
from app.core.rate_limit import RateLimitHeaders
from app.mcp.server import router as mcp_router

check_production_settings(get_settings())
check_data_key(get_settings())



@asynccontextmanager
async def lifespan(_app: FastAPI):
    """SPIDY_WORKER_MODE=inline runs the background worker in this process (ADR 0012)."""
    settings = get_settings()
    if settings.worker_mode != "inline":
        yield
        return
    from app.db.session import get_worker_session_factory
    from app.worker.runner import run_forever

    stop = asyncio.Event()
    task = asyncio.create_task(run_forever(get_worker_session_factory(), poll_seconds=settings.worker_poll_seconds, stop=stop))
    try:
        yield
    finally:
        stop.set()
        await task


app = FastAPI(title="SPIDY Backend", version="0.1.0", lifespan=lifespan)
problems.install(app)  # RFC 9457 Problem Details for every error (ADR 0011)
app.add_middleware(IdempotencyMiddleware)  # Idempotency-Key on side-effecting requests (ADR 0011)
app.add_middleware(RateLimitHeaders)  # RateLimit-* headers on counted requests (§14.7, ADR 0028)
_origins = get_settings().cors_origin_list
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id",
                       "X-Spidy-Device", "X-Spidy-Timestamp", "X-Spidy-Nonce", "X-Spidy-Signature",
                       "X-Spidy-StepUp", "Last-Event-ID"],
        expose_headers=["Retry-After", "X-Trace-Id", "Idempotent-Replayed",
                        "RateLimit-Limit", "RateLimit-Remaining", "RateLimit-Reset"],
        allow_credentials=False,  # bearer tokens, not cookies
    )

app.include_router(api_router)
app.include_router(mcp_router)



@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "product": "personal"}


# The entry's React Native web app (Expo export), when built into the image:
# served at "/" from the same origin as the API. Mounted last so every API
# route above wins. Without it (local development), "/" says where the app runs.
_web_dist = get_settings().web_dist
if _web_dist and (Path(_web_dist) / "index.html").is_file():
    app.mount("/", StaticFiles(directory=_web_dist, html=True), name="web")
else:

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {"service": "SPIDY Personal API", "app": "run the Expo app in app/ (npm run web)"}
