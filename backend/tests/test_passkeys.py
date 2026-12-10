"""Passkeys: registration, sign-in and L4 step-up (ADR 0016). Synthetic data only.

A software authenticator builds real WebAuthn responses (P-256, "none"
attestation, user verification), so the server's checks run end to end
without a browser. The browser path is checked separately with Chrome's
virtual authenticator."""

import base64
import hashlib
import json
import os
import uuid

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from webauthn.helpers import encode_cbor

from app.db.models.pending_action import PendingAction
from tests.signing_helper import sign_headers
from tests.test_api_contract import assert_problem, send
from tests.test_household import _owner

ORIGIN = "http://localhost:8081"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class SoftAuthenticator:
    """One passkey on a software authenticator."""

    def __init__(self, *, rp_id: str = "localhost", origin: str = ORIGIN, uv: bool = True) -> None:
        self.rp_id, self.origin, self.uv = rp_id, origin, uv
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(32)
        self.count = 0
        self.user_handle: str | None = None

    def _cose(self) -> bytes:
        n = self.key.public_key().public_numbers()
        return encode_cbor({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})

    def _auth_data(self, attested: bool) -> bytes:
        self.count += 1
        flags = 0x01 | (0x04 if self.uv else 0) | (0x40 if attested else 0)
        data = hashlib.sha256(self.rp_id.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")
        if attested:
            data += bytes(16) + len(self.cred_id).to_bytes(2, "big") + self.cred_id + self._cose()
        return data

    def _client_data(self, kind: str, challenge: str, origin: str | None) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin or self.origin,
                           "crossOrigin": False}).encode()

    def create(self, options: dict, *, origin: str | None = None) -> dict:
        self.user_handle = options["user"]["id"]
        client = self._client_data("webauthn.create", options["challenge"], origin)
        att = encode_cbor({"fmt": "none", "attStmt": {}, "authData": self._auth_data(True)})
        return {"id": b64(self.cred_id), "rawId": b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": b64(client), "attestationObject": b64(att), "transports": ["internal"]},
                "clientExtensionResults": {}}

    def get(self, options: dict, *, origin: str | None = None, signer=None) -> dict:
        client = self._client_data("webauthn.get", options["challenge"], origin)
        auth = self._auth_data(False)
        sig = (signer or self.key).sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.cred_id), "rawId": b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": b64(client), "authenticatorData": b64(auth), "signature": b64(sig),
                             "userHandle": self.user_handle},
                "clientExtensionResults": {}}


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _register(me, authn: SoftAuthenticator, name: str = "Synthetic laptop"):
    opts = (await me.client.post("/api/v1/auth/passkey/register/options", headers=me.auth)).json()
    return await send(me, "POST", "/api/v1/auth/passkey/register/verify",
                      {"challenge_id": opts["challenge_id"], "credential": authn.create(opts["options"]), "name": name})


async def _login(client: AsyncClient, authn: SoftAuthenticator, device_id: str | None = None, **get_kwargs):
    opts = (await client.post("/api/v1/auth/passkey/login/options")).json()
    body = {"challenge_id": opts["challenge_id"], "credential": authn.get(opts["options"], **get_kwargs)}
    if device_id:
        body["device_id"] = device_id
    return await client.post("/api/v1/auth/passkey/login/verify", json=body), opts


