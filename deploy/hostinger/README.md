# Deploying SPIDY Personal on a Hostinger VPS

One VPS runs everything with Docker:

| Container | What it is | Reachable from |
|---|---|---|
| `caddy` | HTTPS (Let's Encrypt, automatic) in front of SPIDY | the internet, ports 80 and 443 |
| `app` | SPIDY: the web app at `/`, the API at `/api/v1` (the repo's `Dockerfile`) | inside Docker only |
| `db` | PostgreSQL 16 with pgvector; data in the `pgdata` volume | inside Docker only |
| `voice` (optional) | the voice server (`voice_engine/`), with `--profile voice` | inside Docker, and the VPS's own `127.0.0.1:8020` |

At start, `app` runs the database migrations (`alembic upgrade head`) and then the API.

## The judge demo, the quick way

One script sets up the public demo (ADR 0048): no sign-in, the synthetic family only, low AI limits. It
needs at least 4 GB of RAM, and chooses by itself between two ways:

- **An empty VPS:** install **Ubuntu 24.04 with Docker** first (hPanel → VPS → OS & Panel → Operating
  System; this erases the VPS). Caddy takes ports 80 and 443.
- **A VPS whose Nginx already serves other sites: do not reinstall anything.** SPIDY runs beside them; see
  "Beside other sites" below.

Never put a real family's data on this server.

**On the PC**, in PowerShell in the repository folder. `git archive` packs only committed files, so no
`.env` goes along, and `autocrlf=false` keeps Linux line endings:

```powershell
git -c core.autocrlf=false archive --format=tar.gz -o spidy-vps.tar.gz HEAD
scp spidy-vps.tar.gz root@<VPS IP>:/root/
ssh root@<VPS IP>
```

**On the VPS:**

```bash
mkdir -p /opt/spidy && tar -xzf /root/spidy-vps.tar.gz -C /opt/spidy
bash /opt/spidy/deploy/hostinger/judge-demo.sh
```

It asks for the address and the Gemini key (a key used only by this demo, with a spending limit). For the
address, press Enter to use the server's own `srv….hstgr.cloud` name, or type a domain whose A record
points at the VPS. It then makes the secrets, opens only SSH, HTTP and HTTPS, builds, starts, and checks
the site as a judge would open it.

### Beside other sites

When Nginx holds ports 80 and 443, the script uses `docker-compose.shared.yml` as well: SPIDY listens on a
free port of `127.0.0.1` only, Caddy is not started, and Nginx gets one site of its own,
`zzzz-spidy-demo.conf`, with its own Let's Encrypt certificate. The suggested address is
`spidy.srv….hstgr.cloud`. Other sites, PM2 apps, databases and the firewall are not changed, and the
script stops before changing anything if Nginx already has an error, another site uses the address, less
than 14 GB of disk is free, or something other than Nginx holds the ports. It asks before installing Docker.

To take SPIDY off such a server (the last command deletes only SPIDY's containers and demo database):

```bash
rm /etc/nginx/sites-enabled/zzzz-spidy-demo.conf && nginx -t && systemctl reload nginx
cd /opt/spidy/deploy/hostinger
docker compose -f docker-compose.yml -f docker-compose.shared.yml down -v
```

### After that

- **New code:** repeat all the steps above. The script keeps `.env` and rebuilds.
- **Something failed:** `cd /opt/spidy/deploy/hostinger && docker compose logs --tail 50 app` (and `caddy`
  on an empty VPS)
- **Wrong Gemini key:** change `GEMINI_API_KEY` in `.env` and run the script again.
- **No certificate:** check that the hPanel firewall, if it is on, allows ports 80 and 443.

### Live voice (optional, ADR 0056)

Live voice is off unless `.env` says `SPIDY_LIVE_VOICE=gemini`. Even then, each person must turn on **Live
voice** in Privacy first, because their voice goes to Google. Never turn it on where a real family's voice
could be sent before that has been reviewed.

The live call uses a WebSocket at `/api/v1/me/voice/live/socket`.

- **Caddy** (an empty VPS) passes it through as it is.
- **Nginx, set up by `judge-demo.sh`:** running the script again writes the extra location.
- **Nginx site written by hand** (for example a separate API subdomain): it needs this `location`, put
  before `location /` in the API's `server` block, then `nginx -t && systemctl reload nginx`:

```nginx
location = /api/v1/me/voice/live/socket {
    proxy_pass http://127.0.0.1:<SPIDY's port>;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto https;
    proxy_read_timeout 1900s;
    proxy_send_timeout 1900s;
}
```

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

For the public judge demo, use the quick way below instead; it needs none of sections 3 to 6.

**Why a separate database role:** `initdb/01-spidy-role.sh` creates `spidy`, which owns the database but is
not a superuser. A superuser would bypass the row-level security that keeps each user's data apart.
The script runs only when the database volume is empty.

## 7. The voice server on the same VPS (optional)

**Not available on a hosted server for now.** SPIDY refuses to start in production with personal voice on
until the voice safety checks pass (ADR 0053). The steps below are for when they do.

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
- **Checked without Docker (15 Dec 2026):** the image's files run in production mode on PostgreSQL 17 as a
  role like `spidy`: migrations to 0030, the page, a demo start with no sign-in, the start limit per
  visitor address, and forced row security on every table that holds account or household data. Every
  Python package has a ready-made Linux build, and the app's lock file installs cleanly.
- **Checked 15 December 2026:** the script's "beside other sites" way, against a real Nginx 1.24.0 with another
  site running, in an isolated Linux network with Docker and certbot faked: the other site (by name and by
  bare address) kept answering in all the cases tried, including refusals and failures.
- **Not checked:** the Docker build and the running stack, because Docker's engine was not running on the
  development PC; `judge-demo.sh` on a real VPS; the Caddyfiles with `caddy validate`.
