"""Problem Details errors, RFC 9457 (blueprint §14.6; ADR 0011).

Every error leaves the API as `application/problem+json`:

    {"type": "urn:spidy:problem:<code>", "title": "Not Found", "status": 404,
     "detail": "Action not found", "instance": "/api/v1/actions/...",
     "code": "tenant_forbidden", "trace_id": "..."}

`detail` is the message the API returned before this change, so clients that
read `detail` keep working. `code` is the stable, snake_case name a client
switches on; `trace_id` is also sent as the `X-Trace-Id` header and logged
with the reason. Status codes are unchanged, except that a model outage is
503 `model_unavailable` (it was 502, or 501 with no key configured).

The handlers translate the `HTTPException`s the routers already raise; the
code is chosen from the status and, where one status covers several
situations, from the message. A router can also pass the code itself:
`raise ProblemException(409, "...", code="...")`.
"""

import logging
import re
import uuid
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

logger = logging.getLogger("spidy.problems")

MEDIA_TYPE = "application/problem+json"
TRACE_HEADER = "X-Trace-Id"
_TRACE_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

# 401s from the device-signature check (app/security/signing.py, devices).
_SIGNATURE_MESSAGES = (
    "signed-request", "timestamp outside", "nonce too short", "invalid request signature",
    "unknown or revoked device", "device no longer trusted",
)
_DEFAULT_CODES = {
    400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
    409: "conflict", 410: "gone", 413: "payload_too_large", 415: "unsupported_media_type",
    422: "validation_failed", 429: "rate_limited", 501: "not_implemented", 503: "model_unavailable",
}


class ProblemException(StarletteHTTPException):
    """An HTTPException that names its Problem Details `code` explicitly."""

    def __init__(self, status_code: int, detail: str, *, code: str, headers: dict[str, str] | None = None,
                 extra: dict[str, Any] | None = None) -> None:
        super().__init__(status_code, detail, headers)
        self.code = code
        self.extra = extra  # more Problem Details members, e.g. `renews_on` for quota_exceeded


def code_for(status: int, message: str, *, matched_route: bool = True) -> str:
    m = message.lower()
    if status == 401:
        if "nonce already used" in m:
            return "nonce_replayed"
        if any(s in m for s in _SIGNATURE_MESSAGES):
            return "signature_invalid"
        return "unauthenticated"
    if status == 403:
        return "device_not_owned" if "device does not belong" in m else "forbidden"
    if status == 404:
        # A record the caller cannot see answers exactly like a missing one (no existence leak).
        if matched_route and m.endswith("not found"):
            return "tenant_forbidden"
        return "not_found"
    if status == 409:
        if m.startswith("action is already"):
            return "already_executed"
        if "does not match the proposed action" in m:
            return "payload_mismatch"
        return "conflict"
    if status == 410:
        return "approval_expired" if "confirmation window expired" in m else "gone"
    if status >= 500 and status not in _DEFAULT_CODES:
        return "internal_error"
    return _DEFAULT_CODES.get(status, "error")


def trace_id_for(request: Request) -> str:
    incoming = request.headers.get("x-request-id", "")
    return incoming if _TRACE_RE.match(incoming) else uuid.uuid4().hex


def problem_response(
    *,
    status: int,
    code: str,
    detail: Any,
    instance: str,
    trace_id: str | None = None,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    trace_id = trace_id or uuid.uuid4().hex
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    body: dict[str, Any] = {
        "type": f"urn:spidy:problem:{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "code": code,
        "trace_id": trace_id,
    }
    if extra:
        body.update(extra)
    out_headers = {**(headers or {}), TRACE_HEADER: trace_id}
    return JSONResponse(jsonable_encoder(body), status_code=status, headers=out_headers, media_type=MEDIA_TYPE)


def _field(loc: tuple | list) -> str:
    return ".".join(str(p) for p in loc if p not in ("body", "query", "path", "header")) or "request"


def _matched_api_route(request: Request) -> bool:
    """Did a real API route handle this request? The web app is mounted at "/" (StaticFiles) and so
    matches every path; its 404 for an unknown address is "not_found", not "tenant_forbidden"."""
    endpoint = request.scope.get("endpoint")
    return endpoint is not None and not isinstance(endpoint, StaticFiles) and not isinstance(request.scope.get("route"), Mount)


async def _http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    code = getattr(exc, "code", None) or code_for(
        exc.status_code, detail, matched_route=_matched_api_route(request)
    )
    trace_id = trace_id_for(request)
    logger.info("problem %s %s %s %s trace=%s", exc.status_code, code, request.url.path, detail, trace_id)
    extra = {"errors": [{"field": "request", "message": detail}]} if exc.status_code == 422 else None
    extra = {**(extra or {}), **(getattr(exc, "extra", None) or {})} or None
    return problem_response(status=exc.status_code, code=code, detail=detail, instance=request.url.path,
                            trace_id=trace_id, headers=getattr(exc, "headers", None), extra=extra)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{"field": _field(e.get("loc", ())), "message": e.get("msg", ""), "type": e.get("type", "")}
              for e in exc.errors()]
    detail = "; ".join(f"{e['field']}: {e['message']}" for e in errors) or "The request is not valid"
    trace_id = trace_id_for(request)
    logger.info("problem 422 validation_failed %s trace=%s", request.url.path, trace_id)
    return problem_response(status=422, code="validation_failed", detail=detail, instance=request.url.path,
                            trace_id=trace_id, extra={"errors": errors})


async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    trace_id = trace_id_for(request)
    logger.exception("unhandled error on %s trace=%s", request.url.path, trace_id)
    return problem_response(status=500, code="internal_error", detail="Something went wrong on our side.",
                            instance=request.url.path, trace_id=trace_id)


def install(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled)
