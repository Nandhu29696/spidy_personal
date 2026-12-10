# 0017. Passkeys in the app (web), and data export at L4

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice", after the suggestion to build the app side of passkeys and then move export to L4.
- **Phase:** 1 (passkeys, §24.4) and 2 (Screens 3 and 17, §19.6, §19.20)

## Context

ADR 0016 built passkeys on the server: registration, discoverable sign-in, list and remove, and the L4 step-up (`X-Spidy-StepUp`). It deliberately left every action below L4, because the app could not yet do a passkey check.

§10.5 and §5.13.1 put data export at L4 ("L3 plus biometric step-up"). Screen 3 (§19.6) has a "Use a passkey" button, and Settings (§19.20) manages sign-in methods.

The native Android app needs a passkey module and a development build, and that is blocked on the phone. The web app can use the browser's WebAuthn API today.

## Decision

1. **Browser WebAuthn helper** (`app/src/lib/passkey.ts`):
   - It converts the server's JSON options (base64url) to the browser's binary form, runs `navigator.credentials.create` or `get`, and returns the credential as JSON in the shape py_webauthn verifies.
   - The conversions are written out by hand rather than using the newer `PublicKeyCredential.parse*FromJSON` and `toJSON` helpers, so older browsers work too.
   - `passkeysAvailable()` is true only in a secure browser context with WebAuthn, which rules out native Android for now.
   - A cancelled or refused prompt (`NotAllowedError` or `AbortError`) is shown as "cancelled, nothing changed", not as an error.
2. **Sign-in.** The sign-in card shows **Use a passkey** where passkeys are available.
   - `SpidyClient.signInWithPasskey()` sends the saved device id when there is one.
   - The server now **ignores** a device id that is unknown, revoked or another account's, instead of refusing. The user has just passed the passkey check, so a second prompt would only be friction. Such a device still gets no refresh token, so the app registers this device next, exactly as after a password sign-in.
3. **Settings.** A **Passkeys** card in More lists passkeys (name, added, last used), removes one (device-signed), and adds one under a name (default "This browser"). Where passkeys are not available it says why ("the Android app needs the phone build first").
4. **Approvals.**
   - For an action at L4, the approval card:
     - shows a fifth guarantee, "Passkey check on this device";
     - labels its button **Approve with a passkey**.
   - `useDesk.decide` asks for the step-up (`client.stepUp`) before the signed authorize. Errors appear **on the card** (`desk.errorFor(id)`), so they are seen on every screen that shows approvals:
     - no passkey (`passkey_required`): "Add a passkey in More, then approve again";
     - a cancelled prompt;
     - a failed check.
5. **Export is L4** (`data_export` `risk_level=4`), as the blueprint says. A device signature alone no longer approves it (`test_export_is_approved_first_then_downloadable` checks the 403, then approves with a passkey).

## Consequences

- **On the web,** a user can add a passkey, sign in with it, and approve an export with it.
- **On the Android app,** export cannot be approved until native passkeys or the Keystore confirm key exist (both need the phone). This is the blueprint's security level, accepted over convenience. The card explains it, and nothing runs.
- **Strings:** new English and Arabic strings in a `passkey` section, plus `signin.passkey`, `approval.approvePasskey` and `approval.passkeyCheck`. The export note now mentions the passkey check. The Arabic is part of the open Arabic review.
- **Local web check:** the local web build calls the API at `http://127.0.0.1:8001` by default. A passkey's relying party cannot be an IP address, so the check ran the page on `http://localhost:8001` with `SPIDY_CORS_ORIGINS=http://localhost:8001`. The Render build is same-origin and needs only `SPIDY_WEBAUTHN_RP_ID` and `SPIDY_WEBAUTHN_ORIGINS` (ADR 0016).
- **Not built:**
  - native passkeys on Android;
  - the Keystore confirm key;
  - member removal and account deletion at L4 (no endpoints yet);
  - the full-screen `ApprovalSheet`.
