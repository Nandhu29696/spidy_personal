# SPIDY Personal: backend

FastAPI app. Start with the [root README](../README.md) for how to run it, and [ARCHITECTURE.md](../ARCHITECTURE.md) for the design.

| Folder | What it holds |
|---|---|
| `app/agent` | Agent loop: Gemini function calling, short-term memory, proposals |
| `app/tools` | Tool registry with risk levels (0 = read, 3 = needs signed approval) |
| `app/compliance` | Rules (planning policy), planner, Guardian, reader validation, calendar, API |
| `app/actions` | Pending actions: payload-hash approval, TTL, run once |
| `app/security`, `app/devices`, `app/auth` | Device-signed requests, device registry, accounts |
| `app/mcp` | MCP server (propose-only) |
| `alembic` | Migrations (`0001` is the initial schema) |
| `tests` | `pytest -q` (in-memory SQLite; the PostgreSQL isolation suite runs when `SPIDY_TEST_PG_ADMIN_URL` and `SPIDY_TEST_PG_APP_URL` are set) |
| `scripts` | Live evals against the real Gemini API (needs `GEMINI_API_KEY`) |

Known gaps:
- Play Integrity is not implemented (`SPIDY_INTEGRITY_VERIFIER=dev`). Passkeys work on the server and in the web app (ADR 0016, ADR 0017); Android passkeys need the phone.
- Document numbers and member phones are envelope-encrypted (ADR 0010); other stored fields, expiry dates included, are plaintext.
- The live notification feed (`GET /api/v1/notifications/stream`, ADR 0018) polls the database from each open stream; there is no Redis fan-out, so it suits one API instance.
- The Android device key is not hardware-backed yet.
- Sign-in runs as the separate role `spidy_personal_auth` only when `SPIDY_AUTH_DATABASE_URL` is set and the role can log in (ADR 0020); until then it uses the main role with the `app.auth` flag (ADR 0014). Likewise the worker runs as `spidy_personal_worker` only when `SPIDY_WORKER_DATABASE_URL` is set and that role can log in (ADR 0021).
- `SPIDY_DATA_KEY` encrypts document numbers and phones (ADR 0010). Back it up, check it and rotate it with `python -m app.ops.data_key` (ADR 0026); the steps are in `docs/ops/DATA_KEY_RUNBOOK.md`. Losing the key loses those values.
