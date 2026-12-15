# SPIDY Personal: backend

FastAPI app. Start with the [root README](../README.md) for how to run it, and [SPIDY_ARCHITECTURE.md](../SPIDY_ARCHITECTURE.md) for the design as built.

| Folder | What it holds |
|---|---|
| `app/agent` | The agent loop (Gemini function calling through the Model Gateway), stored conversations, memory recall (keywords and vectors), retrieval over household records (`rag.py`, pgvector where the database has it, ADR 0046), the grounding check |
| `app/tools` | The tool registry: 23 tools with risk levels L0 to L4 (L2 and above need a device-signed approval; L4 also a passkey) |
| `app/compliance` | Rules (planning policy), planner, Guardian (English and Arabic), document reader, calendar files |
| `app/actions` | Pending actions: payload-hash approval, TTL, run once |
| `app/household` | Members, documents, roles and permissions, invitations, member removal and account deletion |
| `app/notifications` | The feed, its live stream (SSE), preferences and quiet hours |
| `app/auth`, `app/devices`, `app/security` | Accounts, tokens and sign-out cut-offs, passkeys, the device registry, signed requests, field encryption |
| `app/providers` | Gemini, the Model Gateway (metering and the monthly allowance), embeddings (Gemini and Azure OpenAI clients, off by default, and a MOCK) |
| `app/core`, `app/db` | Settings, Problem Details, idempotency, rate limits, outbox, the event bus (Kafka or an in-process stand-in; ADR 0047), shared state, object storage backends (local, Supabase; ADR 0044); models, sessions, RLS context, schema names |
| `app/worker` | Jobs and schedules: the daily expiry scan, the 30-day account purge; with `SPIDY_EVENT_BUS=kafka` it relays the outbox to Kafka |
| `app/demo` | `POST /demo/start`: the judge demo with no sign-in, only with `SPIDY_DEMO_MODE` (ADR 0048) |
| `app/household/insights.py`, `insights_router.py` | SPIDY learns: fixed rules that find repeating bills, late payments and renewal lead times in a person's own records, with the `learning` consent; `/households/{id}/insights` lists, accepts and dismisses (ADR 0049) |
| `app/services` | `python -m app.services.notifications`: consumes Kafka and acts on each event once (`consumed_events`; ADR 0047) |
| `app/ops` | `python -m app.ops.data_key`: back up, check and rotate `SPIDY_DATA_KEY` |
| `app/voice` | Personal voice V1 and V2 (ADR 0041, ADR 0042): consent, voices, takes of the script lines with their quality reports and the progress meter, the provider interface with a MOCK provider, the WAV quality analyser, the encrypted voice store over the object backends, the L3 `voice_profile_delete` tool. Off unless `SPIDY_VOICE_ENABLED` is set |
| `app/mcp` | MCP server (propose-only) |
| `alembic` | Migrations `0001` to `0027`; the container runs `alembic upgrade head` at start |
| `tests` | `pytest -q` (in-memory SQLite; the PostgreSQL isolation suite runs when `SPIDY_TEST_PG_ADMIN_URL` and `SPIDY_TEST_PG_APP_URL` are set) |
| `scripts` | Evals, the restore drill (`restore_drill`, docs/ops/RESTORE_DRILL.md) and `supabase_roles` (the app role and API-role revokes on Supabase, ADR 0045; `--apply` to change, else it only checks). `run_services.py` runs the API, worker and notifications as three processes with Kafka (ADR 0047; `runapp.txt`, option C). `guardian_eval` runs offline; `live_agent_eval` and `live_reader_eval` call the real Gemini API (they need `GEMINI_API_KEY`) |
| `eval_results` | Every eval run, with a README of the human review |

Known gaps:
- Play Integrity is not implemented (`SPIDY_INTEGRITY_VERIFIER=dev`). Passkeys work on the server and in the web app (ADR 0016, ADR 0017); Android passkeys need the phone.
- Document numbers and member phones are envelope-encrypted (ADR 0010); other stored fields, expiry dates included, are plaintext.
- Shared state (nonces, rate limits, the live-feed signal) is in process memory unless `SPIDY_STATE_BACKEND=redis` (ADR 0029); with memory, run one API instance.
- The Android device key is not hardware-backed yet.
- Sign-in runs as the separate role `spidy_personal_auth` only when `SPIDY_AUTH_DATABASE_URL` is set and the role can log in (ADR 0020); until then it uses the main role with the `app.auth` flag (ADR 0014). Likewise the worker runs as `spidy_personal_worker` only when `SPIDY_WORKER_DATABASE_URL` is set and that role can log in (ADR 0021).
- `SPIDY_DATA_KEY` encrypts document numbers and phones (ADR 0010). Back it up, check it and rotate it with `python -m app.ops.data_key` (ADR 0026); the steps are in `docs/ops/DATA_KEY_RUNBOOK.md`. Losing the key loses those values.
- Kafka is optional and off by default (`SPIDY_EVENT_BUS=outbox`): the worker then handles events itself. With `kafka`, run the notifications service too, or events are relayed and never acted on (ADR 0047).
- Memory and record vectors are ranked by pgvector where the database has it (Supabase) and in code elsewhere (ADR 0046). The Gemini and Azure embeddings clients have not been called live; embeddings are off by default.
