# Deploying SPIDY Personal on a Hostinger VPS

One VPS runs everything with Docker:

| Container | What it is | Reachable from |
|---|---|---|
| `caddy` | HTTPS (Let's Encrypt, automatic) in front of SPIDY | the internet, ports 80 and 443 |
| `app` | SPIDY: the web app at `/`, the API at `/api/v1` (the repo's `Dockerfile`) | inside Docker only |
| `db` | PostgreSQL 16 with pgvector; data in the `pgdata` volume | inside Docker only |
| `voice` (optional) | the voice server (`voice_engine/`), with `--profile voice` | inside Docker, and the VPS's own `127.0.0.1:8020` |

At start, `app` runs the database migrations (`alembic upgrade head`) and then the API.

## 1. The VPS

- **Plan:** KVM 2 (2 vCPU, 8 GB RAM) is comfortable for SPIDY plus a Piper voice. SPIDY alone runs on KVM 1.
  XTTS or Chatterbox on a CPU-only VPS are slow; fine-tuning needs a GPU server (voice_engine/TRAINING.md).
- **Operating system:** in hPanel, VPS → Manage → OS & Panel → Operating System → **Ubuntu 24.04 with Docker**
  (Docker and Docker Compose come installed). Reinstalling an OS erases the VPS.
- **Location:** Hostinger has no UAE data centre. Wherever you choose, your family's data lives there:
  say so in SPIDY by setting `SPIDY_VOICE_ENGINE_CROSS_BORDER=true` for the voice server.
- **SSH key:** add your public key in hPanel, then log in with `ssh root@<VPS IP>`.

## 2. Domain

Point a domain at the VPS: an **A record** `spidy.yourdomain.com` → the VPS IP (in hPanel → Domains → DNS
if the domain is at Hostinger). Wait until `ping spidy.yourdomain.com` shows the VPS IP. Caddy needs this
to get the HTTPS certificate.

## 3. Firewall

Open only SSH, HTTP and HTTPS. On the VPS:

```bash
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
```

If you also use the hPanel firewall, allow the same three ports there. **Never open 5432 (database),
8000 (SPIDY), 8020 (voice) or 2375/2376 (the Docker daemon).** Docker publishes only Caddy's ports.

## 4. Get the code

The repository is private. Give the VPS a read-only deploy key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/spidy_deploy -N ""
cat ~/.ssh/spidy_deploy.pub     # GitHub → the repo → Settings → Deploy keys → Add (read only)
cat >> ~/.ssh/config <<'EOF'
Host github.com
  IdentityFile ~/.ssh/spidy_deploy
EOF
git clone -b feat/personal-voice-engine git@github.com:Nandhu29696/spidy_personal.git /opt/spidy
cd /opt/spidy/deploy/hostinger
```

(Use `main` instead of the branch name once the voice work is merged.)

## 5. Settings

```bash
cp .env.example .env
nano .env
chmod 600 .env
```

Fill in every value marked REQUIRED:

- `SPIDY_DOMAIN`: e.g. `spidy.yourdomain.com`.
- `POSTGRES_PASSWORD`, `SPIDY_DB_PASSWORD`: `openssl rand -base64 32 | tr -d '/+='`, each different.
- `SPIDY_JWT_SECRET`, `SPIDY_DATA_KEY`: `openssl rand -base64 48 | tr -d '/+='`, each different.
- `GEMINI_API_KEY`: your key. Set a spending limit on it in Google AI Studio.

**Back up `SPIDY_DATA_KEY` now** (a password manager plus an offline copy; docs/ops/DATA_KEY_RUNBOOK.md).
If it is lost, the encrypted document numbers and phones cannot be read again.

## 6. Start it

```bash
docker compose up -d --build        # the first build takes several minutes (web export + Python)
docker compose ps                   # db and app "healthy", caddy "running"
docker compose logs -f app          # migrations, then "Uvicorn running"
curl https://spidy.yourdomain.com/health
```

Open `https://spidy.yourdomain.com`, sign up, and add your family.

**For the public judge demo instead** (no sign-in, synthetic family, ADR 0048), set these in `.env` before
building, and leave the personal-voice block commented out:

```bash
SPIDY_DEMO_MODE=true
EXPO_PUBLIC_SPIDY_DEMO=1
SPIDY_DEMO_STARTS_PER_HOUR=30      # per client address: judges in one office share one
SPIDY_AI_REQUESTS_PER_HOUR=20
SPIDY_AI_MONTHLY_ACTIONS=25        # per demo family
SPIDY_AI_MONTHLY_BUDGET_USD=0.25   # per demo family; also limit the Gemini key itself
```

Then check that the link opens straight on the Haddad family, with no sign-in page. Never put a real
family's data on this deployment.

**Why a separate database role:** `initdb/01-spidy-role.sh` creates `spidy`, which owns the database but is
not a superuser. A superuser would bypass the row-level security that keeps each user's data apart.
The script runs only when the database volume is empty.

## 7. The voice server on the same VPS (optional)

```bash
cp ../../voice_engine/.env.example voice.env
nano voice.env     # VOICE_API_TOKEN and, for in-app training, VOICE_REMOTE_TRAINING=true + VOICE_ADMIN_TOKEN
chmod 600 voice.env
```

Make each token with `docker compose run --rm --no-deps app python -c "import secrets; print(secrets.token_urlsafe(32))"`,
then in `.env` uncomment the personal-voice block, with `SPIDY_VOICE_ENGINE_URL=http://voice:8020` and
the same two tokens. Then:

```bash
docker compose --profile voice up -d --build
```

SPIDY reaches the voice server inside Docker, so it needs no domain. To open its test page from your PC:
`ssh -L 8020:127.0.0.1:8020 root@<VPS IP>`, then browse to `http://localhost:8020`.
Recording and training: voice_engine/TRAINING.md, or from the app (voice_engine/DEPLOY.md, "Train her voice
from the app").

## 8. Updating

```bash
cd /opt/spidy && git pull
cd deploy/hostinger && docker compose up -d --build     # add --profile voice if you run it
```

New migrations run when `app` starts. **Back up the database first** (next section).

## 9. Backups

```bash
mkdir -p backups
docker compose exec -T db pg_dump -U postgres -Fc spidy_personal > backups/spidy-$(date +%F).dump
```

Run it daily from cron (`crontab -e`), copy the files off the VPS, and keep `.env` (with `SPIDY_DATA_KEY`)
backed up separately. Hostinger's VPS snapshots are a second layer, not a replacement.

Restore into an empty database:
`docker compose exec -T db pg_restore -U postgres -d spidy_personal --clean --if-exists < backups/<file>.dump`,
then as the owner: `ALTER DATABASE spidy_personal SET search_path TO public, core, ai, personal`
(SPIDY_DEPLOYMENT_GUIDE.md, migration 0018).

## 10. Status

- **Checked:** the compose file's syntax (`docker compose config`); the backend's settings check accepts
  `http://voice:8020` in production and still refuses plain http to a public name (tested).
- **Not checked:** the stack has not been started yet: Docker's engine was not running on the
  development PC. The Caddyfiles were not run through `caddy validate`. Nothing is deployed to Hostinger.
  Run sections 6 and 7 and check each `docker compose ps` / `logs` line before relying on it.
