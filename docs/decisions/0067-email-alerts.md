# 0067. Email alerts to your own verified address

- **Status:** Accepted (22 Dec 2026). On the user's request to use the mailbox set up in `.env` so a judge who gives
  a test address gets emails "based on action", for the demo. The user chose all three emails and a limit of 10 a
  day per person.
- **Relates to:** ADR 0054 (sending only to your own verified address), ADR 0065 (approved drafts emailed to you),
  ADR 0064 (notifications and today's summary), ADR 0027 (notification preferences; push not built), ADR 0012 and
  0021 (outbox, worker and worker role).

## Context

- SPIDY already emails the person's own verified address once, after they approve a renewal pack or an email draft.
- Everything else SPIDY notices (expiring documents, today's summary, something waiting for approval) only reaches
  the in-app feed. Phone push is not built (W51).
- On the demo, a judge would like to see SPIDY reach them outside the app, using a test address of their own.
- The demo is public, so anyone could type any address. Verification with a code already stops sending to an
  address the visitor doesn't control; a limit is still needed so the demo can't be used to send lots of mail.

## Decision

1. **Email alerts are opt-in, per person, with a switch in More next to the verified address.**
   - The switch works only for a verified address and only when email is on for the server.
   - Changing the address turns alerts off; removing it removes everything, as before.
2. **Three emails, all to that address only:**
   - **Sample**, at once when the switch is turned on: the newest notifications (up to 8, most urgent first), or
     "nothing needs your attention". Everything in the feed at that moment counts as already emailed, so the first
     digest carries only what is new.
   - **Digest**, from the worker after a job adds notifications (the morning check, an accepted invitation): one
     email bundling everything not yet emailed, up to 12 lines.
   - **Approval waiting**, from the worker when SPIDY proposes something: "SPIDY prepared an email draft and is
     waiting for you. Open SPIDY to look at it." It names no person, document or text (DC9), and nothing in any
     alert email can approve: there is no link that acts.
3. **Limits.**
   - **Per person:** 10 alert emails a rolling day (`SPIDY_EMAIL_ALERTS_PER_DAY`), counted in a new table.
   - **Per server:** 60 an hour (`SPIDY_EMAIL_ALERTS_PER_HOUR_SERVER`), in the shared rate-limit store. Unlike the
     request limits it fails closed: if Redis is down, nothing is sent.
   - Over a limit, a digest's notifications stay unemailed and go in a later one; an approval note is dropped.
   - Codes keep their own limit (3 an hour, ADR 0054).
4. **How it runs.**
   - A new outbox event, `action.proposed`, when a new proposal is created. Its subscriber queues an `alert_email`
     job with the action id; each approval gets its own job.
   - After any household job that adds notifications, the worker queues one `alert_email` job for that person, only
     if their alerts are on (not queued twice).
   - The job checks again that alerts are on, sends the approval note if the action is still waiting and wasn't
     emailed (`approval:<action id>` is unique), then the digest. Notifications are locked while it runs.
5. **Data (migration 0036).**
   - `delivery_addresses.alerts_since`: on since when; NULL is off.
   - `notifications.emailed_at`.
   - `alert_emails`: one row per alert email (kind, masked address, status, count, dedupe key), in schema `personal`
     with forced RLS on the person's own rows.
   - The worker role gets only what the job uses: listed columns of `delivery_addresses` (never the code hash) and
     `pending_actions` (never the arguments), `alert_emails`, and `UPDATE (emailed_at)` on notifications.
6. **The mailbox settings.** The common `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
   `EMAIL_USE_SSL` and `DEFAULT_FROM_EMAIL` names now work as well as SPIDY's own (`SPIDY_SMTP_*`,
   `SPIDY_EMAIL_FROM`); SPIDY's win if both are set. The provider is still chosen only by `SPIDY_EMAIL_PROVIDER`,
   and a judge demo still needs `SPIDY_EMAIL_IN_DEMO=true` for a real mailbox. `SPIDY_APP_URL`, if set, adds an
   "Open SPIDY" link.

## Consequences

- A judge can verify a test address, turn alerts on and get a real email within seconds, then more as SPIDY works.
- On a demo server the emails say the family is synthetic.
- The emails are in English, also for an Arabic user (later).
- With a real mailbox, a code or alert can land in spam; the sender's domain setup (SPF, DKIM) is outside SPIDY.

## Found, not changed

- `pack_delivery` (ADR 0054, 0065) reads `pending_actions`, `delivery_addresses` and writes `deliveries`, but the
  worker role was never granted those tables. It works while the worker runs on the main role, which is how the
  demo runs today. If the separate worker login is turned on (ADR 0021), approved packs and drafts would fail to
  email until the role gets those grants. Left for its own change, with a test under the worker role.

## Not done

- Not seen with a real mailbox from this machine: tests and the screen check use the mock mailbox only.
- No Arabic email text. No per-kind choice (all three come together).
