# 0068. Fixes from the competition readiness audit

- **Status:** Accepted (22 Dec 2026). On the user's request to "start the code fixes" from the 22 December
  competition readiness audit, before the deploy. No new features; nothing here changes what SPIDY can do.
- **Relates to:** ADR 0057 (plan kept, atomic claim, read-back), ADR 0056 (live voice and its ticket),
  ADR 0045 (PostgreSQL and row security), ADR 0067 (email alerts).

## Context

The audit (deliverables/audit, 22 Dec) found no Critical or High issues. It listed these smaller ones:

- **No browser-safety headers.** The live site sends HSTS and nosniff from Nginx, but no Content-Security-Policy and
  nothing that stops another site from framing SPIDY.
- **Read-back covered only 2 approval actions** (renewal pack and shared task). A shared calendar event and an email
  draft were carried out but not checked against what was approved, so "What SPIDY did" showed "Not checked".
- **The voice socket's origin check was skipped when no CORS origins were configured,** which is the case on the
  judge demo, where the app and the API share an address. The one-time ticket still applied.
- **A misleading error code.** Because the web app is served from "/", every unknown address matched it, and the
  404 for an API path that does not exist came back as `tenant_forbidden` instead of `not_found`.
- **Six household tools had no direct tests:** `task_list`, `task_complete`, `shopping_list`, `calendar_add`,
  `calendar_list` and `expense_add`.
- **No check of the web app itself.** The app has no unit tests; only the TypeScript check ran.

## Decision

1. **Security headers on every response** (`app/core/security_headers.py`), added only when a response does not
   set its own:
   - `Content-Security-Policy`: everything from SPIDY's own address only; `blob:` allowed for scripts because live
     voice loads its audio worklet from a blob; inline styles allowed because React Native Web writes them;
     `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`.
   - `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`,
     `Permissions-Policy`: camera and microphone for SPIDY itself only; location, payment and USB off.
   - HSTS and nosniff stay with the proxy, which already sends them.
2. **Read-back for two more actions** (`app/actions/verify.py`):
   - **Calendar event:** the saved event is read back and its owner, title, start time, members and visibility must
     match the approved ones, and it must not be deleted.
   - **Email draft:** the kept draft's recipient, address, subject and body must match the approved draft.
   - Read-back now covers 4 actions: renewal pack, shared task, shared calendar event and email draft. Others still
     show "Not checked", as before; nothing is marked checked that wasn't.
3. **Voice socket, same site only when no origins are configured** (`app/voice/live.py`): a browser call is
   accepted only when its `Origin` host equals the address it connected to. A configured CORS list still wins. A
   native app sends no `Origin` and is still accepted with its ticket.
4. **404 code:** a 404 is `tenant_forbidden` only when it comes from an API route (a record you cannot see).
   A 404 from the web app's static files, or for a path that matches nothing, is `not_found`.
5. **Tests:** `tests/test_audit_hardening.py` (headers, the 404 code, both read-backs and their mismatch cases, and
   the six household tools including the expense refusals) and one new live-voice test for the origin check.
6. **A judge-journey check for the web app** (`app/e2e/judge-journey.mjs`, no new dependencies): it drives Chrome
   or Edge through the demo the way a judge would (demo family opens, Meet the agents, ask for a renewal pack,
   approve, read-back shown) and fails on any step that does not appear, on anything the policy blocks, and on any
   uncaught page error. It runs against a local server or the live site.

## Consequences

- The deploy brings the headers to the live site through the app; Nginx is not changed.
- If a future feature loads anything from another address (a font, a script, an image), the policy will block it:
  add that address to the policy on purpose, and run the journey check.
- L3 approvals still use the device key without a fingerprint or face check; that is unchanged and stays in the
  audit as a known limit.
