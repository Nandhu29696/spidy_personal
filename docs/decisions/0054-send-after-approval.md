# 0054. Live automation: email and Google Calendar after approval, only to your own

- **Status:** Accepted (17 Dec 2026), on the user's instruction to start the Dubai demo plan's live automation
  ("need to start impl"), using the recommended channel: calendar plus email. Email is step 1;
  Google Calendar is step 2 ("next start google calendar", same day), below.
- **Relates to:** `docs/programme/DUBAI_DEMO_PLAN.md` (feature 5), ADR 0012 (outbox and worker),
  ADR 0016 (approvals bound to a payload hash), ADR 0047 (events run once), ADR 0048 (judge demo),
  ADR 0053 (family server rules).

## Context

Until now, an approved renewal pack stays inside SPIDY: reminders, a calendar file to download, and a draft
message the user sends themselves. The Dubai demo needs one real task done end to end. The rule stays: SPIDY
never pays or submits, and sends only after approval, only to the family's own verified addresses.

Password sign-ups never verify their email, and demo accounts have made-up addresses. So SPIDY cannot treat
the account email as a verified place to send to.

## Decision

1. **Recipient: only the signed-in person's own verified address.**
   - The person adds an address in the app; SPIDY emails it a 6-digit code. The code is valid for 15 minutes,
     with 5 tries. Only a hash of the code is stored.
   - At most 3 codes an hour per person.
   - Changing the address clears the verification.
   - Removing it stops all email at once.
   - SPIDY never emails other family members. A draft message to them stays a draft.
2. **The approval names the email.**
   - When the person has a verified address, the renewal pack's payload includes
     `email_to: {address_id, masked}`. The approval card says "and email the checklist to n•••@gmail.com".
   - The payload hash binds the approval to that address (ADR 0016).
   - When the pack runs, SPIDY checks that the address is still verified and unchanged. If not, it skips the
     email and says so.
3. **Sending happens in the worker, once.**
   - Running the pack emits `renewal_pack.executed`. The worker's `pack_email` job sends every executed pack
     not yet emailed.
   - Each send has a `deliveries` row with the unique key `email:<action id>`, so a retried job or a second
     event never sends twice.
   - A failure is recorded, and the person gets a notification. Nothing retries without limit.
4. **What the email holds:**
   - the checklist: each step, its start-by date, the reason, and where to check the official requirements;
   - the calendar file attached.
   - It holds no document numbers.
   - It leaves the server for the email provider the server is set up with.
5. **The email provider is a setting; off by default.**
   - `SPIDY_EMAIL_PROVIDER=off|mock|smtp`.
   - `off`: no address can be added and no pack offers email.
   - `mock`: nothing leaves the server. The email is recorded, and the app labels it "Mock: not really sent".
     Because the verification code can never arrive, the app shows it instead, labelled as a mock (added
     19 Dec 2026). This never happens on a family server, or when a real mailbox sends the code.
   - `smtp`: a real mailbox (`SPIDY_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, `SPIDY_EMAIL_FROM`), for
     example the domain's own mailbox.
   - Tests use only `mock` or a fake sender.
6. **Judge demo.**
   - A `judge_demo` server allows only `mock` unless `SPIDY_EMAIL_IN_DEMO=true`. The public demo has no sign-in,
     so real email there would let anyone send codes to any address.
   - With it on, the same limits apply.
7. **Tables (migration 0031, schema `personal`, forced row-level security on the person's own rows):**
   - `delivery_addresses`;
   - `deliveries`.

## Consequences

- The demo can show a real email arriving after approval on the phone, without any Google or Meta review.
- A real mailbox needs its password in the server's environment, like every other secret.
- An email provider sees the checklist. The person chose this by adding the address and approving each pack.

## Step 2: Google Calendar

1. **The person connects their own Google Calendar** in Memory and privacy.
   - It uses the existing Google OAuth client (`GOOGLE_OAUTH_CLIENT_ID`, `_SECRET`) and this server's callback
     (`GOOGLE_CALENDAR_REDIRECT_URI`). Calendar is offered only when all three are set.
   - Scopes: `openid email calendar.events`. SPIDY can add and change events, nothing more. If the person
     unticks calendar access, nothing is connected.
   - The browser comes back to `GET /api/v1/calendar/google/callback` without SPIDY's sign-in. A random
     `state` decides whose calendar it is: 256 random bits, kept only as a hash, for 10 minutes, usable once.
     A wrong guess does not cancel the real link, so knowing someone's user id cannot block their connect.
   - The refresh token is sealed with the household's data key (`calendar.refresh_token`) and never stored as
     text. `python -m app.ops.data_key rotate` re-wraps the household data key, so the token still opens.
     `--new-deks` gives the household a new data key and does not know this field, so the token then no longer
     opens: SPIDY marks the connection "needs reconnect" and tells the
     person.
   - Disconnecting revokes the token at Google and deletes it.
2. **The approval names it.** The pack's payload includes `calendar_to: {connection_id, account}`, and the
   approval card says "the dates added to your Google Calendar (o•••@gmail.com)".
3. **The worker adds the dates once.**
   - The same `pack_delivery` job as email, key `calendar:<action id>`.
   - Each date becomes an all-day event with a fixed id made from the action and the step. If the job ever runs
     again, Google refuses the same id (409), which counts as done, so there are no duplicates.
   - If Google says access was removed, the connection is marked "needs reconnect", the person is told, and
     packs stop offering Calendar until they reconnect.
4. **Before real families use it:**
   - The Google OAuth app stays in **test mode** with named test users.
   - Publishing it needs Google's verification of the `calendar.events` scope, which takes weeks.

## Not built yet

- WhatsApp.
- A mock calendar for the judge demo. Today Calendar appears only on a server with a Google client.
