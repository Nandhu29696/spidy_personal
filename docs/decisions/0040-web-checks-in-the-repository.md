# 0040. Web checks in the repository

- **Status:** Accepted (Phase 1, 11 Dec 2026). Tracker item W62, suggested during slice 10. On 11 Dec 2026 the user pointed out that 34 tracker items were still open.
- **Phase:** 1. Blueprint references: §25 (testing), §25.5 GATE-1 (every merge).

## Context

- Every slice that changed the app was checked in headless Chrome: 15 slices, 9 to 28 checks each, recorded in `docs/gap-reports/phase-1.md`.
- The drivers were one-off scripts in a session's temporary folder. They were lost between sessions, could not run in CI, and repeated the same setup each time: export the app, migrate a database, start a server with a mock model, drive Chrome.

## Decision

1. **`webcheck/` in the repository:**
   - `harness.py`: Chrome over the DevTools protocol (`Page`: click by label or text, type, wait, screenshots, page errors) and `Context` (results, the check's database, shared steps: sign up, sign in, sign out, ask);
   - `mock_server.py`: the backend with a MOCK chat model. It proposes a shopping item when asked about shopping, otherwise answers with today's date and an invented one;
   - `run.py`: export to a scratch folder (never `app/dist`), migrate a new SQLite database, start the server on port 8002, run each check in its own Chrome profile, write `results.json`, `summary.md`, the server log and screenshots, exit 1 on any failure;
   - `checks/`: `core`, `chat` and `session`.
2. **Every check also fails on a page error** (an uncaught exception or a rejected promise).
3. **CI job `webcheck`** runs it on ubuntu with `google-chrome` and keeps the results as an artifact.
4. **Only `websockets`** is needed beyond the backend's packages, and `uvicorn[standard]` already brings it.

## Checks today

| Check | What it covers |
|---|---|
| `core` | Sign-up, the synthetic demo family, every tab, wide and compact screenshots, the household in the database |
| `chat` | The grounding step in English and Arabic, refusals in the request's language, an Arabic approval summary |
| `session` | Sign out and Sign out everywhere reach the server, with the notice, and signing in again works |

## Deviations and limits

- The earlier slice drivers (passkeys, invitations, removal and deletion, roles, conversations, memory, the approval sheet) are **not ported**. Their recorded results stand in the gap report; porting them is new work.
- The CI job has never run, because nothing has been pushed (W47).
- Web only. The Android phone check is separate (W42).

## Consequences

- A slice's web check is a module in `checks/`, kept and re-run, not a script that disappears.
- Anyone can rerun them: `backend/.venv/Scripts/python webcheck/run.py`.
