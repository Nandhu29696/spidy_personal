"""Passkeys: WebAuthn registration, sign-in and L4 step-up (§10.5, §14.10; ADR 0016).

The ceremonies are verified by the `webauthn` package (py_webauthn). This
module adds what the package leaves to the server:

- **Challenges** are random, stored in `webauthn_challenges`, live 5 minutes
  and are used once. A challenge is claimed with a conditional UPDATE before
  the response is checked, so a failed or repeated attempt burns it, and two
  concurrent attempts cannot both use it.
- **User verification is always required** (`uv` flag). A passkey here is a
  biometric or PIN check on the user's own authenticator, not just presence.
- **Sign-in uses discoverable credentials only.** Login options name no
  account, so they reveal nothing about which emails exist or have passkeys.
- **Step-up for L4 approvals** binds the challenge to the action: its first
  32 bytes are SHA-256 over the action id and payload hash, followed by 16
  random bytes. The assertion travels in `X-Spidy-StepUp` on the
  device-signed `POST /actions/{id}/authorize`.
"""

import base64
import hashlib
import json
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.passkey import Passkey, WebAuthnChallenge
from app.db.models.pending_action import PendingAction
from app.db.models.user import User
from app.db.tenancy import identity_lookup

CHALLENGE_TTL = timedelta(minutes=5)
TIMEOUT_MS = 120_000
ALGORITHMS = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.EDDSA,
              COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]
STEP_UP_LEVEL = 4
STEP_UP_HEADER = "X-Spidy-StepUp"


def _rp() -> tuple[str, str, list[str]]:
    s = get_settings()
    return s.webauthn_rp_id, s.webauthn_rp_name, s.webauthn_origin_list


def _options_dict(options) -> dict:
    return json.loads(options_to_json(options))


_TRANSPORTS = {t.value: t for t in AuthenticatorTransport}


def _descriptor(p: Passkey) -> PublicKeyCredentialDescriptor:
    transports = [_TRANSPORTS[t] for t in (p.transports or []) if t in _TRANSPORTS]
    return PublicKeyCredentialDescriptor(id=p.credential_id, transports=transports or None)


async def _new_challenge(db: AsyncSession, *, purpose: str, challenge: bytes, user_id: uuid.UUID | None,
                         action_id: uuid.UUID | None = None) -> WebAuthnChallenge:
    now = utcnow()
    # Old challenges go when new ones are made (no sweep job needed); RLS
    # limits this to the rows the current scope can see.
    await db.execute(delete(WebAuthnChallenge).where(WebAuthnChallenge.expires_at < now - timedelta(hours=1))
                     .execution_options(synchronize_session=False))
    row = WebAuthnChallenge(user_id=user_id, purpose=purpose, challenge=challenge, action_id=action_id,
                            expires_at=now + CHALLENGE_TTL)
    db.add(row)
    await db.commit()
    return row


async def _claim(db: AsyncSession, challenge_id: uuid.UUID, *, purpose: str, user_id: uuid.UUID | None = None,
                 action_id: uuid.UUID | None = None, status: int = 400, code: str = "challenge_invalid") -> bytes:
    """Marks the challenge used and returns its bytes, or refuses. Committed
    before the response is checked, so the challenge is gone either way."""
    now = utcnow()
    where = [WebAuthnChallenge.id == challenge_id, WebAuthnChallenge.purpose == purpose,
             WebAuthnChallenge.used_at.is_(None), WebAuthnChallenge.expires_at > now]
    if user_id is not None:
        where.append(WebAuthnChallenge.user_id == user_id)
    if action_id is not None:
        where.append(WebAuthnChallenge.action_id == action_id)
    claimed = await db.execute(update(WebAuthnChallenge).where(*where).values(used_at=now)
                               .execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        await db.rollback()
        raise ProblemException(status, "The passkey challenge is unknown, expired or already used", code=code)
    challenge = await db.scalar(select(WebAuthnChallenge.challenge).where(WebAuthnChallenge.id == challenge_id))
    await db.commit()
    return challenge


def _raw_id(credential: dict) -> bytes:
    try:
        return base64url_to_bytes(credential.get("rawId") or credential["id"])
    except Exception:  # noqa: BLE001 — any malformed id is simply not a known passkey
        return b""


# ---------------------------------------------------------------- registration

async def registration_options(db: AsyncSession, user: User) -> dict:
    rp_id, rp_name, _ = _rp()
    existing = (await db.scalars(select(Passkey).where(Passkey.user_id == user.id))).all()
    challenge = secrets.token_bytes(32)
    options = generate_registration_options(
        rp_id=rp_id, rp_name=rp_name, user_id=user.id.bytes, user_name=user.email, user_display_name=user.email,
        challenge=challenge, timeout=TIMEOUT_MS, supported_pub_key_algs=ALGORITHMS,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[_descriptor(p) for p in existing],
    )
    row = await _new_challenge(db, purpose="register", challenge=challenge, user_id=user.id)
    return {"challenge_id": str(row.id), "options": _options_dict(options)}


async def register(db: AsyncSession, user: User, *, challenge_id: uuid.UUID, credential: dict,
                   name: str | None) -> Passkey:
    rp_id, _, origins = _rp()
    challenge = await _claim(db, challenge_id, purpose="register", user_id=user.id)
    try:
        verified = verify_registration_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origins,
            require_user_verification=True, supported_pub_key_algs=ALGORITHMS)
    except Exception as exc:  # noqa: BLE001 — every verification failure is the same refusal
        raise ProblemException(400, f"The passkey could not be verified: {exc}", code="passkey_invalid") from None
    # Another account's credential id is invisible under RLS; ask with the auth flag.
    async with identity_lookup(db) as lookup:
        taken = await lookup.scalar(select(Passkey.id).where(Passkey.credential_id == verified.credential_id))
    if taken is not None:
        raise ProblemException(409, "This passkey is already registered", code="passkey_exists")
    transports = (credential.get("response") or {}).get("transports")
    passkey = Passkey(user_id=user.id, credential_id=verified.credential_id, public_key=verified.credential_public_key,
                      sign_count=verified.sign_count, name=(name or "").strip()[:64] or None,
                      transports=[t for t in transports if isinstance(t, str)][:8] if isinstance(transports, list) else None)
    db.add(passkey)
    await db.commit()
    await db.refresh(passkey)
    return passkey


