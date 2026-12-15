# 0007. Phase 2 starts before Phase 1, on synthetic data only

- **Status:** Accepted (Phase 2, 10 Dec 2026). The user decided this on 10 Dec 2026: "for now check on web only, start phase 2".
- **Phase:** 2

## Context

The blueprint orders the phases D, 0, 1, 2, 3 (§24). Phase 1 (Foundation) is the gate for real family data. It requires:

- hosting in Azure UAE North;
- `tenant_id` on every household table, with PostgreSQL Row-Level Security;
- field-level envelope encryption for document numbers, names, reminders and approval payloads;
- audit, jobs and the consent tables in their final schemas.

None of this exists yet. The build runs on Render and Neon (ADR 0005, Proposed), with plaintext columns marked `KNOWN GAP` in the models. The user asked to start Phase 2 (Personal MVP) now and to check it on the web only, because the phone check is deferred.

## Decision

1. **Phase 2 features are built before Phase 1**, in the blueprint's Phase 2 order: P1 chat and step streaming; P4 document vault and P2 memory; P3 tasks, lists and calendar; P6 family and P5 finance; Arabic.
2. **Synthetic data only.** Every household is the synthetic demo household or a test household. Every screen with data keeps the "Synthetic demo data" banner. Nothing invites a real family to enter real records.
3. **No closed beta** and no real users until the Phase 1 gate is met. The Phase 2 beta exit criterion stays open.
4. **Every new table is household-scoped from day one.** It carries a `household_id` foreign key to the household (today the `companies` table, renamed in Phase 1, DIS-01). All routes resolve the household from the signed-in owner, under `/api/v1/households/{household_id}/...` (ADR 0006). So Phase 1 adds `tenant_id` and RLS by migration, not by redesign.
5. **New plaintext columns carry the same `KNOWN GAP` note** as the Phase 0 tables. Phase 1 encrypts them.
6. **Checks run on the web build** (Expo web export served by the backend, driven by headless Chrome). The phone check over USB is recorded as not done.
7. **L2 is implemented as a PendingAction with level 2.** This is the one-tap confirm in an authenticated, device-signed session (§10). It reuses the L3 machinery: payload hash, TTL, run once and device-signed authorize. The app shows L2 cards as a light confirm, not as a full approval sheet.
8. **App-only tools** (`exposed_to_model = False`) run only after an approved PendingAction that the app created. The model and MCP clients never see them. Deleting a document and forgetting all memories are app-only (N7).
9. **L4 step-up is not built.** Data export is gated at L3 until biometric or passkey step-up lands. The gap report records this; nothing claims L4.

## Consequences

- Phase 2 can be shown end to end on the web with synthetic data, before the competition deadline.
- Phase 1 must migrate these tables too: `tenant_id`, RLS policies and encryption of the plaintext columns.
- Features that need outside accounts stay blocked and are reported as blocked:
  - Azure OpenAI whisper speech-to-text;
  - Google and Microsoft calendar OAuth (app registration and Google verification);
  - push notifications (FCM);
  - Blob storage for scans.
