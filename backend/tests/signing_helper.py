"""Test helper: generates a device keypair and produces valid §10.6 signed-
request headers, mirroring what the Android/iOS identity key would do."""

import base64
import secrets
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.security.signing import build_signing_string


def make_device_keypair() -> tuple[ec.EllipticCurvePrivateKey, str]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    pubkey_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_key, pubkey_pem


def sign_headers(
    private_key: ec.EllipticCurvePrivateKey,
    *,
    device_id: str,
    method: str,
    path: str,
    body: bytes = b"",
    timestamp: int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    ts = str(timestamp if timestamp is not None else int(time.time()))
    n = nonce if nonce is not None else secrets.token_urlsafe(24)

    signing_string = build_signing_string(method=method, path=path, body=body, timestamp=ts, nonce=n)
    signature = private_key.sign(signing_string.encode("utf-8"), ec.ECDSA(hashes.SHA256()))

    return {
        "X-Spidy-Device": device_id,
        "X-Spidy-Timestamp": ts,
        "X-Spidy-Nonce": n,
        "X-Spidy-Signature": base64.b64encode(signature).decode("utf-8"),
    }
