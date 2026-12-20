# 0057. Keep the plan after a proposal, several approvals per turn, atomic claim, read-back check

- **Status:** Accepted (20 Dec 2026), on the user's instruction "yes start P0 items 1, 2 and 3" from
  `docs/programme/COMPETITION_AUDIT.md`.
- **Relates to:**
  - ADR 0016 (approvals bound to a payload hash);
  - ADR 0056 (live voice, which already continued after a proposal);
  - the "Competition perfection and production readiness" brief, sections 4.1–4.4.

## Context

The audit found three gaps in how SPIDY finishes a task:

1. **The turn stopped at the first proposal.** Once the model asked for an action that needs approval, SPIDY
   ended the turn with that action's summary alone. The plan the model was building was lost, and for "review the
   family's renewals" only one person's pack could ever be proposed.
2. **Two approvals sent at the same moment could both run the action.** The status check and the claim were
   separate steps. Each approval carries its own signature and nonce, so replay protection did not stop this.
3. **"Done" meant only that the tool said ok.** Nothing read back what was saved.

## Decision

1. **The turn carries on after a proposal.** The proposal is saved and committed, and the model is told
   `waiting_for_approval` with the summary and "nothing has happened yet". It can keep reading records, propose
   for other family members and finish its plan. Live voice already worked this way.
   - At most **5 approvals per turn**; further ones are refused to the model with `too_many_approvals`.
   - The same payload twice is one approval (the existing de-duplication by payload hash).
   - **The reply ends with a list written by code, not the model**, of exactly what is waiting for approval,
     in English or Arabic, headed "nothing has been done yet". So the list is always complete, and the model is
     told not to repeat it or call anything done.
   - If the model fails or runs out of rounds after proposing, the reply is that list, not "please rephrase":
     the approvals stand.
   - The API returns `pending_actions` (all of them). `pending_action` stays as the first, for older clients.
     The app waits on and opens every one.
2. **The claim is one conditional update.** `UPDATE pending_actions SET status='executing' WHERE id=… AND
   status='pending'`; if no row changed, the approval gets 409 `already_executed`. A PostgreSQL test sends two
   approvals at once and checks one runs, one gets 409, and one task exists.
3. **Approved actions are read back** (`app/actions/verify.py`) before the result is reported:
   - **prepare_renewal_pack:** each reported reminder must exist for this user, be active, and have the approved
     title and date.
   - **task_create:** the task must exist, not be deleted, and have the approved title and family member.
   - Any other action is recorded as **not checked**, never as checked.
   - The outcome (`verified`, `unverified` or `not_checked`) is a guardian step in the activity trace and is
     stored in the action's result. When it is `unverified`, SPIDY says it couldn't confirm everything was saved
     and asks the user to check Plan, instead of "done".

## Consequences

- A request about the whole family can end with several approvals and the plan in one reply.
- Each turn after a proposal costs one more model call (the model finishes its answer).
- Read-back covers the two actions the demo uses. Others say "not checked" until a check is written for them.
- The model's plan text is still the model's; the waiting list, the claim and the read-back are code.
