# SPIDY Personal: project audit

- **Date:** 10 Dec 2026.
- **Branch:** `phase-1-foundation` at `34613a1`. Nothing has been pushed.
- **Sources:**
  - the tracker `SPIDY Personal project tracker.xlsx`, last updated at `9bdd9ea`;
  - `git log`;
  - `TRACEABILITY.md`;
  - `docs/gap-reports/phase-1.md`;
  - a search of the code for each open item.

The aim is to say what is true now, with evidence, before any new work.

## 1. What the tracker misses

Six commits landed after the tracker's last update:

| Commit | What | ADR | Tracker effect |
|---|---|---|---|
| 61565fe | Slice 11: family tables and the `tenant_id` column | 0019 | W24: the rename is done; the schema move is not |
| 922ee82 | Slice 12: the separate sign-in role `spidy_personal_auth` | 0020 | W25: done in code; not on in Render |
| eb4d49e | Slice 13: the separate worker role `spidy_personal_worker` | 0021 | Not in the tracker; new row |
| a71f689 | Slice 14: household roles and memberships | 0022 | W32: part done |
| 6aa0443 | Slice 15: role permissions on household routes | 0023 | W32: part done |
| 34613a1 | Slice 16: household invitations at L4 | 0024 | W32: part done |
| 5978bc8, fbc8ffc, 5129245 | `runapp.txt`; two web console warnings fixed | — | Not in the tracker; new row |

## 2. Open items checked against the code

| Id | Tracker says | Code shows | Audited status |
|---|---|---|---|
| W24 | To do | `tenant_id` is in every family table (slice 11). All tables are still in `public`; no `core`, `ai` or `personal` schema | **To do** (half done) |
| W25 | To do | Role, grants, migration and tests in slice 12. Render does not use it yet: that is W44/W58 | **Completed** in code |
| W26 | To do | No budget cap; no cost log | To do |
| W27 | To do | `app/security/nonce_cache.py` has a Redis backend for passkey nonces (`nonce_cache_backend`). No Redis rate limits, idempotency cache or SSE fan-out | To do (part) |
| W28 | To do | The server honours `Idempotency-Key` (ADR 0011). The app sends none and still calls some non-household paths. No `RateLimit-*` headers | To do |
| W29 | To do | `fieldcrypt.KEY_VERSION = "local-v1"` is stored with each value, so a rotation is possible; there is no procedure or tool | To do |
| W30 | To do | No preferences route; the feed has no quiet hours | To do |
| W31 | To do | No member removal at L4; no account deletion | To do |
| W32 | To do | Roles, memberships, permissions and invitations done (slices 14 to 16). Missing: a household switcher in the app, a `roles.manage` route, telling the owner when an invitation is accepted | **To do** (most done) |
| W33 | To do | `conversation_messages` table exists; no list, read or delete routes | To do |
| W34 | To do | No embeddings. The local PostgreSQL cluster has no pgvector; Neon support is unverified | To do |
| W35 | To do | No skeletons, no offline banner; approvals use inline confirms | To do |
| W36 | To do | The reader eval covers some document types; Arabic and grounding evals do not exist | To do |
| W37, W38 | To do | Not started | To do |
| W39 to W41 | To do | Roadmap phases with 2027–28 targets | To do (future) |
| W42 to W60 | Pending | Each waits on the user or an outside account; nothing has changed | Pending (see the blockers file) |
| W61 to W65 | New | Not started | New |

## 3. Health of the build at `34613a1`

Each line was run on 10 Dec 2026 in this session's earlier work:
- **Backend:** `pytest -q` gives 171 passed and 12 skipped on SQLite. The PostgreSQL isolation suite (`SPIDY_REQUIRE_PG_TESTS=1`, local cluster) gives 12 passed.
- **Ruff:** clean.
- **App:** `npx tsc --noEmit` passes.
- **Web check of slice 16:** 11 of 11 steps, headless Chrome on a port-8002 scratch build.
- **TRACEABILITY:**
  - Done 15, In progress 189, Built 63, Not started 85, Deferred 38, N/A 235;
  - **Missing 0**.
- **Phone check:** not run since Phase 0 (W42). No UI row can be Done until it runs.

## 4. Risks found in the audit

1. **The tracker drifts.** Six slices landed without tracker rows. The updated workbook fixes this; from now on each slice updates it.
2. **Nothing is pushed** (W47). CI (ADR 0013) has never run on GitHub, and the only copy of the work is this machine.
3. **The Render deploy** needs `SPIDY_DATA_KEY` and the passkey settings (W44) before the next deploy, or the app will not start.
4. **The competition branch:** `phase-0-competition` must stay frozen for the 15 Dec 2026 submission (W43). Phase 1 work stays on `phase-1-foundation`.
5. **Voice cloning** (the new request) is biometric personal data under the UAE PDPL. It must not take real voices before the data gate (W59) and counsel review (W41). The plan in `docs/voice/` keeps it on synthetic voices.
