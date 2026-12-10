"""Field-level envelope encryption for DC2 data (blueprint §10.4, §12.6; ADR 0010).

- Each household has its own 256-bit **data key** (DEK). It is stored only
  wrapped (AES-256-GCM under the key-encryption key, KEK) in
  `family_groups.dek_wrapped`, created on first use.
- A field value is AES-256-GCM ciphertext under the household's DEK. The
  associated data binds it to the household and the field name, so a value
  copied into another household or another column does not decrypt.
  Layout: version byte (1) | nonce (12) | ciphertext and tag.
- `lookup_hash` is HMAC-SHA-256 of household id + normalised value under a
  separate product key, for exact-match lookups and duplicate checks without
  decrypting. The same passport in two households gives two different hashes.
- The KEK and the HMAC key are derived with HKDF-SHA-256 from one master
  secret, `SPIDY_DATA_KEY`, with different labels (`LocalKeyProvider`). On
  Render this secret is an environment variable; a Key Vault provider can
  replace `LocalKeyProvider` behind the same two methods later.
- Crypto-shredding: deleting a household's wrapped DEK makes all of its
  encrypted fields unreadable.

The model never sees these values: document numbers and phones are not in any
tool result (DC4 aggregates only).
"""

import hashlib
import hmac
import os
import re
import uuid
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import check_data_key, get_settings
from app.db.models.compliance import FamilyGroup

_VERSION = b"\x01"
KEY_VERSION = "local-v1"


class LocalKeyProvider:
    """KEK and HMAC key derived from one master secret held in the environment."""

    key_version = KEY_VERSION

    def __init__(self, master: str) -> None:
        def derive(label: bytes) -> bytes:
            return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"spidy-personal", info=label).derive(master.encode())

        self._kek = AESGCM(derive(b"kek/v1"))
        self._hmac_key = derive(b"lookup-hmac/v1")
        self._records = AESGCM(derive(b"idempotency-records/v1"))

    def wrap(self, dek: bytes, household_id: uuid.UUID) -> bytes:
        nonce = os.urandom(12)
        return _VERSION + nonce + self._kek.encrypt(nonce, dek, b"dek|" + household_id.bytes)

    def unwrap(self, wrapped: bytes, household_id: uuid.UUID) -> bytes:
        if not wrapped or wrapped[:1] != _VERSION:
            raise ValueError("unknown wrapped-key format")
        return self._kek.decrypt(wrapped[1:13], wrapped[13:], b"dek|" + household_id.bytes)

    def hmac_key(self) -> bytes:
        return self._hmac_key

    def seal_record(self, value: bytes, aad: bytes) -> bytes:
        """Short-lived per-user records (stored idempotent responses): not household data, so no DEK."""
        nonce = os.urandom(12)
        return _VERSION + nonce + self._records.encrypt(nonce, value, aad)

    def open_record(self, blob: bytes, aad: bytes) -> bytes:
        if not blob or blob[:1] != _VERSION:
            raise ValueError("unknown record format")
        return self._records.decrypt(blob[1:13], blob[13:], aad)


@lru_cache
def key_provider() -> LocalKeyProvider:
    settings = get_settings()
    check_data_key(settings)  # also guards migrations, which do not import app.main
    return LocalKeyProvider(settings.data_key)


def _aad(household_id: uuid.UUID, field: str) -> bytes:
    return household_id.bytes + b"|" + field.encode()


def encrypt_with(dek: bytes, household_id: uuid.UUID, field: str, value: str) -> bytes:
    nonce = os.urandom(12)
    return _VERSION + nonce + AESGCM(dek).encrypt(nonce, value.encode("utf-8"), _aad(household_id, field))


def decrypt_with(dek: bytes, household_id: uuid.UUID, field: str, blob: bytes) -> str:
    if blob[:1] != _VERSION:
        raise ValueError("unknown ciphertext format")
    return AESGCM(dek).decrypt(blob[1:13], blob[13:], _aad(household_id, field)).decode("utf-8")


def normalise(value: str) -> str:
    """Document numbers compare without spaces, hyphens or case."""
    return re.sub(r"[\s\-]", "", value).upper()


def lookup_hash(household_id: uuid.UUID, value: str) -> bytes:
    return hmac.new(key_provider().hmac_key(), household_id.bytes + normalise(value).encode(), hashlib.sha256).digest()


def last4(value: str) -> str:
    clean = normalise(value)
    return clean[-4:]


async def household_dek(db: AsyncSession, household_id: uuid.UUID) -> bytes:
    """The household's data key, unwrapped; created and stored wrapped on first use.
    Cached on the session so a request unwraps it once."""
    cache = db.info.setdefault("fieldcrypt.deks", {})
    if household_id in cache:
        return cache[household_id]
    household = await db.get(FamilyGroup, household_id)
    if household is None:
        raise LookupError("household not found")
    provider = key_provider()
    if household.dek_wrapped is None:
        dek = AESGCM.generate_key(bit_length=256)
        household.dek_wrapped = provider.wrap(dek, household_id)
        household.dek_key_version = provider.key_version
        await db.flush()
    else:
        dek = provider.unwrap(household.dek_wrapped, household_id)
    cache[household_id] = dek
    return dek


async def seal(db: AsyncSession, household_id: uuid.UUID, field: str, value: str | None) -> bytes | None:
    if value is None or value == "":
        return None
    return encrypt_with(await household_dek(db, household_id), household_id, field, value)


async def unseal(db: AsyncSession, household_id: uuid.UUID, field: str, blob: bytes | None) -> str | None:
    if blob is None:
        return None
    return decrypt_with(await household_dek(db, household_id), household_id, field, blob)
