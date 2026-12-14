# Web checks

Browser checks of the SPIDY Personal web app: headless Chrome, driven over the DevTools protocol, against a scratch build. They used to live in a temporary folder and were lost between sessions (tracker W62).

- **Data:** synthetic only. Each check signs up a new account and loads the synthetic demo family.
- **Model:** a MOCK chat model (`mock_server.py`). It asks for today's date, then answers with that date and an invented one, so the grounding step shows. Guardian refusals come from the real code. Nothing calls Gemini or any other outside service.
- **Passkeys:** Chrome's virtual authenticator is on in every page.

## Run

From the repo root, with the backend's Python, Node 22 and Chrome:

```powershell
backend/.venv/Scripts/python webcheck/run.py                    # all checks
backend/.venv/Scripts/python webcheck/run.py session --web D:/some/export   # one check, reusing an export
```

On Linux: `python webcheck/run.py --chrome google-chrome`. CI runs it in the `webcheck` job.

The runner:
1. exports the app to `<out>/web` with `EXPO_PUBLIC_SPIDY_API_URL=same-origin` (never into `app/dist`);
2. migrates a new SQLite database, `<out>/webcheck.db`;
3. starts the backend with the MOCK model on port 8002 (`--port`; do not use 8001, 8081 or 8010);
4. runs each check in its own Chrome profile;
5. writes `<out>/results.json`, `<out>/summary.md`, `<out>/server.log` and screenshots, and exits 1 if anything failed.

`<out>` defaults to a new folder under the system temp directory; set it with `--out`.

## Checks

| Check | What it covers |
|---|---|
| `core` | Sign-up, the demo family, every tab wide and compact, the household in the database |
| `chat` | The grounding step in English and Arabic; payment and mass-delete requests refused in the request's language (ADR 0037) |
| `session` | Sign out and Sign out everywhere reach the server: device cut-off, refresh tokens revoked, the notice, signing in again (ADR 0038) |
| `learn` | SPIDY learns (ADR 0049): Home invites before consent; Turn on shows the three suggestions from the synthetic family's past with their evidence; accepting saves the task once (a household task asks for one more tap); Not now is remembered; the card in Arabic |
| `caught` | SPIDY caught this (ADR 0050): the synthetic family's renewals that wait for each other, in 4 numbered steps (Adam's visa after his expired passport and Omar's visa); Prepare is an L3 approval on this device; phone width and Arabic |
| `demo` | The judge demo (ADR 0048), on its own build: `run.py demo` exports with `EXPO_PUBLIC_SPIDY_DEMO=1` and starts the server with `SPIDY_DEMO_MODE`. The link opens the synthetic family with no sign-in; the browser registers its own key; a reload keeps the demo; Start over and an ended demo both give a new one; the guided tour (ADR 0050): nine stops, each read aloud and ringed; follows the approval, asks a question, Back, voice off, reopens from the banner |
| `voice` | Personal voice V1 and V2 (ADR 0041, ADR 0042): consent with the typed name and a line recorded from Chrome's fake microphone, which plays a generated tone (no voice is recorded); the clip stored encrypted; a draft voice; a take of a script line checked, counted on the meter and stored encrypted (V2, ADR 0042); deleting the voice through the L3 approval card erases the take; withdrawal switches the voices off. The server runs with `SPIDY_VOICE_ENABLED` and a store under `--out`, so `--out` must be outside the repository |

Every check also fails on any page error (uncaught exception or rejected promise).

## Add a check

Add `checks/<name>.py` with `async def run(ctx)`, and add the name to `CHECKS` in `run.py`. `ctx.page` drives the tab (`click_label`, `click_text`, `type_into`, `text_has`, `shot`); `ctx.check(name, ok, note)` records a result; `ctx.db(sql, ...)` reads the check database; `ctx.sign_up`, `ctx.sign_in`, `ctx.sign_out` and `ctx.ask` are shared steps.

The slice-by-slice drivers used before 11 Dec 2026 are not in the repo. Their results are recorded in `docs/gap-reports/phase-1.md`.
