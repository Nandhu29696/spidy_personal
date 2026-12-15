# SPIDY Personal: one image. The Expo web export of app/ is served by the backend
# at "/" (same origin as the API at /api/v1, so no CORS needed in production).

# ---- web app (Expo web export)
FROM node:22-slim AS web
WORKDIR /src/app
COPY app/package.json app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app ./
# ADR 0048: "1" builds the judge demo (no sign-in, straight into the synthetic
# family). Render passes the service's environment variables as build args.
ARG EXPO_PUBLIC_SPIDY_DEMO=0
RUN EXPO_PUBLIC_SPIDY_API_URL=same-origin EXPO_PUBLIC_SPIDY_DEMO=$EXPO_PUBLIC_SPIDY_DEMO npx expo export --platform web --output-dir /web

# ---- backend
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1     PIP_NO_CACHE_DIR=1     SPIDY_WEB_DIST=/app/web
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/alembic.ini .
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=web /web ./web
RUN useradd --create-home spidy
USER spidy
# One process on purpose: the replay-nonce cache and the AI rate cap are in memory.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
