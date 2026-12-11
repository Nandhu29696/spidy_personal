# SPIDY Personal: execution state

This is the running state of the engineering run. It is updated after each slice, so that work can resume after a break.

## Now

| | |
|---|---|
| Date | 11 Dec 2026 |
| Branch | `phase-1-foundation`, through slice 38. Nothing is pushed |
| Stage | Engineering execution: Priority 1, 2 and 3 done where they need no outside step; final documents updated for slices 29 to 31 |
| Next slice | None planned. The user's platform requests (slices 34 to 38) are done; what is left is in `SPIDY_BLOCKERS_AND_PENDING_ITEMS.md` and waits on an outside step or the user's word |
| Waiting on you | Back up the Render `SPIDY_DATA_KEY` (runbook section 1); the items in `SPIDY_BLOCKERS_AND_PENDING_ITEMS.md` |

## Done in this run

| Step | Result |
|---|---|
| Audit | `docs/programme/SPIDY_PROJECT_AUDIT.md` |
| Plan | `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md` |
| Blockers | `docs/programme/SPIDY_BLOCKERS_AND_PENDING_ITEMS.md` |
| Voice planning | `docs/voice/`: the architecture, API specification, database design, roadmap and testing strategy |
| Tracker | `SPIDY_PERSONAL_PROJECT_TRACKER_UPDATED.xlsx` in the repo root. Untracked, like the original; the original is unchanged |
| Voice decisions | D-V1, D-V2 and D-V3 approved by the user on 10 Dec 2026 (ADR 0025) |

## Final documents (written 11 Dec 2026, commit 2e07947; updated for slices 29 to 31 in 47ff056)

Written after the slices they describe were built, from the ADRs, the slice log, the gap report and test runs repeated on 11 Dec 2026, all in the repo root:
- `SPIDY_ARCHITECTURE.md`: the architecture as built, with a built, partly built and not built table
- `TECHNICAL_DECISIONS.md`: the index of ADRs 0001 to 0037 and the DIS deviations
- `SPIDY_TEST_REPORT.md`: tests (254 passed, 19 skipped; PostgreSQL 19 passed), evals, web checks, and what was not tested
- `SPIDY_DEPLOYMENT_GUIDE.md`: Render and Neon, settings, migrations to 0022, roles, the data key, scaling
- `SPIDY_RELEASE_NOTES.md`: the engineering build of 11 Dec 2026, not released

## Slice log

