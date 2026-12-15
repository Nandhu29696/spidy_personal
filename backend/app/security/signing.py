"""Device-bound request signing and replay protection (§10.6).

Every request from a registered device carries:
  X-Spidy-Device:    device_id (uuid)
  X-Spidy-Timestamp: unix seconds, integer, at signing time
  X-Spidy-Nonce:     random single-use string, >= 16 bytes of entropy
  X-Spidy-Signature: base64(DER ECDSA-SHA256 signature) over the signing string

Signing string = "\n".join([METHOD, PATH, sha256(body).hexdigest(), timestamp, nonce])
— matches Android Keystore's "SHA256withECDSA" output format (DER) directly,
so no re-encoding is needed on the client side for the P-256 identity key.
"""

import base64
import hashlib
import time
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.auth.device_key import DeviceKey, device_key
from app.db.tenancy import identity_lookup
from app.db.session import get_db
from app.security.nonce_cache import NonceCache, get_nonce_cache
from app.core.rate_limit import signed_write_limit


def build_signing_string(*, method: str, path: str, body: bytes, timestamp: str, nonce: str) -> str:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join([method.upper(), path, body_hash, timestamp, nonce])


def verify_signature(*, pubkey_pem: str, signature_b64: str, signing_string: str) -> bool:
    try:
        public_key = serialization.load_pem_public_key(pubkey_pem.encode("utf-8"))
        signature = base64.b64decode(signature_b64)
    except (ValueError, TypeError):
        return False
    candidates = [signature]
    if len(signature) == 64:
        # Raw r||s (IEEE P1363), as browser WebCrypto produces for P-256. Tried
        # only after DER fails, since a DER signature can occasionally be 64 bytes.
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

        candidates.append(encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")))
    for candidate in candidates:
        try:
            public_key.verify(candidate, signing_string.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature, ValueError, TypeError):
            continue
    return False


async def verify_device_signature(
    request: Request,
    db: AsyncSession = Depends(get_db),
    nonce_cache: NonceCache = Depends(get_nonce_cache),
) -> DeviceKey:
    """FastAPI dependency: verifies the signed-request headers and returns the
    calling Device. Raises 401 on any failure — the reason is logged server-side
    only (§27.2: never leak why auth failed to the client)."""
    settings = get_settings()

    device_id_header = request.headers.get("X-Spidy-Device")
    timestamp = request.headers.get("X-Spidy-Timestamp")
    nonce = request.headers.get("X-Spidy-Nonce")
    signature_b64 = request.headers.get("X-Spidy-Signature")

    if not (device_id_header and timestamp and nonce and signature_b64):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing signed-request headers")

    try:
        device_id = uuid.UUID(device_id_header)
        ts = int(timestamp)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Malformed signed-request headers")

    if abs(time.time() - ts) > settings.signature_window_seconds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Request timestamp outside allowed window")

    if len(nonce) < 16:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nonce too short")

    if not await nonce_cache.claim(nonce, settings.nonce_ttl_seconds):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nonce already used")

    # The signature check may run before a user is known (ADR 0014): only the
    # device's key columns are read, as the sign-in role when it is configured
    # (ADR 0020), else under the auth flag, then the previous scope returns.
    async with identity_lookup(db) as lookup:
        device = await device_key(lookup, device_id)
    if device is None or device.is_revoked:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or revoked device")

    body = await request.body()
    signing_string = build_signing_string(
        method=request.method,
        path=request.url.path,
        body=body,
        timestamp=timestamp,
        nonce=nonce,
    )
    if not verify_signature(pubkey_pem=device.identity_pubkey, signature_b64=signature_b64, signing_string=signing_string):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid request signature")

    await signed_write_limit(request, str(device.id))  # §14.7, ADR 0028: counted only once the signature is valid
    return device
