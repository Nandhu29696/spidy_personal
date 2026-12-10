# 0016. Passkeys (WebAuthn) for sign-in and L4 step-up, server side

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice"; passkeys (server side) were the suggested next slice.
- **Phase:** 1

## Context

The blueprint lists passkeys for Phase 1 (§24.4). It names four routes, `POST /auth/passkey/{register,login}/{options,verify}` (§14.10), which have returned 501 since before this programme.

L4 actions need "L3 plus biometric step-up (Android Keystore key with user authentication, or a WebAuthn passkey with user verification)" (§10.5). The step-up travels as `X-Spidy-StepUp: <assertion>` "over the action hash" (§14.4, §11.11).

The `webauthn` package (py_webauthn 3.0.1) is already pinned. The Android Keystore path is blocked: it needs the phone and a development build. A passkey can be tested end to end in Chrome with its virtual authenticator.

## Decision

1. **Ceremonies are verified by py_webauthn.** The server adds the rest (`app/auth/passkeys.py`):
   - **Challenges are server-side and single-use.** Each is 32 random bytes in the new `webauthn_challenges` table (migration `0009`) and lives 5 minutes. It is claimed by a conditional `UPDATE ... WHERE used_at IS NULL` and committed *before* the response is checked. A failed attempt therefore burns the challenge, and two concurrent attempts cannot both use it. Expired rows are deleted when new challenges are made, so no sweep job is needed.
   - **User verification is always required**, in both the options and the verification. A passkey here is a biometric or PIN check on the user's own authenticator, not presence alone.
   - **Registration asks for a discoverable credential** (`residentKey: required`) and excludes passkeys the account already has.
   - **Algorithms:** ES256, EdDSA and RS256. Attestation is `none`: SPIDY does not restrict authenticator makes.
2. **Registration.**
   - `register/options` needs the bearer token.
   - `register/verify` is also **device-signed**, because adding a sign-in method is a security-relevant write. It stores the credential id, the COSE public key, the sign count, the reported transports and an optional label.
   - A credential id already registered to any account is refused with `409 passkey_exists`, checked through the auth flag (ADR 0014).
3. **Sign-in.**
   - `login/options` names **no account** (no `allowCredentials`), so it reveals nothing about which emails exist or have passkeys. The authenticator offers the user's discoverable passkeys.
   - `login/verify` finds the passkey by credential id. When a user handle is present, it must match the passkey's user.
   - It updates the sign count and `last_used_at`, then returns tokens **exactly as `/auth/login` does**: device-bound with a refresh token when `device_id` names one of the account's devices; otherwise a short access token only.
   - Both run under the auth flag.
4. **List and remove.**
   - `GET /auth/passkeys` lists a user's passkeys: label, created and last used.
   - `DELETE /auth/passkeys/{id}` removes one, device-signed.
   - Adding and removing a passkey are written to the activity trace (`passkey_added`, `passkey_removed`).
5. **L4 step-up.**
   - `POST /actions/{id}/step-up/options` issues a challenge for one pending action. The challenge is SHA-256 over `spidy-step-up/v1:{action id}:{payload hash}` (32 bytes), followed by 16 random bytes, and only the user's own passkeys are allowed.
   - The client returns `X-Spidy-StepUp: base64url(JSON {challenge_id, credential})` on the device-signed `POST /actions/{id}/authorize`.
   - For any action with level 4 or above, authorize checks all of the following before claiming the action:
     - the challenge is unused, unexpired, for this user and this action;
     - its first 32 bytes match the action and payload;
     - the passkey is the user's own;
     - the assertion verifies, with user verification.
   - Failures:
     - a missing header is `403 step_up_required`;
     - any other failure is `403 step_up_invalid`;
     - asking for options on an L3 action is `409 step_up_not_needed`;
     - asking with no passkey is `409 passkey_required`.
   - The approval trace records `step_up: webauthn_uv`.
6. **Configuration.**
   - `SPIDY_WEBAUTHN_RP_ID` (default `localhost`), `SPIDY_WEBAUTHN_RP_NAME` and `SPIDY_WEBAUTHN_ORIGINS` (default `http://localhost:8081,http://localhost:8001`).
   - On Render the relying-party id and origin are left for the user to set (`sync: false`). Until they are, ceremonies fail closed on the origin check.
   - The Android app's origin (`android:apk-key-hash:...`) can be added to the list once the phone build exists.
7. **No action is moved to L4 in this slice.** Data export is L4 in the blueprint but stays L3 until the app has the passkey buttons. Moving it now would make export impossible from the app. The tests raise an export to L4 directly in the database to exercise the mechanism.

## Consequences

- **The 501 stubs are gone.** The four routes are real and tested:
  - with a software authenticator in `tests/test_passkeys.py`;
  - under RLS on PostgreSQL, in `test_passkeys_work_under_rls`;
  - in real Chrome with the CDP virtual authenticator, through registration, sign-in, step-up, and refusal without user verification.
- **`webauthn_challenges` is a new identity-scoped table** under forced RLS: own rows, or the auth flag for login, whose challenges have no user.
- **Two new response codes:** `401 passkey_invalid` for sign-in, and `400 passkey_invalid` or `challenge_invalid` for registration.
- **Not built:**
  - the app's "Add a passkey" (Settings) and "Use a passkey" (sign-in) buttons;
  - moving export, member removal and account deletion to L4;
  - the Android Keystore confirm key (`keystore_biometric`);
  - the `approvals` table that would store `step_up_method` (§12.3);
  - rate limits on the sign-in routes, which `/auth/login` also lacks.
