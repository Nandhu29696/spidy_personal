# 0033. Opening a joined household, changing roles at L4, and telling the owner

- **Status:** Accepted (Phase 2, 11 Dec 2026). This completes tracker item W32, the second of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. It covers:
  - W70, the household switcher;
  - `roles.manage`;
  - W71, telling the owner when an invitation is accepted.
- **Phase:** 2. Blueprint references:
  - §5.13.1 row 13 (PM-13): "Invite a second adult; change roles or approval policy", L4;
  - §10.7: the roles and what each can do;
  - §14.10: households, members and invitations;
  - §16.9: in-app notifications.

## Context

Slices 14 to 16 built roles, memberships, permissions and invitations (ADRs 0022 to 0024). Three gaps were left:
- An invited account could join a household, but the app only ever opened the account's own household. Joining said "Opening a shared household in this app comes in a later step".
- The owner had no way to change an invited account's role or end its access short of deleting the person record (ADR 0032).
- The owner was not told when an invitation was accepted.

## Decision

### 1. The app opens one household at a time, with that role's permissions (W70)

**The server:**
- `GET /households` now returns each household's `permissions`, read from `role_permissions`. They are the same codes the routes check with `need()` (ADR 0023), so the app hides what the server would refuse.

**The app's choice of household:**
- It opens the household the user opened last (kept on the device), else the account's own, else the first one it joined.
- **Your households** on More lists every household with its role. **Open** switches and starts the signed-in screens again in that household.
- After joining, the app offers **Open "…"** at once.
- Signing out forgets the choice.

**What each role sees** follows §10.7:

| Role | Tabs | Not shown |
|---|---|---|
| Adult | Home, Documents, Plan, Money, More | Chat; on Home the brief, assistant, scan and family wallet |
| Viewer | Home, Plan (assigned tasks and the shopping list), More | Adding tasks; Bills and Calendar |

- Owner-only routes (overview, briefing, agent, scans, usage) need `household.all_records`, so the client does not call them in a shared household.
- Home there says which household and role, and keeps the approvals and the coming week where the role can read the calendar.
- In Documents an adult sees the records of the person they are linked to, read-only. Correcting and deleting need `documents.manage`.
- Plan hides add forms and delete controls the role cannot use. More hides members, invitations, access, forget-all and AI use.

**Approvals with no household of one's own:** an account that owns no household now loads its approvals from `GET /compliance/actions`, which lists the account's own proposals. Before this, an invited adult could not see the approval for deleting their own account or exporting their data. The Settings and Passkeys cards now show with no household too.

### 2. The owner changes a role or ends access, at L4 (`roles.manage`)

**Routes:**
- `GET /households/{hid}/memberships` lists the accounts that can open the household. It needs `roles.manage`, which only the owner role holds.
- `PATCH /households/{hid}/memberships/{id}` with `{"role": "adult" | "viewer"}` proposes a role change. `DELETE` on the same path proposes ending the account's access.
- Both create the app-only `household_access` action at L4: a device-signed approval plus a passkey step-up. It is the same level as the invitation that let the account in, because both decide who sees official-document data.

**What it refuses:**
- the owner's own membership: 409 `cannot_change_owner`;
- the role it already has: 409 `role_unchanged`;
- an unknown or inactive membership: 404;
- any role other than adult or viewer: 422.

**On approval:**
- The checks run again, then the membership's role changes, or its status becomes `removed`.
- Ending access keeps the person record and its documents. Removing the person is `member_remove` (ADR 0032).
- The owner can invite the account again later; accepting reactivates the membership (ADR 0024).

**In the app:** a **Who has access** card on More, with **Make viewer** or **Make adult**, and **End access**.

### 3. The owner is told when an invitation is accepted (W71)

1. Accepting writes an `invitation.accepted` event to the outbox in the same transaction (ADR 0012).
2. The worker turns the event into an `invitation_notice` job in the household's scope.
3. The job writes one in-app notification for the owner for each invitation accepted in the last 7 days that has not been announced yet. One job covers them all, so coalesced jobs lose nothing.

**The dedupe key** `invite:{invitation}:{role}:{member}` makes each notice once only. It is also the structured `subject` that the app words in English or Arabic: "Lina Haddad joined the household as an adult."

**Worker grants (PostgreSQL):** the worker needs to read invitations, so migration 0020 adds `SELECT ON invitations` to the separate worker role's grants (ADR 0021).

## Deviations and limits

- **No route in the blueprint for role changes.** §14.10 lists none; §5.13.1 puts "change roles" at L4. The routes follow the invitations' shape and are recorded here.
- **Proposals made before a role change are not cancelled.** Pending actions belong to the account, not the household. Each household tool checks the caller's access again when it runs, so a proposal the new role cannot make fails at approval.
- **Push is not built (W51).** The acceptance notice is in-app only, so a feed that is open sees it at the worker's next poll (every 30 seconds by default).
- **The More screen waits for the first household lookup** before choosing its layout. Without this, a link opened from an invitation could remount the join card while the user confirmed, and lose the result (found in the web check).

## Consequences

- **Migration 0020** (PostgreSQL only): the worker role's grant function also grants `SELECT ON invitations`. It was tested up, down and up on PostgreSQL and on a copy of the dev database.
- **Tests:**
  - `backend/tests/test_household_access.py`, 6 tests:
    - the permissions in `GET /households` for owner, adult and viewer match what the routes allow;
    - the owner lists who has access, and an adult may not;
    - a role change at L4: needs the step-up, takes effect on approval, and the routes follow;
    - ending access keeps the person, and the account can be invited again;
    - the refusals;
    - the owner's notice: once per invitation, worded and linked to the member; the joiner gets none.
  - `backend/tests/test_isolation_pg.py::test_invitations_under_rls` now also runs the notice as the separate worker role, and a role change as the app role, under forced RLS.
  - Web check, 11 Dec 2026, Chrome's virtual authenticator, synthetic data: 25/25. It covered joining and opening the shared household, the adult's and the viewer's screens (also in Arabic), the switcher, the owner's notice, the L4 role change and ending access.
