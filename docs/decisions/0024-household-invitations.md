# 0024. Household invitations

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice". ADR 0023 named the invitation flow as the next slice.
- **Phase:** 1 (§5.13.1 PM-13 "Grant another account access to household data", L4; §14.10 `POST /households/{hid}/invitations`, `POST /invitations/{token}/accept`; §10.7 roles; §21.3 Family plan accounts)

## Context

ADR 0022 and ADR 0023 made adult and viewer memberships work on the household routes. Nothing could create one except an operator.

The blueprint sets the rules for creating one:
- **Inviting is L4** (§5.13.1 row 13, §14.10, Appendix A.2 (b)). It exposes official-document data, so the owner approves it on a signed device and passes a biometric or passkey step-up.
- **It is UI only.** The model and MCP never see the tool (§20.9: `household_invite` L4, UI only).
- **The Family plan allows the sponsor plus 3 invited accounts** (§21.3). This is an Assumption; billing ships in Phase 3.
- **`memberships`** has the statuses `invited`, `active` and `removed`, and its `user_id` is required.

An invitation goes to someone whose account may not exist yet, so it cannot be a `memberships` row.

## Decision

1. **A new table, `invitations` (migration `0015`).**
   - **Columns:** `tenant_id`, `role_id`, an optional `member_id` (the person record the invitee will be), `status` (`pending`, `accepted` or `revoked`), `invited_by`, `expires_at`, `accepted_by`, `accepted_at`, `revoked_at` and `created_at`.
   - **Expiry:** expiry is `expires_at`, not a status. The list shows `expired` for a lapsed pending invitation.
   - **RLS:** forced. Reads and writes need the household in scope.
   - **The `invited` membership status stays unused.** An accepted invitation creates an `active` membership.

2. **Only an owner-approved L4 action creates an invitation.**
   - `POST /households/{hid}/invitations` takes `{role: adult | viewer, member_id?}` and needs `household.invite`, which only the owner holds. It checks the offer at once, so a refusal comes back precise rather than as a proposal that cannot run. Then it creates the `household_invite` proposal at **risk level 4**.
   - The owner approves it through `POST /actions/{id}/authorize`, with the device signature and a passkey step-up bound to the action (ADR 0016). Without the step-up the answer is 403 `step_up_required`.
   - The tool runs the checks again on approval, because things can change in between. Only then does it add the row.
   - The approval text says who gets in and what they will see. An adult linked to Lina sees Lina's documents, plus the shared tasks, lists, calendar and spending.

3. **The link holds no stored secret.**
   - **The token** is the invitation id and the household id, sealed with a 128-bit HMAC-SHA-256. Its key is derived from `SPIDY_JWT_SECRET` with a domain label (`spidy-invitation-key/v1`).
   - **Nothing is stored that a database read could turn into a working link.** The owner can show and copy the link again while the invitation is open (`GET /households/{hid}/invitations`, which carries `token` only while it is open).
   - **The token never enters the action's result or the trace.** Those hold the invitation id, role and expiry.
   - **Rotating the JWT secret** invalidates every open link, as well as every session. That is acceptable for a link that lasts 7 days.

4. **The token is what admits a non-member, and only for this.**
   - `GET /invitations/{token}` (a preview) and `POST /invitations/{token}/accept` (device-signed) run for any signed-in account.
   - After the HMAC checks out, the household in the token goes into RLS scope for that request. The routes read the invitation, the household name and the linked person, and on accept they write the membership.
   - The scope then returns to the user's own household.
   - A token that fails the check gets 404 `invitation_not_found`, with nothing put in scope.
   - A used, cancelled or expired invitation gets 410 `invitation_closed`.