# ---------------------------------------------------------------- sign-in

async def login_options(db: AsyncSession) -> dict:
    """Runs under the auth flag. Names no account: the authenticator offers
    the user's discoverable passkeys for this site."""
    rp_id, _, _ = _rp()
    challenge = secrets.token_bytes(32)
    options = generate_authentication_options(rp_id=rp_id, challenge=challenge, timeout=TIMEOUT_MS,
                                              user_verification=UserVerificationRequirement.REQUIRED)
    row = await _new_challenge(db, purpose="login", challenge=challenge, user_id=None)
    return {"challenge_id": str(row.id), "options": _options_dict(options)}


async def _check_assertion(db: AsyncSession, passkey: Passkey, credential: dict, challenge: bytes) -> None:
    rp_id, _, origins = _rp()
    handle = (credential.get("response") or {}).get("userHandle")
    if handle:
        try:
            if base64url_to_bytes(handle) != passkey.user_id.bytes:
                raise ValueError("user handle does not match the passkey")
        except Exception:  # noqa: BLE001
            raise ProblemException(401, "The passkey could not be verified", code="passkey_invalid") from None
    verified = verify_authentication_response(
        credential=credential, expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origins,
        credential_public_key=passkey.public_key, credential_current_sign_count=passkey.sign_count,
        require_user_verification=True)
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = utcnow()


async def login(db: AsyncSession, *, challenge_id: uuid.UUID, credential: dict) -> User:
    """Runs under the auth flag. Returns the user whose passkey signed."""
    challenge = await _claim(db, challenge_id, purpose="login", status=401, code="passkey_invalid")
    passkey = await db.scalar(select(Passkey).where(Passkey.credential_id == _raw_id(credential)))
    if passkey is None:
        raise ProblemException(401, "The passkey could not be verified", code="passkey_invalid")
    try:
        await _check_assertion(db, passkey, credential, challenge)
    except ProblemException:
        raise
    except Exception:  # noqa: BLE001
        raise ProblemException(401, "The passkey could not be verified", code="passkey_invalid") from None
    user = await db.get(User, passkey.user_id)
    if user is None or user.status != "active":
        raise ProblemException(401, "Account not active", code="unauthenticated")
    await db.commit()
    return user


# ---------------------------------------------------------------- L4 step-up

def action_digest(action: PendingAction) -> bytes:
    """What a step-up assertion is bound to: this action and its exact payload."""
    return hashlib.sha256(f"spidy-step-up/v1:{action.id}:{action.payload_hash or ''}".encode()).digest()


async def step_up_options(db: AsyncSession, user: User, action: PendingAction) -> dict:
    rp_id, _, _ = _rp()
    keys = (await db.scalars(select(Passkey).where(Passkey.user_id == user.id))).all()
    if not keys:
        raise ProblemException(409, "Add a passkey before approving this action", code="passkey_required")
    challenge = action_digest(action) + secrets.token_bytes(16)
    options = generate_authentication_options(rp_id=rp_id, challenge=challenge, timeout=TIMEOUT_MS,
                                              allow_credentials=[_descriptor(p) for p in keys],
                                              user_verification=UserVerificationRequirement.REQUIRED)
    row = await _new_challenge(db, purpose="step_up", challenge=challenge, user_id=user.id, action_id=action.id)
    return {"challenge_id": str(row.id), "options": _options_dict(options)}


def _refuse(message: str) -> ProblemException:
    return ProblemException(403, message, code="step_up_invalid")


async def verify_step_up(db: AsyncSession, *, user_id: uuid.UUID, action: PendingAction, header: str | None) -> str:
    """Checks the `X-Spidy-StepUp` assertion for an L4 approval. Returns the
    step-up method recorded in the trace."""
    if not header:
        raise ProblemException(403, "This action needs a passkey check (step-up) to approve", code="step_up_required")
    try:
        data = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))
        challenge_id, credential = uuid.UUID(str(data["challenge_id"])), data["credential"]
        if not isinstance(credential, dict):
            raise ValueError
    except Exception:  # noqa: BLE001
        raise _refuse("The step-up header is not valid") from None
    challenge = await _claim(db, challenge_id, purpose="step_up", user_id=user_id, action_id=action.id,
                             status=403, code="step_up_invalid")
    if challenge[:32] != action_digest(action):
        raise _refuse("The step-up was made for a different action")
    passkey = await db.scalar(select(Passkey).where(Passkey.user_id == user_id,
                                                    Passkey.credential_id == _raw_id(credential)))
    if passkey is None:
        raise _refuse("The step-up passkey is not one of yours")
    try:
        await _check_assertion(db, passkey, credential, challenge)
    except ProblemException:
        raise _refuse("The step-up passkey could not be verified") from None
    except Exception:  # noqa: BLE001
        raise _refuse("The step-up passkey could not be verified") from None
    return "webauthn_uv"
