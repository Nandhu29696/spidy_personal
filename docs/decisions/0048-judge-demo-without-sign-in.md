# 0048. A judge demo that opens with no sign-in

- **Status:** Accepted (12 Dec 2026). The mentor session of 11 Dec 2026 and the user's choices of 12 Dec 2026 (`docs/programme/MENTOR_ACTIONS_PLAN.md`): the demo runs on Render + Neon, with live Gemini under low caps. Tracker W81.
- **Phase:** 0 (competition, deadline 15 Dec 2026). Blueprint references: §9.10 (the Render demo holds synthetic data only), §14.7 (rate limits), §21.3 (AI allowance), §10.9 (account erasure).

## Context

- Judges open a link and a 2-minute video. The mentor said they do not log in or register: a locked page sends them to the next entry.
- The app opens on a sign-in card. A signed-in account can load the synthetic Haddad family (`POST /compliance/demo/seed`).
- Approvals are signed by the device's own key (ADR 0016, 0035). That must stay true in the demo, because it is what the demo shows.

## Decision

1. **`SPIDY_DEMO_MODE`, off by default.** Only a deployment that holds no real data turns it on. Off, `POST /demo/start` answers 404.
2. **`POST /api/v1/demo/start`** (`app/demo/router.py`), with no sign-in:
   - makes an account whose email is on the reserved `demo.spidy.invalid` domain, with **no password**, ending after `SPIDY_DEMO_HOURS` (24) in `users.demo_expires_at`;
   - returns a short access token, as a sign-in does before a device is registered.
3. **The app** (`EXPO_PUBLIC_SPIDY_DEMO=1` at build time):
   - starts a demo instead of showing sign-in;
   - registers its own device key (`POST /devices`) exactly as after a sign-in, then seeds the synthetic family;
   - shows a banner (synthetic, resets after 24 hours, approvals are real) with **Start over**.
4. **An ended demo is refused at once**: requests and token refresh answer 401 "This demo has ended". The demo app then starts a new one by itself.
5. **The daily `account_purge` erases ended demo accounts** with everything they hold (`ON DELETE CASCADE`, as in ADR 0032).
   - Migration 0028 adds `users.demo_expires_at`, and extends the users policy so the worker sees an account once its demo has ended, and nothing else new.
   - The worker role can read the new column.
6. **Limits:**
   - new demos per client address an hour (`SPIDY_DEMO_STARTS_PER_HOUR`, 5); behind Render's proxy the address is the forwarded one;
   - demos running at once (`SPIDY_DEMO_MAX_RUNNING`, 200), else 503 `demo_busy`;
   - AI: the deployment's own caps, set low for the demo in `render.yaml` (20 requests an hour per account, 25 actions and USD 0.25 a month per household), plus a spending limit the user sets on a Gemini key used only by the demo.

## Consequences

- Anyone with the link can use the demo, and nothing they enter is kept beyond the next purge after 24 hours.
- The demo deployment must never hold real data; `SPIDY_DEMO_MODE` stays off elsewhere.
- Demo accounts cannot be signed into with a password. Passkeys are not blocked, but a passkey only reopens a demo account until it ends.
- Real accounts are untouched: `demo_expires_at` is NULL for them, and every check reads it only when it is set.

## Checks

- `tests/test_demo.py` (7): off by default; a demo opens the synthetic family; no password sign-in; per-address limit; running cap; an ended demo refused; the purge erases ended demos only.
- `tests/test_isolation_pg.py::test_demo_accounts_under_rls`: the worker sees a demo account only once it has ended; the purge erases it with its household.
- `webcheck/run.py demo` (10): the link opens the family with no sign-in, this browser registers its key, a reload keeps the demo, Start over and an ended demo both give a new one.
