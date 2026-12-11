"""Object storage backends: where encrypted blobs live (ADR 0044).

A backend stores bytes under a key and knows nothing about what they are.
Callers encrypt before `put` and decrypt after `get` (`app/voice/store.py`),
so a backend, and whoever runs it, holds ciphertext only.

- `LocalBackend`: files under a folder outside the repository, for
  development and checks.
- `SupabaseBackend`: a private bucket in Supabase Storage, over its REST API
  with the project's service key. The bucket is created private on first use.
  Supabase is used for storage only; Neon stays the database (the user's
  choice, 11 Dec 2026).

`SPIDY_OBJECT_STORE` picks one: `local` (the default; folder
`SPIDY_VOICE_STORE_DIR`) or `supabase` (`SPIDY_SUPABASE_URL`,
`SPIDY_SUPABASE_SERVICE_KEY`, `SPIDY_SUPABASE_BUCKET`).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.core.config import get_settings

REPOSITORY = Path(__file__).resolve().parents[3]
LIST_PAGE = 1000

# Tests put an httpx.MockTransport here: a fake Supabase, no network.
_transport: httpx.AsyncBaseTransport | None = None


class ObjectStoreError(RuntimeError):
    """The store could not be reached or refused the request."""


class ObjectNotFound(KeyError):
    """No object under that key."""


class ObjectBackend(Protocol):
    name: str

    async def put(self, key: str, blob: bytes) -> None: ...
    async def get(self, key: str) -> bytes: ...
    async def exists(self, key: str) -> bool: ...
    async def delete(self, keys: list[str]) -> None: ...
    async def delete_prefix(self, prefix: str) -> None: ...


class LocalBackend:
    name = "local"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if self.root == REPOSITORY or REPOSITORY in self.root.parents:
            raise ValueError("The local object store must be outside the repository")

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("object key outside the store")
        return path

    async def put(self, key: str, blob: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)

    async def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError:
            raise ObjectNotFound(key) from None

    async def exists(self, key: str) -> bool:
        return self._path(key).exists()

    async def delete(self, keys: list[str]) -> None:
        for key in keys:
            self._path(key).unlink(missing_ok=True)

    async def delete_prefix(self, prefix: str) -> None:
        shutil.rmtree(self._path(prefix.rstrip("/")), ignore_errors=True)


class SupabaseBackend:
    """Supabase Storage over REST (`/storage/v1`). Private bucket; the service key never leaves the server."""

    name = "supabase"

    def __init__(self, url: str, service_key: str, bucket: str, timeout: float = 20.0) -> None:
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
            raise ValueError("SPIDY_SUPABASE_URL must be an https URL")
        if not service_key:
            raise ValueError("SPIDY_SUPABASE_SERVICE_KEY is not set")
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self._timeout = timeout
        self._headers = {"apikey": service_key}
        if service_key.startswith("eyJ"):  # a legacy service_role JWT also goes as a bearer token
            self._headers["Authorization"] = f"Bearer {service_key}"
        self._bucket_ready = False

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, headers=self._headers, transport=_transport)

    def _object_url(self, key: str) -> str:
        return f"{self.base}/object/{self.bucket}/{quote(key, safe='/')}"

    @staticmethod
    def _check(response: httpx.Response, what: str) -> None:
        if response.status_code >= 400:
            # The body may echo the request; never log the key, only the status.
            raise ObjectStoreError(f"Supabase Storage refused {what}: HTTP {response.status_code}")

    async def _ensure_bucket(self, client: httpx.AsyncClient) -> None:
        if self._bucket_ready:
            return
        got = await client.get(f"{self.base}/bucket/{self.bucket}")
        if got.status_code == 200:
            if got.json().get("public"):
                raise ObjectStoreError(f"Bucket {self.bucket} is public; SPIDY needs a private bucket")
        else:
            made = await client.post(f"{self.base}/bucket",
                                     json={"id": self.bucket, "name": self.bucket, "public": False})
            if made.status_code not in (200, 201, 409):
                self._check(made, "creating the bucket")
        self._bucket_ready = True

    async def put(self, key: str, blob: bytes) -> None:
        try:
            async with self._client() as client:
                await self._ensure_bucket(client)
                response = await client.post(self._object_url(key), content=blob,
                                             headers={"Content-Type": "application/octet-stream", "x-upsert": "true"})
        except httpx.HTTPError as exc:
            raise ObjectStoreError(f"Supabase Storage unreachable: {type(exc).__name__}") from None
        self._check(response, "an upload")

    async def get(self, key: str) -> bytes:
        try:
            async with self._client() as client:
                response = await client.get(self._object_url(key))
        except httpx.HTTPError as exc:
            raise ObjectStoreError(f"Supabase Storage unreachable: {type(exc).__name__}") from None
        if response.status_code in (400, 404):  # Storage answers 400 "Object not found" on some versions
            raise ObjectNotFound(key)
        self._check(response, "a download")
        return response.content

    async def _list(self, client: httpx.AsyncClient, prefix: str, search: str = "") -> list[dict]:
        items, offset = [], 0
        while True:
            response = await client.post(f"{self.base}/object/list/{self.bucket}", json={
                "prefix": prefix, "limit": LIST_PAGE, "offset": offset, "search": search})
            self._check(response, "a listing")
            page = response.json()
            items.extend(page)
            if len(page) < LIST_PAGE:
                return items
            offset += LIST_PAGE

    async def exists(self, key: str) -> bool:
        folder, _, name = key.rpartition("/")
        try:
            async with self._client() as client:
                return any(item.get("name") == name and item.get("id")
                           for item in await self._list(client, folder, name))
        except httpx.HTTPError as exc:
            raise ObjectStoreError(f"Supabase Storage unreachable: {type(exc).__name__}") from None

    async def delete(self, keys: list[str]) -> None:
        if not keys:
            return
        try:
            async with self._client() as client:
                for start in range(0, len(keys), LIST_PAGE):
                    response = await client.request("DELETE", f"{self.base}/object/{self.bucket}",
                                                    json={"prefixes": keys[start:start + LIST_PAGE]})
                    self._check(response, "a deletion")
        except httpx.HTTPError as exc:
            raise ObjectStoreError(f"Supabase Storage unreachable: {type(exc).__name__}") from None

    async def delete_prefix(self, prefix: str) -> None:
        """Every object under a folder, found by walking the listing (Storage has no recursive delete)."""
        try:
            async with self._client() as client:
                keys, folders = [], [prefix.rstrip("/")]
                while folders:
                    folder = folders.pop()
                    for item in await self._list(client, folder):
                        path = f"{folder}/{item['name']}"
                        (keys if item.get("id") else folders).append(path)  # a folder has no id
        except httpx.HTTPError as exc:
            raise ObjectStoreError(f"Supabase Storage unreachable: {type(exc).__name__}") from None
        await self.delete(keys)


def object_store_kind(settings) -> str:
    """`SPIDY_OBJECT_STORE` if set; otherwise Supabase when its URL and key are both set, else local."""
    if settings.object_store:
        return settings.object_store
    return "supabase" if settings.supabase_url and settings.supabase_service_key else "local"


def object_backend() -> ObjectBackend | None:
    """The configured backend, or None when none is configured (then no object was ever kept)."""
    settings = get_settings()
    if object_store_kind(settings) == "supabase":
        return SupabaseBackend(settings.supabase_url or "", settings.supabase_service_key or "",
                               settings.supabase_bucket)
    return LocalBackend(settings.voice_store_dir) if settings.voice_store_dir else None
