"""`Idempotency-Key` on side-effecting requests (blueprint §14.5; ADR 0011).

A client that may retry a POST, PUT, PATCH or DELETE (a flaky mobile network,
an offline queue) sends `Idempotency-Key: <uuid>`. The key is stored for 24
hours in `idempotency_keys`, keyed by (user, key, method, path):

- First request: the row is written as "in progress", the request runs, and a
  2xx response is stored (body sealed, see below).
- Same key, same method, path, query and body: the stored status and body are
  returned with `Idempotent-Replayed: true`, and the handler does not run
  again. Nothing is executed or charged twice.
- Same key, different body: 422 `idempotency_key_reuse`.
- Same key while the first request is still running: 409
  `idempotency_in_progress` with `Retry-After: 1`.
- A request that fails (any non-2xx, or an exception) leaves no row, so the
  client can retry with the same key once the cause is fixed. Error
  responses are not replayed, so a retry with a fresh device signature is
  checked again, never answered from a stored 401.
- Streaming responses (SSE) are not stored.

Requests without the header, or without a valid access token, pass through
unchanged; the route's own checks answer them. A stored body may contain a
decrypted DC2 value (a document number on the detail view), so it is sealed
with AES-256-GCM under a key derived from `SPIDY_DATA_KEY`, bound to the user
and the key. Redis (blueprint §15) can cache these later; the table stays the
record. Expired rows are deleted when their key is used again; the expiry
scan job (a later Phase 1 slice) will sweep the rest.
"""

import hashlib
import logging
import uuid
from datetime import timedelta

import jwt
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.problems import problem_response
from app.core.security import decode_access_token
from app.core.time import utcnow
from app.db.models.idempotency import IdempotencyKey
from app.db.session import get_session_factory
from app.db.tenancy import set_context
from app.security import fieldcrypt

logger = logging.getLogger("spidy.idempotency")

HEADER = "idempotency-key"
REPLAYED_HEADER = "Idempotent-Replayed"
TTL = timedelta(hours=24)
_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _user_id(headers: Headers) -> uuid.UUID | None:
    auth = headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    try:
        payload = decode_access_token(auth[7:].strip())
        if payload.get("type") != "access":
            return None
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def request_hash(method: str, path: str, query: bytes, body: bytes) -> str:
    h = hashlib.sha256()
    for part in (method.encode(), path.encode(), query, body):
        h.update(len(part).to_bytes(8, "big"))
        h.update(part)
    return h.hexdigest()


def _aad(user_id: uuid.UUID, key: uuid.UUID, method: str, path: str) -> bytes:
    return b"idem|" + user_id.bytes + key.bytes + b"|" + method.encode() + b"|" + path.encode()


async def _send_problem(send: Send, scope: Scope, status: int, code: str, detail: str,
                        headers: dict[str, str] | None = None) -> None:
    response = problem_response(status=status, code=code, detail=detail, instance=scope["path"], headers=headers)
    await response(scope, _no_receive, send)


