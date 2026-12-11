"""Where voice audio is kept: encrypted objects, never database rows (ADR 0025, ADR 0041).

- Each user has a voice data key (AES-256), made on first use and stored
  only wrapped by `SPIDY_DATA_KEY`, in `voice_keys` (label VOICE_DEK, so it
  cannot stand in for a household key). `data_key rotate` re-wraps it.
- An object is `version (1) | nonce (12) | AES-256-GCM(ciphertext and tag)`.
  The associated data is the object's key, so an object moved to another
  name or another user does not open.
- Object keys hold ids only: `voice/<user>/consent/<consent>.enc`,
  `voice/<user>/<profile>/rec/<recording>.enc`.
- `LocalEncryptedStore` writes under `SPIDY_VOICE_STORE_DIR`, which must be
  outside the repository. It is for development and checks; a cloud driver
  comes with blob storage (W52).
"""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.problems import ProblemException
from app.db.models.voice import VoiceKey
from app.security import fieldcrypt
from app.security.fieldcrypt import VOICE_DEK

_VERSION = b"\x01"
REPOSITORY = Path(__file__).resolve().parents[3]


async def voice_dek(db: AsyncSession, user_id: uuid.UUID) -> bytes:
    """The user's voice data key; made and stored wrapped on first use. Cached on the session."""
    cache = db.info.setdefault("voice.deks", {})
    if user_id in cache:
        return cache[user_id]
    row = await db.get(VoiceKey, user_id)
    if row is None:
        provider = fieldcrypt.key_provider()
        dek = AESGCM.generate_key(bit_length=256)
        db.add(VoiceKey(user_id=user_id, dek_wrapped=provider.wrap(dek, user_id, VOICE_DEK),
                        dek_key_version=provider.key_version))
        await db.flush()
    else:
        dek, _ = fieldcrypt.key_ring().unwrap(row.dek_wrapped, user_id, row.dek_key_version, VOICE_DEK)
    cache[user_id] = dek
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


class LocalEncryptedStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if self.root == REPOSITORY or REPOSITORY in self.root.parents:
            raise ValueError("SPIDY_VOICE_STORE_DIR must be outside the repository")

    def _path(self, object_key: str) -> Path:
        path = (self.root / object_key).resolve()
        if self.root not in path.parents:
            raise ValueError("object key outside the store")
        return path

    async def put(self, db: AsyncSession, user_id: uuid.UUID, object_key: str, data: bytes) -> None:
        path = self._path(object_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(seal(await voice_dek(db, user_id), object_key, data))

    async def get(self, db: AsyncSession, user_id: uuid.UUID, object_key: str) -> bytes:
        return open_sealed(await voice_dek(db, user_id), object_key, self._path(object_key).read_bytes())

    def exists(self, object_key: str) -> bool:
        return self._path(object_key).exists()

    def delete(self, object_key: str) -> None:
        self._path(object_key).unlink(missing_ok=True)

    def delete_user(self, user_id: uuid.UUID) -> None:
        """Every object of one user (account erasure)."""
        shutil.rmtree(self._path(f"voice/{user_id}"), ignore_errors=True)


def get_store() -> LocalEncryptedStore:
    settings = get_settings()
    if not settings.voice_store_dir:
        raise ProblemException(503, "Voice storage is not configured on this server", code="voice_store_unconfigured")
    return LocalEncryptedStore(settings.voice_store_dir)
