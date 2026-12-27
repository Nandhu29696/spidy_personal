"""The Expo web export, sent compressed and cached by the browser, so a first
visit shows the family's data sooner. Only these files pass through here: API
answers and live streams are untouched."""

import gzip
import os
import re
from functools import lru_cache

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

_COMPRESSED = (".html", ".js", ".css", ".json", ".svg", ".ttf")
# Expo puts a content hash in the name, so a changed file has a new name.
_HASHED = re.compile(r"[.-][0-9a-f]{32}\.\w+$")


@lru_cache(maxsize=64)
def _gzipped(path: str, _mtime_ns: int, _size: int) -> bytes:
    with open(path, "rb") as f:
        return gzip.compress(f.read(), compresslevel=6, mtime=0)


def _accepts_gzip(headers: Headers) -> bool:
    for part in headers.get("accept-encoding", "").lower().split(","):
        name, _, q = part.partition(";")
        if name.strip() == "gzip":
            return q.replace(" ", "") not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


class WebFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code not in (200, 304):
            return response
        hashed = _HASHED.search(path)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if hashed else "no-cache"
        if not isinstance(response, FileResponse) or not str(response.path).endswith(_COMPRESSED):
            return response
        response.headers["Vary"] = "Accept-Encoding"
        request = Headers(scope=scope)
        if scope["method"] != "GET" or "range" in request or not _accepts_gzip(request):
            return response
        stat = os.stat(response.path)
        body = await run_in_threadpool(_gzipped, str(response.path), stat.st_mtime_ns, stat.st_size)
        headers = {k: v for k, v in response.headers.items() if k not in ("content-length", "accept-ranges")}
        return Response(body, headers={**headers, "Content-Encoding": "gzip"})
