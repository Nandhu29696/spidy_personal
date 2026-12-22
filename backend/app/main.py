import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_router
from app.core import problems, shared_state
from app.core.config import check_data_key, check_deployment, check_production_settings, get_settings
from app.core.idempotency import IdempotencyMiddleware
from app.core.rate_limit import RateLimitHeaders
from app.core.safe_errors import install_safe_logging
from app.core.security_headers import SecurityHeaders
from app.db.role_check import check_database_roles
from app.db.session import get_db
from app.mcp.server import router as mcp_router

if get_settings().environment == "production":
    install_safe_logging()  # tracebacks keep the code locations, never the message (audit F3)
check_production_settings(get_settings())
check_data_key(get_settings())
check_deployment(get_settings())
if get_settings().environment == "production" and get_settings().shared_state_backend == "memory":
    # Correct for one process only (ADR 0029): a second API process would not
    # share nonces, rate limits or live-feed signals.
    logging.getLogger("spidy.startup").warning(
        "SPIDY_STATE_BACKEND is memory: run one API process only, or set it to redis")



@asynccontextmanager
async def lifespan(_app: FastAPI):
    """SPIDY_WORKER_MODE=inline runs the background worker in this process (ADR 0012)."""
    settings = get_settings()
    await check_database_roles(settings)
    if settings.worker_mode != "inline":
        yield
        return
    from app.core.bus import get_bus
    from app.db.session import get_worker_session_factory
    from app.worker.runner import run_forever

    stop = asyncio.Event()
    bus = get_bus()  # SPIDY_EVENT_BUS=kafka: relay events, the notifications service handles them (ADR 0047)
    task = asyncio.create_task(run_forever(get_worker_session_factory(), poll_seconds=settings.worker_poll_seconds,
                                           stop=stop, bus=bus))
    try:
        yield
    finally:
        stop.set()
        await task
        if bus is not None:
            await bus.close()


app = FastAPI(title="SPIDY Backend", version="0.1.0", lifespan=lifespan)
problems.install(app)  # RFC 9457 Problem Details for every error (ADR 0011)
app.add_middleware(IdempotencyMiddleware)  # Idempotency-Key on side-effecting requests (ADR 0011)
app.add_middleware(RateLimitHeaders)  # RateLimit-* headers on counted requests (§14.7, ADR 0028)
app.add_middleware(SecurityHeaders)  # CSP, frame and referrer headers on every response (ADR 0068)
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


@app.get("/readyz")
async def readyz(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """Ready to serve (§9.7): the database answers and, when shared state is in
    Redis, Redis answers. 503 otherwise. No error detail is returned."""
    checks = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001 - reported as not ready, never as detail
        checks["database"] = "unavailable"
    try:
        checks["redis"] = await shared_state.ready()
    except Exception:  # noqa: BLE001
        checks["redis"] = "unavailable"
    ready = "unavailable" not in checks.values()
    return JSONResponse({"status": "ready" if ready else "not ready", **checks}, status_code=200 if ready else 503)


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