async def test_register_then_sign_in_with_a_passkey(client: AsyncClient) -> None:
    me = await _owner(client, "pk1@example.com")
    authn = SoftAuthenticator()
    opts = (await client.post("/api/v1/auth/passkey/register/options", headers=me.auth)).json()["options"]
    assert opts["rp"]["id"] == "localhost"
    assert opts["authenticatorSelection"]["residentKey"] == "required"
    assert opts["authenticatorSelection"]["userVerification"] == "required"

    made = await _register(me, authn)
    assert made.status_code == 201, made.text
    listed = (await client.get("/api/v1/auth/passkeys", headers=me.auth)).json()
    assert [p["name"] for p in listed] == ["Synthetic laptop"] and listed[0]["last_used_at"] is None
    again = (await client.post("/api/v1/auth/passkey/register/options", headers=me.auth)).json()["options"]
    assert [c["id"] for c in again["excludeCredentials"]] == [b64(authn.cred_id)]

    # Sign in: options name no account; with a known device, a device-bound refresh token.
    resp, login_opts = await _login(client, authn, device_id=me.device_id)
    assert resp.status_code == 200, resp.text
    assert not login_opts["options"].get("allowCredentials")
    assert login_opts["options"]["userVerification"] == "required"
    tokens = resp.json()
    assert tokens["refresh_token"]
    who = await client.get("/api/v1/auth/passkeys", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert who.status_code == 200 and who.json()[0]["last_used_at"]
    # Without a device: a short access token only, as with a password.
    resp, _ = await _login(client, authn)
    assert resp.status_code == 200 and resp.json()["refresh_token"] is None
    # Someone else's device id earns no refresh token either (and no second prompt).
    other = await _owner(client, "pk1b@example.com")
    resp, _ = await _login(client, authn, device_id=other.device_id)
    assert resp.status_code == 200 and resp.json()["refresh_token"] is None


async def test_registration_is_signed_verified_and_single_use(client: AsyncClient) -> None:
    me = await _owner(client, "pk2@example.com")
    authn = SoftAuthenticator()
    opts = (await client.post("/api/v1/auth/passkey/register/options", headers=me.auth)).json()
    body = {"challenge_id": opts["challenge_id"], "credential": authn.create(opts["options"])}
    unsigned = await client.post("/api/v1/auth/passkey/register/verify", json=body, headers=me.auth)
    assert unsigned.status_code == 401  # adding a sign-in method is a device-signed write

    no_uv = await _register(me, SoftAuthenticator(uv=False))
    assert_problem(no_uv, 400, "passkey_invalid")  # presence alone is not enough
    wrong_site = SoftAuthenticator(origin="https://evil.example")
    assert_problem(await _register(me, wrong_site), 400, "passkey_invalid")

    first = await send(me, "POST", "/api/v1/auth/passkey/register/verify", body)
    assert first.status_code == 201
    replay = await send(me, "POST", "/api/v1/auth/passkey/register/verify", body)
    assert_problem(replay, 400, "challenge_invalid")

    other = await _owner(client, "pk3@example.com")
    stolen = await _register(other, authn)  # the same credential id on another account
    assert_problem(stolen, 409, "passkey_exists")


async def test_sign_in_refuses_bad_assertions(client: AsyncClient) -> None:
    me = await _owner(client, "pk4@example.com")
    authn = SoftAuthenticator()
    assert (await _register(me, authn)).status_code == 201

    resp, _ = await _login(client, authn, origin="https://evil.example")
    assert_problem(resp, 401, "passkey_invalid")
    resp, _ = await _login(client, authn, signer=ec.generate_private_key(ec.SECP256R1()))
    assert_problem(resp, 401, "passkey_invalid")
    resp, _ = await _login(client, SoftAuthenticator())  # never registered
    assert_problem(resp, 401, "passkey_invalid")
    authn_no_uv = SoftAuthenticator(uv=False)
    authn_no_uv.key, authn_no_uv.cred_id, authn_no_uv.user_handle = authn.key, authn.cred_id, authn.user_handle
    authn_no_uv.count = authn.count + 10  # so only the missing UV flag can fail it
    resp, _ = await _login(client, authn_no_uv)
    assert_problem(resp, 401, "passkey_invalid")

    ok, opts = await _login(client, authn)
    assert ok.status_code == 200
    replay = await client.post("/api/v1/auth/passkey/login/verify",
                               json={"challenge_id": opts["challenge_id"], "credential": authn.get(opts["options"])})
    assert_problem(replay, 401, "passkey_invalid")  # each challenge works once


async def test_a_removed_passkey_no_longer_signs_in(client: AsyncClient) -> None:
    me = await _owner(client, "pk5@example.com")
    other = await _owner(client, "pk6@example.com")
    authn = SoftAuthenticator()
    passkey = (await _register(me, authn)).json()
    assert (await send(other, "DELETE", f"/api/v1/auth/passkeys/{passkey['id']}")).status_code == 404
    assert (await client.delete(f"/api/v1/auth/passkeys/{passkey['id']}", headers=me.auth)).status_code == 401
    assert (await send(me, "DELETE", f"/api/v1/auth/passkeys/{passkey['id']}")).status_code == 204
    assert (await client.get("/api/v1/auth/passkeys", headers=me.auth)).json() == []
    resp, _ = await _login(client, authn)
    assert_problem(resp, 401, "passkey_invalid")
    steps = (await me.get("/api/v1/compliance/activity")).json()
    assert {"passkey_added", "passkey_removed"} <= {s["kind"] for s in steps}


async def _l4_export(me, maker, path: str = "/api/v1/me/export") -> dict:
    """A data export proposal, raised to L4 as the blueprint plans (§10.5);
    the app still proposes it at L3 until it can do the step-up."""
    action = (await send(me, "POST", path)).json()
    assert action["id"], action
    async with maker() as db:
        await db.execute(update(PendingAction).where(PendingAction.id == uuid.UUID(action["id"])).values(level=4))
        await db.commit()
    return action


async def _authorize(me, action: dict, step_up: str | None = None):
    path = f"/api/v1/actions/{action['id']}/authorize"
    raw = json.dumps({"payload_hash": action["payload_hash"]}).encode()
    headers = {**sign_headers(me.key, device_id=me.device_id, method="POST", path=path, body=raw), **me.auth,
               "Content-Type": "application/json"}
    if step_up is not None:
        headers["X-Spidy-StepUp"] = step_up
    return await me.client.post(path, content=raw, headers=headers)


async def _step_up(me, action: dict, authn: SoftAuthenticator) -> str:
    opts = await me.client.post(f"/api/v1/actions/{action['id']}/step-up/options", headers=me.auth)
    assert opts.status_code == 200, opts.text
    body = opts.json()
    return b64(json.dumps({"challenge_id": body["challenge_id"], "credential": authn.get(body["options"])}).encode())


async def test_an_l4_approval_needs_a_passkey_step_up(client: AsyncClient, maker) -> None:
    me = await _owner(client, "pk7@example.com")
    l3 = (await send(me, "POST", me.h("/memories/forget-all"))).json()
    assert l3["level"] == 3
    assert_problem(await client.post(f"/api/v1/actions/{l3['id']}/step-up/options", headers=me.auth), 409, "step_up_not_needed")

    action = await _l4_export(me, maker)
    assert action["level"] == 4  # export is L4 itself now (ADR 0017)
    assert_problem(await client.post(f"/api/v1/actions/{action['id']}/step-up/options", headers=me.auth), 409, "passkey_required")
    assert_problem(await _authorize(me, action), 403, "step_up_required")

    authn = SoftAuthenticator()
    assert (await _register(me, authn)).status_code == 201
    opts = (await client.post(f"/api/v1/actions/{action['id']}/step-up/options", headers=me.auth)).json()["options"]
    assert [c["id"] for c in opts["allowCredentials"]] == [b64(authn.cred_id)]

    assert_problem(await _authorize(me, action, "not-base64-json"), 403, "step_up_invalid")
    # A step-up made for another action cannot approve this one.
    other = await _l4_export(me, maker, me.h("/memories/forget-all"))
    assert other["id"] != action["id"]
    assert_problem(await _authorize(me, action, await _step_up(me, other, authn)), 403, "step_up_invalid")
    # Another passkey's signature, or no user verification, fails and burns the challenge.
    forged = SoftAuthenticator()
    forged.cred_id, forged.user_handle, forged.count = authn.cred_id, authn.user_handle, authn.count + 10
    assert_problem(await _authorize(me, action, await _step_up(me, action, forged)), 403, "step_up_invalid")
    lazy = SoftAuthenticator(uv=False)
    lazy.key, lazy.cred_id, lazy.user_handle, lazy.count = authn.key, authn.cred_id, authn.user_handle, authn.count + 10
    assert_problem(await _authorize(me, action, await _step_up(me, action, lazy)), 403, "step_up_invalid")
    still = [a for a in (await me.get("/api/v1/compliance/actions")).json() if a["id"] == action["id"]][0]
    assert still["status"] == "pending"  # nothing ran

    header = await _step_up(me, action, authn)
    done = await _authorize(me, action, header)
    assert done.status_code == 200, done.text
    assert done.json()["action"]["status"] == "executed"
    approved = [s for s in done.json()["trace"] if s["kind"] == "approved"][0]
    assert approved["detail"]["step_up"] == "webauthn_uv"
    assert_problem(await _authorize(me, action, header), 409, "already_executed")
