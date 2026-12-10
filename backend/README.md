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
| `tests` | `pytest -q` (60 tests, in-memory SQLite) |
| `scripts` | Live evals against the real Gemini API (needs `GEMINI_API_KEY`) |

Known gaps:
- Play Integrity is not implemented (`SPIDY_INTEGRITY_VERIFIER=dev`). Passkeys work on the server (ADR 0016); the app has no passkey buttons yet, and Android passkeys need the phone.
- Stored fields are plaintext.
- The Android device key is not hardware-backed yet.