| Slice | Item | Commit | Tests | Web check | Notes |
|---|---|---|---|---|---|
| 16 | W32 (part): invitations | 34613a1 | 171 passed / 12 skipped; PostgreSQL 12 passed | 11/11 | Last slice before this run |
| 17 | W29: `SPIDY_DATA_KEY` backup and rotation (ADR 0026) | 39e9d6d | 178 passed / 13 skipped; PostgreSQL 13 passed | Not needed (no UI) | The command-line smoke run was on a scratch copy of the dev database |
| 18 | W30: notification preferences and quiet hours (ADR 0027) | 38bb237 | 182 passed / 14 skipped; PostgreSQL 14 passed | 13/13 | The choices take effect for delivery when push (W51) lands |
| 19 | W28: the app sends `Idempotency-Key` and uses the household paths; RateLimit headers and the per-device write limit (ADR 0028) | 323a5f6 | 187 passed / 14 skipped; PostgreSQL 14 passed | 28/28 | The web check used a mock model. The counters are per process until W27 |
| 20 | W27: shared state in Redis: nonces, rate limits, the live-feed signal; `/readyz` (ADR 0029) | 3202fd6 | 202 passed / 14 skipped; PostgreSQL 14 passed | Not needed (no app change) | Tested with fakeredis; Render stays on memory with one instance |
| 21 | W26: Model Gateway metering, cost logging and a monthly AI allowance; AI-use card on More (ADR 0030) | edf6d6d | 213 passed / 14 skipped; PostgreSQL 15 passed | 18/18 | Mock model with synthetic usage. Prices are the blueprint's list prices (Assumptions). The Haiku fallback is W45 |
| 22 | W24: tables in the `core`, `ai` and `personal` schemas through `search_path` (ADR 0031) | 4d3cd0e | 214 passed / 17 skipped; PostgreSQL 17 passed | Not needed (no app change) | Engine and product Alembic branches wait for `spidy_engine` |
| 23 | W31: removing a member and deleting an account, both at L4; 30-day purge (ADR 0032) | f3a9f26 | 221 passed / 18 skipped; PostgreSQL 18 passed | 19/19 | SQLite now enforces foreign keys. Deviation DIS-13: members are deleted at once; restore is operator-only |
| 24 | W32 rest: open a joined household (W70), role changes at L4, the owner told when an invitation is accepted (W71) (ADR 0033) | 7338855 | 228 passed / 18 skipped; PostgreSQL 18 passed | 25/25 | Approvals now load with no household of one's own; More waits for the household lookup |
| 25 | W33: stored conversations: chat threads, memory per chat, list, open and delete (ADR 0034) | a594c5f | 234 passed / 18 skipped; PostgreSQL 18 passed | 11/11 | Mock model. Deviation DIS-14: deleting a chat has no undo. Chat titles are masked like the turns |
| 26 | W35: skeletons, the offline banner and the full-screen ApprovalSheet (ADR 0035) | b69c319 | No backend change: 234 passed / 18 skipped; PostgreSQL 18 passed | 20/20 | App only. Offline copy differs from the spec (no device cache); inline approval cards stay on Home and Chat |
| 27 | W34, partly: memory recall by keywords and vectors, stored embeddings (ADR 0036) | f35519e | 245 passed / 19 skipped; PostgreSQL 19 passed | 10/10 | MOCK chat model and MOCK embeddings. DIS-15: vectors as JSON, ranked in code, no pgvector. The Azure client has not run against Azure. Chat list times now UAE time |
| 28 | W36, partly: the Guardian in Arabic and its eval, a grounding check, Arabic scenarios, the reader eval on all 8 types (ADR 0037) | 4213837 | 254 passed / 19 skipped; PostgreSQL 19 passed | 6/6 | Guardian eval 34/54 before, 57/57 after (offline, real code). DIS-16: the Arabic sets are a draft by Claude. DIS-17: grounding measures, does not block. Live runs not made |
| 29 | W63: sign-out ends sessions and open streams; Sign out everywhere (ADR 0038, migration 0023) | 2aab805 | 264 passed / 20 skipped; PostgreSQL 20 passed | session 9/9 | DIS-18: `POST /auth/logout`. Phone check pending (W42) |
| 30 | W64: SPIDY's own sentences in Arabic (ADR 0039) | 4b1909f | as above | chat 8/8 | Draft Arabic, not native-reviewed (W53) |
| 31 | W62 web checks in `webcheck/` (ADR 0040); W65 README audit; W37 pitch numbers sheet; W39 restore drill | 47ff056 | as above | 28/28 (core, chat, session) | Restore drill 15/15 on the local PostgreSQL. W37 waits on the deck; W39's Neon restore, billing and beta need you |
| 32 | W72 voice V1: consent, draft voices, a MOCK provider, the WAV analyser, an encrypted store; off by default (ADR 0041, migration 0024) | 7605cee | 273 passed / 21 skipped; PostgreSQL 21 passed | 39/39 (core 11, chat 8, session 9, voice 11) | DIS-19. Also fixed a flaky slice-29 test (it read the adult's id after the join) |
| 33 | W72 voice V2: takes of the script lines checked at once, their quality reports, the progress meter, deleting a voice with takes at L3; off by default (ADR 0042, migration 0025) | b8b6530 | 276 passed / 21 skipped; PostgreSQL 21 passed | 45/45 (core 11, chat 8, session 9, voice 17) | DIS-20; DIS-19 closed |
| 34 | W75 Terraform for Render, Neon and Supabase, tested offline with mocked providers, never applied (ADR 0043) | c671ed6 | Terraform validate, test 4/4; no code outside infra/ and CI changed | Not needed (no app change) | DIS-21 |
| 35 | W76 an object store with a Supabase Storage driver, objects encrypted before upload; tested against a fake of the Storage API, never a real project (ADR 0044) | 4cbf4be | SQLite 281 passed, 21 skipped; PostgreSQL 21 passed; test_object_store 5 | voice 17/17 | DIS-22 |
| 36 | W80 Supabase PostgreSQL as the database and Supabase storage from .env; another app's tables backed up and cleared; `spidy_app` (NOBYPASSRLS), API roles revoked; the app refuses SQLite (ADR 0045) | b36c2b5 | SQLite 282 passed, 21 skipped; PostgreSQL 21 passed; RLS checked on Supabase with synthetic accounts, then removed | voice 17/17 | DIS-23 |
| 37 | W34, W77 retrieval over household records into the prompt; pgvector where the database has it (Supabase); Gemini embeddings as an option (ADR 0046) | 3394983 | SQLite 293 passed, 22 skipped; PostgreSQL 22 passed; pgvector checked on Supabase | chat and voice 25/25 | DIS-15 narrowed |
| 38 | W78, W79 an event bus with a Kafka driver, off by default; a notifications service that acts on each event once (`consumed_events`); API, worker and notifications as three processes; Kafka 4.4 on D: (ADR 0047) | f43924d | SQLite 301 passed, 24 skipped; PostgreSQL 23 passed; real Kafka test passed; checked live on Supabase and local Kafka, with the broker stopped and started again | not needed (no app change) | DIS-24 |
| 39 | W81 the judge demo with no sign-in: `POST /demo/start`, 24-hour accounts with no password, ended demos refused and purged, per-address and running caps, the app opens straight into the synthetic family with a banner and Start over; demo settings in render.yaml and Terraform (ADR 0048, migration 0028) | 98732a9 | SQLite 308 passed, 25 skipped; PostgreSQL 24 passed; migration 0028 down and up on spidy_mig and SQLite, alembic check clean | demo 10/10 | From the mentor session of 11 Dec 2026 (`docs/programme/MENTOR_ACTIONS_PLAN.md`). Not deployed: needs the user |
| 40 | W82 SPIDY learns: three fixed rules (repeating bills, late payments, renewal lead times) with the `learning` consent; `ai.insights` under RLS (migration 0029); Accept through L1/L2, Not now remembered; Home card in EN and AR; synthetic history in the seed (ADR 0049) | 8294d5a | SQLite 320 passed, 26 skipped; PostgreSQL 25 passed; migration 0029 down and up on spidy_mig, alembic check clean | learn 16/16; all 61/61 | From the mentor session. Suggestions found when Home opens, not by a daily job |
| 41 | W83 trust labels: "AI agent" tag on replies, the brief and suggestions; first-run note once per device | 8294d5a | as slice 40 | learn 16/16 (covers the note) | |
| 42 | W84 MCP `family_outlook`, read-only | (this commit) | test_compliance MCP tests 3 passed | not needed (no app change) | |

## Local environment notes for resuming

- **Local PostgreSQL 17:** the cluster is at `D:/spidy-pg/data`, port 55432. Start it with `"C:/Program Files/PostgreSQL/17/bin/pg_ctl.exe" -D D:/spidy-pg/data -l D:/spidy-pg/server.log start`. The test URLs are in `runapp.txt`.
- **Your servers:** port 8001 (backend) and port 8081 (Expo) are yours; Claude uses port 8002 for web checks. Port 8010 belongs to another project.
- **Your dev database** `backend/spidy_personal_dev.db` is at revision 0014. Run `alembic upgrade head` to reach 0022 (invitations, notification preferences, the AI usage ledger, account deletion, stored conversations, memory embeddings; 0018 and 0020 do nothing on SQLite). 0021 puts your earlier chat turns into one conversation.
