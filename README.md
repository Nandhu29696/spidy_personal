# SPIDY Personal AI Agent

An AI agent that plans a family's document renewals (visas, Emirates IDs, health and car insurance, car registration) around the sponsor link and prepares the renewal pack. Nothing happens until you approve it on your device.

- **Web and Android:** one React Native (Expo) app in `app/`.
- **Backend:** FastAPI agent backend in `backend/`, using Gemini function calling.
- **Design:** [SPIDY_ARCHITECTURE.md](SPIDY_ARCHITECTURE.md) is the architecture as built, with a built, partly built and not built table. [ARCHITECTURE.md](ARCHITECTURE.md) is the Phase 0 competition design.
- **Status:** [SPIDY_RELEASE_NOTES.md](SPIDY_RELEASE_NOTES.md), [SPIDY_TEST_REPORT.md](SPIDY_TEST_REPORT.md), [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) (the ADR index) and `docs/programme/SPIDY_EXECUTION_STATE.md`.
- **Demo data:** all demo data is synthetic. SPIDY never pays, submits or sends anything.

## Run locally

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows; use bin/activate elsewhere
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                                 # then put your GEMINI_API_KEY in .env
alembic upgrade head
uvicorn app.main:app --port 8001
pytest -q                                            # no network needed; the PostgreSQL tests skip without their URLs
```

App (Node 22):

```bash
cd app
npm install
cp .env.example .env              # EXPO_PUBLIC_SPIDY_API_URL=http://localhost:8001
npx expo start --web              # web
npx expo start                    # Android: run a development build on the phone
```

## Deploy

[SPIDY_DEPLOYMENT_GUIDE.md](SPIDY_DEPLOYMENT_GUIDE.md) has the steps for Render and Neon: the settings Render asks for (the Neon connection string, `GEMINI_API_KEY`, `SPIDY_WEBAUTHN_RP_ID`, `SPIDY_WEBAUTHN_ORIGINS`), the data key and its backup, migrations and the optional database roles. The image serves the web app at `/` and the API at `/api/v1`; health checks are `/health` and `/readyz`.

`runapp.txt` has the local steps on Windows in more detail (ports 8001 and 8081, the Supabase database).

## Layout

```
app/          Expo React Native app (src/screens, src/lib API client and signing, src/ui components, src/i18n English and Arabic)
backend/      FastAPI: agent loop, tools, Guardian, planner, reader, approvals, MCP server
competition/  entry documents (pitch, demo script, test results)
docs/         decisions (ADRs), gap reports, programme state, runbooks, voice design
webcheck/     browser checks of the web app (headless Chrome, MOCK model)
ENGINE_CHANGES.md  how this repo's engine differs from the shared SPIDY engine it was copied from
```

## Ownership

Copyright © 2026 Sugasini M and Nandhakumar M. All rights reserved.

SPIDY Personal is owned jointly by its creators, Sugasini M and Nandhakumar M. "Suga S AI Tech" is our brand name, not a registered company, and holds no rights in SPIDY. The code is public for the competition judges to read; no licence to copy or reuse it is granted. Open-source libraries keep their own licences.
