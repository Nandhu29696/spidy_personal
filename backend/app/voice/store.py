"""Where voice audio is kept: encrypted objects, never database rows (ADR 0025, ADR 0041).

- Each user has a voice data key (AES-256), made on first use and stored
  only wrapped by `SPIDY_DATA_KEY`, in `voice_keys` (label VOICE_DEK, so it
  cannot stand in for a household key). `data_key rotate` re-wraps it.
- An object is `version (1) | nonce (12) | AES-256-GCM(ciphertext and tag)`.
  The associated data is the object's key, so an object moved to another
  name or another user does not open.
- Object keys hold ids only: `voice/<user>/consent/<consent>.enc`,
  `voice/<user>/<profile>/rec/<recording>.enc`.
- `EncryptedStore` seals and opens objects; where the sealed bytes go is the
  object backend's business (`app/core/objects.py`, ADR 0044): a local folder
  outside the repository, or a private Supabase Storage bucket. Either way
  the store holds ciphertext only.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.objects import REPOSITORY, LocalBackend, ObjectBackend, ObjectStoreError, object_backend
from app.core.problems import ProblemException
from app.db.models.voice import VoiceKey
from app.security import fieldcrypt
from app.security.fieldcrypt import KEY_CACHES, VOICE_DEK, DataKeyUnavailable

_VERSION = b"\x01"
__all__ = ["REPOSITORY", "EncryptedStore", "LocalEncryptedStore", "get_store", "store_if_configured"]


async def voice_dek(db: AsyncSession, user_id: uuid.UUID) -> bytes:
    """The user's voice data key; made and stored wrapped on first use. Cached on the session
    for one transaction (`fieldcrypt.KEY_CACHES`). Of two requests that make it at once, the
    second one's insert does nothing and it uses the first one's key."""
    cache = db.info.setdefault(KEY_CACHES[1], {})
    if user_id in cache:
        return cache[user_id]
    stored_key = select(VoiceKey.dek_wrapped, VoiceKey.dek_key_version).where(VoiceKey.user_id == user_id)
    with db.no_autoflush:
        stored = (await db.execute(stored_key)).first()
        if stored is None:
            provider = fieldcrypt.key_provider()
            insert = postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            await db.execute(insert(VoiceKey).values(
                user_id=user_id, dek_key_version=provider.key_version,
                dek_wrapped=provider.wrap(AESGCM.generate_key(bit_length=256), user_id, VOICE_DEK),
            ).on_conflict_do_nothing())
            stored = (await db.execute(stored_key)).first()
            if stored is None:
                raise DataKeyUnavailable(f"the voice key of user {user_id} could not be stored")
    dek, _ = fieldcrypt.key_ring().unwrap(stored.dek_wrapped, user_id, stored.dek_key_version, VOICE_DEK)
    db.info.setdefault(KEY_CACHES[1], {})[user_id] = dek
    return dek


def consent_key(user_id: uuid.UUID, consent_id: uuid.UUID) -> str:
    return f"voice/{user_id}/consent/{consent_id}.enc"


def recording_key(user_id: uuid.UUID, profile_id: uuid.UUID, recording_id: uuid.UUID) -> str:
    return f"voice/{user_id}/{profile_id}/rec/{recording_id}.enc"


def seal(dek: bytes, object_key: str, data: bytes) -> bytes:
    nonce = os.urandom(12)
    return _VERSION + nonce + AESGCM(dek).encrypt(nonce, data, object_key.encode())


def open_sealed(dek: bytes, object_key: str, blob: bytes) -> bytes:
    if blob[:1] != _VERSION:
        raise ValueError("unknown object format")
    return AESGCM(dek).decrypt(blob[1:13], blob[13:], object_key.encode())


class EncryptedStore:
    """Seals each object with the owner's voice key before the backend sees it."""

    def __init__(self, backend: ObjectBackend) -> None:
        self.backend = backend

    async def put(self, db: AsyncSession, user_id: uuid.UUID, object_key: str, data: bytes) -> None:
        blob = seal(await voice_dek(db, user_id), object_key, data)
        await _unavailable_as_503(self.backend.put(object_key, blob))

    async def get(self, db: AsyncSession, user_id: uuid.UUID, object_key: str) -> bytes:
        blob = await _unavailable_as_503(self.backend.get(object_key))
        return open_sealed(await voice_dek(db, user_id), object_key, blob)

    async def exists(self, object_key: str) -> bool:
        return await _unavailable_as_503(self.backend.exists(object_key))

    async def delete(self, object_key: str) -> None:
        await _unavailable_as_503(self.backend.delete([object_key]))

    async def delete_many(self, object_keys: list[str]) -> None:
        await _unavailable_as_503(self.backend.delete(object_keys))

    async def delete_user(self, user_id: uuid.UUID) -> None:
        """Every object of one user (account erasure)."""
        await _unavailable_as_503(self.backend.delete_prefix(f"voice/{user_id}"))


async def _unavailable_as_503(work):
    try:
        return await work
    except ObjectStoreError:
        raise ProblemException(503, "Voice storage is not reachable; nothing was changed",
                               code="object_store_unavailable") from None


def LocalEncryptedStore(root: str | Path) -> EncryptedStore:  # noqa: N802 - kept as the V1 name
    """An encrypted store over a local folder, which must be outside the repository."""
    return EncryptedStore(LocalBackend(root))


def store_if_configured() -> EncryptedStore | None:
    """For erasing: with no store configured, no object was ever kept."""
    backend = object_backend()
    return EncryptedStore(backend) if backend is not None else None


def get_store() -> EncryptedStore:
    try:
        store = store_if_configured()
    except ValueError:
        store = None  # half-configured (for example no service key): treated as not configured
    if store is None:
        raise ProblemException(503, "Voice storage is not configured on this server", code="voice_store_unconfigured")
    return store
