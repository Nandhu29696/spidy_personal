# 0065. Email agent: drafts you send yourself, and a copy to your own address after approval

- **Status:** Accepted (22 Dec 2026). The last of the five agents in `docs/programme/AGENTS_PLAN.md`, on the
  user's "yes start the email agent".
- **Relates to:** ADR 0054 (sending after approval, only to your own verified address), ADR 0016 (approvals
  bound to a payload hash), ADR 0012 (outbox and worker).

## Context

- SPIDY could already email an approved renewal pack to the person's own verified address (ADR 0054).
- Families also need to write to other people: a school about an absence, a landlord about a renewal, a typing centre
  about paperwork. SPIDY could only answer in chat text, which the person then had to tidy up.
- The plan rules stay:
  - SPIDY never sends to anyone else;
  - SPIDY does not read the inbox, which would need Google's restricted-scope review;
  - nothing happens without approval.

## Decision

1. **A new tool, `email_draft`, for a new "email" agent.**
   - The model writes the recipient in words (for example "the school"), the subject and the body.
   - It may add the recipient's address only if the user gave it.
   - Limits: recipient 80 characters, subject 150, body 3000. Card numbers are masked.
   - A malformed recipient address, an empty field or an over-long field is refused before any approval.
2. **It is a Level 2 proposal (one tap).**
   - The card shows the whole draft: recipient, subject and body.
   - It says plainly that SPIDY doesn't send it to them.
   - The approval is bound to the exact text by its payload hash, like every proposal.
3. **Approving keeps the draft under Done.**
   - From there the person can copy it, or open it in their own mail app.
   - The mail app opens with a `mailto:` link, with To, Subject and Body filled in.
   - The person sends it from their own account.
4. **With a verified address, approving also emails the draft to the person themselves.**
   - The address is named in the approved payload (`email_to`), as for the pack.
   - It is sent by the same worker job as the pack (`pack_delivery`, triggered by `email_draft.executed`), once.
     The `deliveries` key is `email:<action id>`.
   - The email says it is for the person to forward, and that SPIDY has not sent it to the recipient.
   - If the address was changed or removed after approval, it is skipped and the person is told.
   - Without a household the worker has no scope to send from, so no email is offered.
5. **The provider rules are those of ADR 0054** (`off`, `mock` or `smtp`). On `mock`, nothing leaves the server,
   and the feed says "Mock: draft not really sent".
6. **MCP is unchanged.** `email_draft` is not in the MCP allowlist.

## Not done

- **Sending to the recipient.** It would let SPIDY write to anyone, so it needs its own decision on consent,
  abuse limits and a sender identity. It is left out on purpose.
- **Reading the inbox.** Left out, as the plan says.
- **The Arabic wording.**
  - The approval summary, the card's labels and the Done card are in Arabic.
  - The body of the "draft emailed" feed notice stays in English, like the pack's.
  - A draft is written in the language the user asked in.

## Consequences

- A family can go from "write to the school that Adam is off on Thursday" to a ready email in one tap, and
  send it from their own account.
- An email provider sees the draft only when the person has added and verified their own address and approved
  that draft.
- Tests use a mock mailbox only (`tests/test_email_agent.py`, 7 tests). They check that the only address ever
  emailed is the person's own, never the recipient's.