5. **The limits:**
   - **Roles:** `adult` or `viewer` only; `owner` and `platform_admin` get 422.
   - **Lifetime:** 7 days, and one use. Accepting claims the row with a conditional update, so of two concurrent accepts only one succeeds.
   - **One account per person record.** A person record that already has an active membership, or an open invitation, is refused: 409 `member_has_account` or `member_already_invited`. This is checked again on accept.
   - **At most 3 invited accounts per household** (`MAX_INVITED`), counting active non-owner memberships plus open invitations: 409 `household_full`. Plans are not enforced until billing exists (Phase 3), so every household gets the Family-plan limit for now.
   - **Already a member:** an account that already has an active membership in the household gets 409 `already_member`. That includes the owner.
   - **A removed member can be invited back.** Their old row becomes active again, with the new role.

6. **Cancelling is immediate.**
   - `DELETE /households/{hid}/invitations/{id}` needs `household.invite` and a device signature.
   - It is not L4, because it only takes access away.
   - Only an open invitation can be cancelled; otherwise the answer is 409 `invitation_closed`.

7. **SPIDY never sends the link.** The owner copies it and sends it themselves. This is consistent with "SPIDY never pays, submits or sends on its own".

8. **The app (More tab):**
   - **The owner's card, "Who can open this household":**
     - choose the role, and optionally the person, then invite;
     - approve with the passkey in Approvals;
     - copy or cancel each open link.
   - **Every account's card, "Join a household":**
     - paste a link or code to see the household, the role and the person;
     - confirm to join.
   - **A web link (`/?invite=<token>`)** opens the app on the More tab with the code filled in and checked.

## Consequences

- **An owner can now let a second adult, or a viewer, into the household without an operator.** The adult or viewer limits of ADR 0023 apply from the first request.
- **The household-wide routes still use the account's own household** (overview, agent, export; `first_household` in ADR 0022). An adult who joins can use the household's paths through the API, but the app does not yet open a household the account does not own. It says so after joining.
- **Still open:**
  - opening a joined household in the app (a household switcher);
  - member removal at L4;
  - notifying the owner when an invitation is accepted;
  - plan limits once billing exists;
  - the Android passkey step-up (native passkeys or the Keystore key; as for export, ADR 0017);
  - the agent's tools for non-owners;
  - the move into the `core` schema.
- **The token sits in the URL path**, as §14.10 names it. Request logs that record paths will hold it. It works once, for 7 days, and only for a signed-in account that then confirms, so a logged token is worth no more than the link itself. Hosted logs should still not be shared.

## Verification (10 Dec 2026, synthetic data)

- **`tests/test_invitations.py`** (SQLite, 5 tests):
  - **The token:** it round-trips; a flipped byte, or another household's id under this seal, fails.
  - **The full flow:**
    - the proposal is L4 and names Lina, and nothing exists before approval;
    - approval without the step-up gets 403, and with it the invitation is listed;
    - a new account previews and joins;
    - the adult sees only Lina's documents, and gets 403 on members and invitations;
    - the link is then closed (410) and shown as accepted without a token;
    - Lina cannot be invited again (409).
  - **Refusals:**
    - owner and platform_admin roles get 422;
    - the owner's own person record gets 409;
    - another household's person gets 404;
    - another owner listing the invitations gets 404;
    - the owner accepting gets 409;
    - tampered and nonsense tokens get 404;
    - cancel works, then accept gets 410, and a second cancel gets 409;
    - an expired link gets 410 and is listed as `expired`;
    - a second open invitation for Lina gets 409;
    - the fourth seat gets 409 `household_full`.
  - **A removed member comes back** as a viewer, and their own household is unchanged.
  - **A person record cannot be taken twice**, even by two invitations made before either was accepted.
- **`tests/test_isolation_pg.py::test_invitations_under_rls`** (PostgreSQL 17, as the app role):
  - the invitation is visible only in its household's scope;
  - another household cannot insert one there (RLS);
  - a seal moved onto another household's id gets 404;
  - preview and accept work, and the adult's limits hold;
  - the membership is `active` `adult`, and the invitation is `accepted`.
