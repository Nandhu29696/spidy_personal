# SPIDY Personal AI Agent

An AI agent that plans a family's document renewals (visas, Emirates IDs, health and car insurance, car registration) around the sponsor link and prepares the renewal pack. Nothing happens until you approve it on your device.

- **Web and Android:** one React Native (Expo) app in `app/`.
- **Backend:** FastAPI agent backend in `backend/`, using Gemini function calling.
- **Design:** see [ARCHITECTURE.md](ARCHITECTURE.md) for the design, the trust layer, and an honest built-vs-planned table.
- **Demo data:** all demo data is synthetic. SPIDY never pays, submits or sends anything.

## Run locally

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows; use bin/activate elsewhere
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                                 # then put your GEMINI_API_KEY in .env
alembic upgrade head
uvicorn app.main:app --port 8000
pytest -q                                            # 60 tests, no network needed
```

App (Node 22):

```bash
cd app
npm install
cp .env.example .env              # EXPO_PUBLIC_SPIDY_API_URL=http://localhost:8000
npx expo start --web              # web
npx expo start                    # Android: run a development build on the phone
```

## Deploy

1. Create a free Neon Postgres database and copy its connection string.
2. On Render, choose **New > Blueprint** and point it at this repo. `render.yaml` defines one Docker service.
3. Render asks for two values: `SPIDY_DATABASE_URL` (the Neon string) and `GEMINI_API_KEY`.
4. The image serves the web app at `/` and the API at `/api/v1`. Health check: `/health`.

## Layout

```
app/          Expo React Native app (src/app screens, src/lib API client + signing, src/ui components)
backend/      FastAPI: agent loop, tools, Guardian, planner, reader, approvals, MCP server
competition/  entry documents (pitch, demo script, test results)
ENGINE_CHANGES.md  how this repo's engine differs from the shared SPIDY engine it was copied from
```