async def _no_receive() -> Message:  # pragma: no cover - responses never read the body
    return {"type": "http.disconnect"}


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in _METHODS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        raw_key = headers.get(HEADER)
        if raw_key is None:
            await self.app(scope, receive, send)
            return
        try:
            key = uuid.UUID(raw_key.strip())
        except ValueError:
            await _send_problem(send, scope, 400, "idempotency_key_invalid", "Idempotency-Key must be a UUID")
            return
        user_id = _user_id(headers)
        if user_id is None:
            await self.app(scope, receive, send)  # unauthenticated: the route answers 401 itself
            return

        # Buffer the body so it can be hashed and then handed to the route unchanged.
        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        method, path = scope["method"], scope["path"]
        digest = request_hash(method, path, scope.get("query_string", b""), body)

        app = scope.get("app")
        overrides = getattr(app, "dependency_overrides", {}) or {}
        session_factory = overrides.get(get_session_factory, get_session_factory)()
        pk = (user_id, key, method, path)

        async with session_factory() as db:
            await set_context(db, user_id)
            claimed = await self._claim(db, pk, digest)
            if claimed is not True:
                await self._answer_existing(send, scope, claimed, digest, pk)
                return

        replayed_body = False

        async def replay_receive() -> Message:
            nonlocal replayed_body
            if not replayed_body:
                replayed_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        status_code = 0
        content_type = ""
        streaming = False
        out: list[bytes] = []

        async def capture_send(message: Message) -> None:
            nonlocal status_code, content_type, streaming
            if message["type"] == "http.response.start":
                status_code = message["status"]
                content_type = Headers(raw=message.get("headers", [])).get("content-type", "")
                streaming = content_type.startswith("text/event-stream")
            elif message["type"] == "http.response.body" and not streaming:
                out.append(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, replay_receive, capture_send)
        except BaseException:
            await self._release(session_factory, pk)
            raise

        if 200 <= status_code < 300 and not streaming:
            await self._store(session_factory, pk, status_code, content_type, b"".join(out))
        else:
            await self._release(session_factory, pk)

    @staticmethod
    async def _claim(db, pk, digest: str):
        """True when this request now owns the key, else the existing row."""
        user_id, key, method, path = pk
        now = utcnow()
        await db.execute(delete(IdempotencyKey).where(
            IdempotencyKey.user_id == user_id, IdempotencyKey.key == key,
            IdempotencyKey.method == method, IdempotencyKey.path == path,
            IdempotencyKey.expires_at < now,
        ).execution_options(synchronize_session="fetch"))
        existing = await db.scalar(select(IdempotencyKey).where(
            IdempotencyKey.user_id == user_id, IdempotencyKey.key == key,
            IdempotencyKey.method == method, IdempotencyKey.path == path,
        ))
        if existing is not None:
            await db.commit()
            return existing
        db.add(IdempotencyKey(user_id=user_id, key=key, method=method, path=path,
                              request_hash=digest, expires_at=now + TTL))
        try:
            await db.commit()
        except IntegrityError:  # a concurrent request with the same key won the insert
            await db.rollback()
            return await db.scalar(select(IdempotencyKey).where(
                IdempotencyKey.user_id == user_id, IdempotencyKey.key == key,
                IdempotencyKey.method == method, IdempotencyKey.path == path,
            ))
        return True

    @staticmethod
    async def _answer_existing(send: Send, scope: Scope, row: IdempotencyKey, digest: str, pk) -> None:
        if row.request_hash != digest:
            await _send_problem(send, scope, 422, "idempotency_key_reuse",
                                "This Idempotency-Key was already used with a different request body")
            return
        if row.response_status is None or row.response_body is None:
            await _send_problem(send, scope, 409, "idempotency_in_progress",
                                "A request with this Idempotency-Key is still running", headers={"Retry-After": "1"})
            return
        user_id, key, method, path = pk
        body = fieldcrypt.key_ring().open_record(row.response_body, _aad(user_id, key, method, path))
        await send({
            "type": "http.response.start",
            "status": row.response_status,
            "headers": [
                (b"content-type", (row.response_content_type or "application/json").encode("latin-1")),
                (b"content-length", str(len(body)).encode()),
                (REPLAYED_HEADER.lower().encode(), b"true"),
            ],
        })
        await send({"type": "http.response.body", "body": body, "more_body": False})
        logger.info("idempotent replay %s %s", method, path)

    @staticmethod
    async def _store(session_factory, pk, status_code: int, content_type: str, body: bytes) -> None:
        user_id, key, method, path = pk
        sealed = fieldcrypt.key_provider().seal_record(body, _aad(user_id, key, method, path))
        async with session_factory() as db:
            await set_context(db, user_id)
            row = await db.scalar(select(IdempotencyKey).where(
                IdempotencyKey.user_id == user_id, IdempotencyKey.key == key,
                IdempotencyKey.method == method, IdempotencyKey.path == path,
            ))
            if row is None:
                return
            row.response_status = status_code
            row.response_content_type = content_type[:128] or None
            row.response_body = sealed
            await db.commit()

    @staticmethod
    async def _release(session_factory, pk) -> None:
        user_id, key, method, path = pk
        async with session_factory() as db:
            await set_context(db, user_id)
            await db.execute(delete(IdempotencyKey).where(
                IdempotencyKey.user_id == user_id, IdempotencyKey.key == key,
                IdempotencyKey.method == method, IdempotencyKey.path == path,
                IdempotencyKey.response_status.is_(None),
            ).execution_options(synchronize_session="fetch"))
            await db.commit()

