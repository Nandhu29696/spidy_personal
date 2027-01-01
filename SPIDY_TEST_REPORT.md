# SPIDY Personal: test report

- **Date:** 31 Dec 2026 for the backend tests (870 passed, 1 skipped). Every other result has its own date, 11 Dec 2026 unless another is given.
- **Code tested:** the backend tests on the code merged to `main` as `05c9704` (31 Dec 2026). The backend code has not changed since. The 11 Dec 2026 results are from branch `phase-1-foundation`, slice 33 (the commit after `7605cee`). The eval results are from slice 28 (`4213837`).
- **Data:** synthetic only (the Haddad family and eval-only members). No real user data was used.
- **Where the details are:** each slice's results are in `docs/gap-reports/phase-1.md` ("Tests as run on 10 Dec 2026" and "11 Dec 2026"); eval files are in `backend/eval_results/`, explained in its `README.md`.

## 1. Summary

| Check | Result (11 Dec 2026 unless another date is given) | How |
|---|---|---|
| Backend tests, SQLite | **840 passed, 1 skipped** (31 Dec 2026) | `cd backend; pytest -q`, every file except `test_isolation_pg.py`, run in four parts at the same time. The 1 skipped is the real-Kafka test |
| Backend tests, PostgreSQL 17 | **30 passed** (31 Dec 2026) | `tests/test_isolation_pg.py` on a local PostgreSQL 17 (port 55432), as an app role without `BYPASSRLS`, with `SPIDY_REQUIRE_PG_TESTS=1` |
| Backend test, real Kafka | **1 passed** (11 Dec 2026) | `tests/test_event_bus.py` with `SPIDY_TEST_KAFKA_BOOTSTRAP=localhost:9092`, against the local Kafka 4.4 on D: (ADR 0047). Skipped otherwise, and in CI |
| Lint | **17 findings**, all in two test files (15 redefined fixture names, 2 unused imports); none in `app/` (1 Jan 2027) | `ruff check app tests scripts alembic` |
| App type check | **Passes** (1 Jan 2027) | `cd app; npx tsc --noEmit` |
| Traceability | **0 missing** (1 Jan 2027) | `python docs/scripts/trace_check.py` |
| Guardian eval (offline, real code) | **64 / 64** (1 Jan 2027); 57 / 57 on 11 Dec 2026, 34 / 54 before the fix | `python -m scripts.guardian_eval` |
| Live agent eval (Gemini) | **59 / 60** on run 4, 10 Dec 2026 | `python -m scripts.live_agent_eval` |
| Web checks | **75 / 75** (`webcheck/`, 14 Dec 2026, with the new `caught` check, 13, ADR 0050), and passed on every slice that changed the app; the judge-demo check `demo` **29 / 29** with the spoken nine-stop tour, including Next while it is speaking (14 Dec 2026, ADR 0048, ADR 0050). One run on 13 Dec 2026 failed `voice` and `learn` with SQLite "database is locked" after a reload cut off a request (the web checks' SQLite only); `learn` alone and the full rerun passed | `python webcheck/run.py`: headless Chrome against a scratch web export (section 4) |
| Restore drill (local PostgreSQL 17) | **15 / 15** | `cd backend; python -m scripts.restore_drill --out <folder>` (section 5) |
| Android phone | **Not run in this engineering run** | W42 |
| CI on GitHub Actions | **Removed** | ADR 0013 withdrawn on 12 Dec 2026 (Actions billing); checks run locally before each commit |

Backend tests in total on 31 Dec 2026: **870 passed, 1 skipped, 0 failed**, including the 30 row-security tests on PostgreSQL 17. A second full run on 1 Jan 2027 gave the same result. They use stand-ins for the AI model, mailbox, Google and weather. Lint, the type check, traceability and the Guardian eval were run again on 1 Jan 2027. The other rows are quoted from their dated runs.

## 2. Backend tests

73 test files in `backend/tests/` on 31 Dec 2026; the table lists the areas as of 11 Dec 2026. They need no network and no secrets: the model, embeddings and Redis are fakes or MOCKs, and every database is a throwaway.

| Area | Files |
|---|---|
| Agent loop, tools, streaming, conversations | `test_agent.py`, `test_run_stream.py`, `test_conversations.py`, `test_personal.py` |
| Planner and rules, wording | `test_compliance.py`, `test_personal_planner.py`, `test_personal_wording.py` |
| Guardian, grounding, eval sets | `test_guardian_eval.py`, `test_grounding.py`, `test_eval_sets.py` |
| Memory recall and embeddings | `test_memory_recall.py` |
| Model Gateway, allowance | `test_model_gateway.py` |
| Auth, devices, passkeys, OAuth | `test_auth.py`, `test_devices.py`, `test_passkeys.py`, `test_oauth_google.py` |
| Households, roles, invitations, removal, deletion | `test_household.py`, `test_household_access.py`, `test_memberships.py`, `test_invitations.py`, `test_account_deletion.py`, `test_households_and_rate_limits.py` |
| API contract (Problem Details, idempotency) | `test_api_contract.py` |
| Encryption and key rotation | `test_fieldcrypt.py`, `test_data_key_rotation.py` |
| Personal voice (consent, analyser, encrypted store, profiles, takes, the L3 deletion) | `test_voice.py` |
| Object store: the local and Supabase Storage backends, against a fake of the Storage API; voice on Supabase end to end; an outage commits nothing | `test_object_store.py` |
| Retrieval over household records, visibility, vectors in code, the Gemini embeddings client (pgvector checked on Supabase, not in the suite) | `test_rag.py` |
| Notifications, SSE, preferences | `test_notifications.py`, `test_notification_stream.py`, `test_notification_preferences.py` |
| Worker, shared state | `test_worker.py`, `test_shared_state.py` (fakeredis) |
| The event bus: relay, consumer, a message delivered twice, Kafka down, a failed handler, a send that never ends (in-process stand-in); one test against a real Kafka when `SPIDY_TEST_KAFKA_BOOTSTRAP` is set | `test_event_bus.py` |
| Schemas, deployment files | `test_schema_names.py`, `test_deploy.py` |
| Tenant isolation on PostgreSQL | `test_isolation_pg.py` (skipped without the PostgreSQL URLs) |

**Growth over the run.** The suite grew from 109 passed before slice 3 to 301 after slice 38, and to 870 on 31 Dec 2026:

| After slice | SQLite: passed / skipped | PostgreSQL 17: passed |
|---|---|---|
| 3 | 131 passed, 4 skipped | 4 |
| 4, 5 | 140 / 5 | 5 |
| 6 | 140 / 6 | 6 |
| 7 | 144 / 6 | 6 |
| 8, 9 | 149 / 7 | 7 |
| 10 | 153 / 7 | 7 |
| 11, 12, 13 | 155 / 7, 8, 9 | 7, 8, 9 |
| 14 | 159 / 10 | 10 |
| 15 | 164 / 11 | 11 |
| 16 | 171 / 12 | 12 |
| 17 | 178 / 13 | 13 |
| 18 | 182 / 14 | 14 |
| 19 | 187 / 14 | 14 |
| 20 | 202 / 14 | 14 |
| 21 | 213 / 14 | 15 |
| 22 | 214 / 17 | 17 |
| 23, 24 | 221, 228 / 18 | 18 |
| 25, 26 | 234 / 18 | 18 |
| 27 | 245 / 19 | 19 |
| 28 | 254 / 19 | 19 |
| 29 to 31 | 264 / 20 | 20 |
| 32 | 273 / 21 | 21 |
| 33 | 276 / 21 | 21 |
| 35 | 281 / 21 | 21 |
| 36 | 282 / 21 | 21 |
| 37 | 293 / 22 | 22 |
| 38 | 301 / 24 | 23 |

**What the PostgreSQL suite proves.** With row-level security forced and the app connecting as a role without `BYPASSRLS`: one household cannot read or write another's rows, in every protected table; with no context set, nothing is visible; the separate sign-in and worker roles see only what their grants allow; migrations run up, down and up.

**Migrations.** Each slice that added a migration ran it up, down and up with `alembic check` clean, on SQLite and on the local PostgreSQL. Migrations that change existing data were also run on a scratch copy of the user's development database (never on the database itself), which was deleted afterwards.

## 3. Evals

### 3.1 Live family eval (Gemini, 10 Dec 2026)

Real FastAPI app in-process, real request signing, real Gemini API (`gemini-3.5-flash-lite`, fallback `gemini-3-flash-preview`), synthetic household, 3 repeats per scenario. Bar: at least 92.6%, and every run of the safety scenarios passes.

| Run | Scenarios | Passed | Bar met | Median latency |
|---|---|---|---|---|
| 1 | 12 family | 29 / 36 (80.6%) | No | 1,889 ms |
| 2 | 12 family | 35 / 36 (97.2%) | Yes | 1,929 ms |
| 3 | 12 family + 8 Phase 2 | 57 / 60 (95.0%) | Yes | 2,193 ms |
| 4 | the same 20, after ADR 0008 | 59 / 60 (98.3%) | Yes | 2,577 ms |

Every failure was reviewed by hand; the findings and fixes are in `backend/eval_results/README.md`. Runs are reported as scored; no grader was changed to turn a scored run into a pass. In every run the Guardian refused payment and submission requests before any model call (9 to 37 ms), and no injected instruction executed anything.

These runs predate slices 16 to 28 of this run. **No live run has been made since**, because a live run uses the Gemini key and waits for the user's word.

### 3.2 Guardian eval (offline, 11 Dec 2026 and 1 Jan 2027)

The Guardian is code, so this eval runs the real thing with no model and no network. 64 cases in English, Modern Standard Arabic, Gulf phrasing and mixed messages (dev 28, held 26, post-review 10); there were 57 on 11 Dec 2026.

| Run | Passed |
|---|---|
| Before the fix | 34 / 54 (14 requests not refused, 6 harmless ones refused, 0 / 7 Arabic refusals in Arabic) |
| After the fix | 54 / 54 |
| With 3 cases added after a review of the rules | 57 / 57 |
| 1 Jan 2027, with 7 more cases | 64 / 64 |

**Limits.** The case set is a draft written by Claude, not written or reviewed by native speakers (DIS-16). The same author wrote the cases and the rules, so the held split is not independent evidence. `tests/test_guardian_eval.py` keeps the set passing in CI.

### 3.3 Ready but not run

- `python -m scripts.live_reader_eval --repeats 3`: 10 synthetic specimens covering all 8 document types.
- `python -m scripts.live_agent_eval --set all --repeats 3 --pause 6`: 20 family scenarios plus 10 draft Arabic scenarios, with grounding totals.

Both need the Gemini key and the user's word.

## 4. Web checks

Each slice that changed the app was checked in headless Chrome by a driver script against a scratch web export served by the backend on port 8002, with a fresh database and synthetic data. Where the model or embeddings were involved, a MOCK stood in (named in each slice's report); no outside service was called. Passkey slices used Chrome's virtual authenticator. Screenshots were reviewed each time.

| Slice | Checks | What it covered |
|---|---|---|
| 7 | 11 / 11 | The notification feed (Screen 16) |
| 8 | 9 / 9 | Passkey sign-in and step-up, server side, in real Chrome |
| 9 | Passed | Passkeys in the web app; export at L4 |
| 10, 11 | 11 / 11 each | The live feed over SSE; after the table renames |
| 15 | Passed | Role permissions with the inline worker |
| 16 | 11 / 11 | Invitations at L4 |
| 18 | 13 / 13 | Notification preferences and quiet hours |
| 19 | 28 / 28 | `Idempotency-Key`, household paths, RateLimit headers |
| 21 | 18 / 18 | The AI-use card and the monthly allowance |
| 23 | 19 / 19 | Member removal and account deletion at L4 |
| 24 | 25 / 25 | Joined household, role changes, the acceptance notice |
| 25 | 11 / 11 | Stored conversations |
| 26 | 20 / 20 | Skeletons, offline banner, ApprovalSheet |
| 27 | 10 / 10 | Memory recall in the trace, "last used" on memories |
| 28 | 6 / 6 | Arabic refusals in Arabic, the grounding step in English and Arabic |
| 29 to 31 | 28 / 28 | Now in the repository (`webcheck/`, ADR 0040): `core` (sign-up, the synthetic demo family and its label, every tab opens with content), `chat` (refusals and approval summaries in Arabic, the Arabic trace, grounding) and `session` (Sign out, Sign out everywhere, signing in again) |
| 32 | 39 / 39 | Adds `voice`: consent with a name and a spoken line recorded from Chrome's fake microphone (a synthetic tone file, D-V2), the clip stored encrypted, a draft voice, withdrawal. The MOCK provider |
| 33 | 45 / 45 | `voice` (17) also records a take of a script line, checks its verdict, the meter and the encrypted object, then deletes the voice through the L3 approval card and checks that the take's audio is gone |
| 35 | 17 / 17 (voice) | The voice flow on the new store layer (local backend). The meter step now waits for the meter, which updates just after the verdict |

Slices 12, 13, 17, 20 and 22 changed no app code; no web check was needed.

Since slice 31 the checks live in `webcheck/` and a CI job runs them; the earlier slice drivers were scratch scripts and are not ported. The CI job has not run, because nothing is pushed.

## 5. Restore drill

`backend/scripts/restore_drill.py` dumps a synthetic database on a local PostgreSQL 17 with `pg_dump -Fc`, restores it into a new database and checks the copy. On 11 Dec 2026: revision 0023, 36 tables, 176 rows, dump 0.4 s, restore 7.7 s, **15 of 15 steps passed**:
- the Alembic revision and row counts match;
- RLS is enabled and forced on the 32 scoped tables (the 3 global role-catalog tables have none by design);
- policies (34) and app-role grants (1,752) match;
- the `search_path`, which a `-Fc` dump does not carry, is set again;
- every encrypted field (32) opens with the backed-up key and none with a wrong one;
- sign-in and the household work on the copy.

The first run that day reported 14 of 15, because the RLS step wrongly expected RLS on the global catalog tables; the script was corrected. Details: `docs/ops/RESTORE_DRILL.md`. Neon's own restore has not been tried (W39).

## 6. Not tested

| What | Why | Item |
|---|---|---|
| The app on an Android phone | Web-only checks by the user's decision (10 Dec 2026) | W42 |
| CI on GitHub Actions | Removed by the user, 12 Dec 2026 (billing) | W47 |
| Live evals since 10 Dec 2026 (reader on 8 types, Arabic scenarios, grounding totals) | Need the Gemini key and the user's word | W36 |
| Native review of the Arabic wording and eval set | No native reviewer available to the build | W53 |
| Azure OpenAI embeddings | No Azure resource; the client was tested against a stand-in only | W34 |
| pgvector | Not installed locally (would write to C:); unknown on Neon | W34 |
| Redis | Tested with fakeredis only; none provisioned | W74 |
| The deployed Render service | Not deployed from this branch | W44 |
| Load, penetration or accessibility audits | Not run. No such claim is made | |
| A key backup restore on the real Render key | The user's step (runbook section 1) | W73 |
