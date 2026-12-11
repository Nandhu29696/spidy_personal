# 0038. Signing out ends sessions and open notification streams

- **Status:** Accepted (Phase 1, 11 Dec 2026). Tracker item W63, suggested during slice 10 (ADR 0018). On 10 Dec 2026 the user said "continue with W27. No need to ask further. continue until everything completed"; on 11 Dec 2026 the user pointed out that 34 tracker items were still open.
- **Phase:** 1. Blueprint references:
  - §10.6: short-lived access tokens, refresh rotation, "sign out everywhere";
  - §10.7: devices, and revoking one;
  - §14.10: `GET /notifications/stream`.

## Context

- An access token is a signed JWT that lives 15 minutes. Signing out everywhere (`POST /auth/logout-all`) revoked the refresh tokens only. A copied access token kept working until it expired, and so did one from a revoked device on any unsigned request.
- In the app, "Sign out" only cleared the session on the device. The server was not told, so the device's refresh token stayed valid for 30 days.
- An open notification stream (ADR 0018) checked the token only when it opened. It then ran for up to 5 minutes, through a sign-out, a device revocation, a closed account or a removal from the household.

## Decision

1. **Cut-offs instead of a token deny-list.** Migration `0023` adds `users.sessions_revoked_at` and `devices.signed_out_at`. An access token issued before the account's cut-off, or before its device's cut-off, is refused.
   - Access tokens now carry `iat` to the microsecond. A token issued earlier in the same second as a sign-out is refused; one issued just after is accepted.
   - No token store is needed, and the check reads two rows the user already owns under RLS (migration 0008).
2. **One check, used everywhere.** `session_ended()` in `app/auth/deps.py` gives the reason a session has ended, or none:
   - `account_closed`: the account is not active;
   - `signed_out`: the user signed out everywhere, or on this device, after the token was issued;
   - `device_revoked`: the token's device is revoked.
   `get_current_user` runs it on every request and answers 401 with "Signed out", "Device no longer trusted" or "Account not active". The app already treats a 401 by trying a refresh, then signing out.
3. **Sign out on one device:** `POST /auth/logout` revokes the device's refresh tokens and sets its cut-off. The device stays registered, so signing in again on it works. A token with no device (issued before the device was registered) has nothing to sign out of; it expires within 15 minutes, or "sign out everywhere" ends it. The app's Sign out now calls it first, best effort, then clears the session as before.
4. **Sign out everywhere** also sets the account's cut-off.
5. **Open streams look again each time.** On every look (every 2 s, or 15 s when signals reach the stream; ADR 0029), the stream runs `session_ended()` and checks that the caller can still read notifications in the household. If not, it sends `end` with the reason and closes:
   - `signed_out`, `device_revoked`, `account_closed`;
   - `access_removed`: the membership was removed or no longer allows `notifications.read`.
   The stream also ends when the token expires, with `token_expired`, instead of running past it; the app refreshes the token and opens a new stream.
6. **Signals.** Sign-out, sign-out everywhere and device revocation publish the feed signal (ADR 0029) after they commit, so an open stream wakes and ends at once rather than at its next look.

## Tests

- `tests/test_session_end.py` (5, SQLite):
  - signing out on one device ends its stream (`signed_out`, well before the limit) and refuses its token and refresh token; the other device stays signed in; signing in again on the device works;
  - signing out everywhere ends the stream and refuses every token, the device-less one included; no new stream opens; signing in again works;
  - revoking a device ends its stream (`device_revoked`) and refuses its token;
  - a stream ends when its token expires (`token_expired`), and a normal one runs to its limit (`timeout`);
  - a removed member's stream ends (`access_removed`) and cannot be opened again.
- `tests/test_isolation_pg.py::test_session_end_under_rls` (PostgreSQL 17, the app role): sign-out everywhere ends the stream and the token; another account is untouched and sees neither the cut-off nor the devices.

## Deviations and limits

- **Account closure and member removal do not publish a signal.** Their streams end at the next look (within 2 s, or 15 s when signals reach the stream). The closing work runs inside an approved action, and the signal would go out before that commit.
- **One extra read per request**: the user's status and cut-off, plus the device's row when the token names a device. The user row was read already; the device read is new.
- **Android** still polls the feed (W61); the cut-offs apply to its requests just the same.

## Consequences

- A copied access token stops working as soon as its owner signs out, here or everywhere, or revokes its device.
- The app's Sign out now reaches the server. Offline, the session is still cleared on the device; the refresh token then stays valid until it expires or the user signs out everywhere.
- Existing access tokens with a whole-second `iat` keep working until they expire.
