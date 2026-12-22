"""Browser security headers on every HTTP response (readiness audit, 22 Dec 2026).

The live Nginx site sent only HSTS and nosniff. These come from the app itself, so every deployment
(Nginx, Caddy, Render, local) gets them:

- Content-Security-Policy: scripts only from SPIDY's own origin. `blob:` is allowed for scripts because
  live voice loads its microphone worklet from a blob URL (app/src/home/live.ts). Styles allow inline
  because React Native Web writes its styles inline. `frame-ancestors 'none'` stops other sites
  framing SPIDY (clickjacking); X-Frame-Options says the same to older browsers.
- Referrer-Policy: addresses inside SPIDY never leak to other sites.
- Permissions-Policy: microphone and camera for SPIDY itself only (voice, document photos); no location,
  payment or USB.

A header a handler already set is kept as it is. HSTS and nosniff stay with the HTTPS proxy, which sets them.
"""

from __future__ import annotations

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' blob:",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "media-src 'self' data: blob:",
    "connect-src 'self'",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

HEADERS: list[tuple[bytes, bytes]] = [
    (b"content-security-policy", CSP.encode()),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(self), microphone=(self), geolocation=(), payment=(), usb=()"),
]


class SecurityHeaders:
    """Pure ASGI middleware, so streamed responses (activity streams, SSE) pass through untouched."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                present = {name.lower() for name, _ in headers}
                headers.extend((name, value) for name, value in HEADERS if name not in present)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
