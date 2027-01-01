# SPIDY Personal: blockers and pending items

- **Date:** 10 Dec 2026.
- **What this covers:** each item that waits on something outside the code. For each, it says what can be done without it, what is left, and the action needed.
- **Status rule:** none of these is marked Completed without evidence.

| Id | Item | Can be done now | Left | Action needed, and by whom |
|---|---|---|---|---|
| W42 | Phone check | Web checks for every UI slice (done each slice) | Every UI row stays below Done | **You:** connect the Android phone with USB debugging allowed |
| W43 | Demo, pitch, submission by 15 Dec 2026 | Script and numbers check (W37) | Recording and submitting | **You:** the phone check first; then record and submit. Code freeze on `phase-0-competition` until 3 Jan 2027 |
| W44 | Render settings | Values and steps written in `runapp.txt` and the ADRs | Setting them | **You:** add `SPIDY_DATA_KEY`, `SPIDY_WORKER_MODE=inline`, `SPIDY_WEBAUTHN_RP_ID` and `SPIDY_WEBAUTHN_ORIGINS` in the Render dashboard |
| W45 | Fallback model | Gateway metering and the monthly allowance are built (W26, ADR 0030); a fallback provider plugs in behind the same wrapper | The Anthropic adapter's live test | **You:** an Anthropic API key in Render and in your local `.env` |
| W46 | Shared `spidy_engine` package | Nothing useful without the other repo | Extraction | **You:** access to the SPIDY Business repository, or a decision to defer |
| W47 | Push, first CI run, branch protection | CI file exists (ADR 0013) | Push and protect | **You:** say when to push |
| W48 | Android Keystore, biometrics, native passkeys | Server side is ready | App side | The phone and an Expo development build |
| W49 | Speech-to-text (Arabic, Android) | Web voice from Phase 0 | STT provider | **You:** an Azure OpenAI account (or another STT decision). Voice V7 depends on this |
| W50 | Calendar sync | None | All | App registrations; Google verification |
| W51 | Push notifications | W30 preferences and quiet hours | Delivery | A push provider (FCM) and the phone |
| W52 | Blob storage | `LocalEncryptedStore` for dev (voice V1 and V2, ADR 0041); since slice 35 a Supabase Storage driver, objects encrypted before upload, tested against a fake of the Storage API (W76, ADR 0044) | A run against a real Supabase project; keeping document scans | **You:** a free Supabase project and its service key (set `SPIDY_OBJECT_STORE=supabase`, `SPIDY_SUPABASE_URL`, `SPIDY_SUPABASE_SERVICE_KEY`); Supabase has no UAE region (DIS-22) |
| W53 | Native Arabic review | None | Review | **You** or a native reviewer |
| W54 | R-27 | None | Decision | **You** |
| W55 | ADR 0005 | None | Decision | **You.** Proposed: keep Expo and FastAPI |
| W56 | Commit the blueprint and build prompt files | None | Decision | **You.** The voice brief (`PERSONAL VOICE CLONING.md`) and the tracker are untracked too |
| W57 | Encrypt expiry dates | Design in ADR 0010 allows it | Decision | **You** |
| W58 | Neon sign-in role; payment processor | Roles exist in code (ADR 0020, 0021) | Decisions and Neon set-up | **You** |
| W59 | Data gate | Synthetic data everywhere | The gate | **You:** your 10 Dec 2026 decision keeps Render and Neon, so the gate stays open and only synthetic data is used. Real voice recordings are covered by this gate |
| W60 | Local clean-up | None (Claude does not read your `.env`) | A 32-byte JWT secret; delete `D:/spidy-venvs` | **You** |
| W72 | Personal voice cloning | Decisions approved 10 Dec 2026 (ADR 0025). V1 and V2 built on 11 Dec 2026 (slices 32 and 33, ADR 0041, ADR 0042), off by default, with the fake provider and synthetic audio | V3 onwards | **You:** an ElevenLabs account (paid) before V3; the data gate before any real voice |
| W34 | Memory embeddings | Recall by keywords and vectors, stored vectors, the Azure client tested against a stand-in (ADR 0036) | pgvector and full-text indexes (DIS-15); a real embeddings call | **You:** an Azure OpenAI resource in UAE North (paid) and its key, set as `SPIDY_EMBEDDINGS_PROVIDER=azure` with the endpoint and key; whether pgvector is enabled on Neon. Locally, pgvector would have to be installed under C:/Program Files/PostgreSQL |
| W77, W78, W79 | pgvector and RAG; Kafka; the split services (the user's request of 11 Dec 2026) | **Done locally:** slice 37 (ADR 0046) and slice 38 (ADR 0047) | Hosted Kafka and separate services on Render need paid plans | **You:** only if you want them hosted. pgvector runs on Supabase (the PostgreSQL download was refused and not worked around). Java and Kafka are on D: with your word of 11 Dec 2026. Locally, start Kafka and `scripts/run_services.py` as in `runapp.txt` |
| W73 | Back up the Render `SPIDY_DATA_KEY` | The tool and runbook (ADR 0026) | Recording the backup and proving it | **You:** `docs/ops/DATA_KEY_RUNBOOK.md` section 1; Claude does not handle the key |

## Items that need a decision before they start

| Item | Decision | Proposal |
|---|---|---|
| W27, production part | A Redis instance (a paid resource) | Build and test with fakeredis now; you choose the provider later |
| W34 on Neon | Whether pgvector is enabled | Check in the Neon console; until then vectors are JSON compared in code (DIS-15) |
| W36 live runs | Using the Gemini key for eval runs | Run only when you say so. Ready: `python -m scripts.live_reader_eval --repeats 3` (10 specimens, all 8 types) and `python -m scripts.live_agent_eval --set all --repeats 3 --pause 6` (20 family + 10 Arabic draft scenarios, grounding totals) |
| W36 Arabic set | Native speakers to write or review the Arabic scenarios and Guardian cases (DIS-16) | Until then the set is a draft and cannot gate an Arabic release |
| W37, rest | The deck and demo script, then a check of every number in them against the pitch numbers sheet (kept outside this repository since 1 Jan 2027) | The sheet is done (11 Dec 2026, on `phase-1-foundation`); the competition branch is untouched |
| W38 | Your decision on DIS-04, near the competition branch | Wait until after 15 Dec 2026, or your word |
| W39, rest | Neon's own restore (point in time or a branch) on your Neon account; production environment, billing, paid beta | The local restore drill passes 15/15 (`docs/ops/RESTORE_DRILL.md`) |
