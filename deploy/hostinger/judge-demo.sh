#!/usr/bin/env bash
# Sets up the public judge demo on a Hostinger VPS (ADR 0048): no sign-in, the synthetic family only.
#   sudo bash judge-demo.sh                     # asks for the address and the Gemini key
#   sudo bash judge-demo.sh demo.example.com    # the address given
# Run it again after new code is copied: it keeps .env (and its secrets) and rebuilds.
#
# Two ways, chosen by itself:
#   own     an empty VPS: Caddy takes ports 80 and 443, and the firewall opens only SSH, HTTP and HTTPS
#   shared  a VPS whose Nginx already serves other sites: SPIDY listens on 127.0.0.1 only and gets one
#           Nginx site of its own. Other sites, PM2 apps, databases and the firewall are not touched.
# Never put a real family's data on this server.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run it as root (sudo bash judge-demo.sh)"

# ---- which way
PORTS=$(ss -ltnpH '( sport = :80 or sport = :443 )' || true)
OTHERS=$(echo "$PORTS" | grep -v '"nginx"' || true)
OURS=$(docker compose ps -q caddy 2>/dev/null || true)
if [ -z "$PORTS" ] || [ -n "$OURS" ]; then
  MODE=own
elif [ -z "$OTHERS" ]; then
  MODE=shared
else
  echo "$PORTS"
  die "something other than Nginx uses port 80 or 443. Nothing was changed."
fi

if [ "$MODE" = shared ]; then
  say "This server's Nginx already serves other sites: SPIDY is added beside them"
  nginx -t 2>/dev/null || die "the Nginx configuration already has an error (see: nginx -t). Nothing was changed."
  FREE=$(df -Pm / | awk 'NR==2 {print $4}')
  [ "$FREE" -ge 14000 ] || die "only ${FREE} MB of disk is free; the build and its swap file need about 14 GB. Nothing was changed."
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l   # list services, never restart them
  if ! command -v docker >/dev/null; then
    read -rp "Docker is needed beside your apps. Install it from Ubuntu's packages now? [y/N] " YES
    [[ "$YES" =~ ^[Yy]$ ]] || die "Docker was not installed. Nothing was changed."
    apt-get update -q
    apt-get install -y -q --no-upgrade docker.io docker-compose-v2 docker-buildx
  fi
  if ! command -v certbot >/dev/null; then
    apt-get update -q
    apt-get install -y -q --no-upgrade certbot
  fi
  COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.shared.yml)
else
  COMPOSE=(docker compose)
fi
command -v docker >/dev/null || die "Docker is missing: use Hostinger's 'Ubuntu 24.04 with Docker' (changing the system ERASES the VPS)"
docker compose version >/dev/null 2>&1 || die "the Docker Compose plugin is missing (Ubuntu's Docker: apt-get install docker-compose-v2)"
docker info >/dev/null 2>&1 || die "Docker is installed but not running (systemctl start docker)"

# ---- the address
if [ -f .env ]; then
  say "Using the .env already here"
  grep -q '^SPIDY_DEMO_MODE=true$' .env || die ".env is not a judge demo (SPIDY_DEMO_MODE is not true). Not touching it."
  # Added in ADR 0053: a demo set up before it has no such line, and would not start without it.
  grep -q '^SPIDY_DEPLOYMENT=' .env || { printf '\nSPIDY_DEPLOYMENT=judge_demo\n' >> .env; echo "Added SPIDY_DEPLOYMENT=judge_demo to .env"; }
  DOMAIN=$(sed -n 's/^SPIDY_DOMAIN=//p' .env)
  [ -z "${1:-}" ] || [ "$1" = "$DOMAIN" ] || die ".env is for $DOMAIN. Edit SPIDY_DOMAIN in .env to change it."
else
  DEFAULT=$(hostname -f 2>/dev/null || hostname)
  [[ "$DEFAULT" =~ ^srv[0-9]+$ ]] && DEFAULT="$DEFAULT.hstgr.cloud"
  # Names under Hostinger's srvNNN name reach the server too; one of its own cannot clash with another site.
  [ "$MODE" = own ] || DEFAULT="spidy.$DEFAULT"
  DOMAIN=${1:-}
  if [ -z "$DOMAIN" ]; then
    read -rp "Address for the demo, without https:// [$DEFAULT]: " DOMAIN
    DOMAIN=${DOMAIN:-$DEFAULT}
  fi
fi
[[ "$DOMAIN" =~ ^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ ]] || die "'$DOMAIN' is not a full address such as demo.example.com"

if [ "$MODE" = shared ]; then
  # Nginx answers an unknown name (such as the bare IP) with the first site it reads, so SPIDY's comes last:
  # after zzz-spidy-business.conf too. OLD_SITE is the name used until 29 Dec 2026, which that file came after.
  SITE=/etc/nginx/conf.d/zzzz-spidy-demo.conf
  ! grep -qE '^[[:space:]]*include[[:space:]]+/etc/nginx/sites-enabled/\*;' /etc/nginx/nginx.conf \
    || SITE=/etc/nginx/sites-enabled/zzzz-spidy-demo.conf
  OLD_SITE=${SITE/zzzz-/zz-}
  TAKEN=$(grep -RlE "server_name[^;]*[[:space:]]${DOMAIN//./\\.}[[:space:];]" /etc/nginx/conf.d /etc/nginx/sites-enabled 2>/dev/null \
    | grep -vxF -e "$SITE" -e "$OLD_SITE" || true)
  [ -z "$TAKEN" ] || die "another Nginx site already uses $DOMAIN ($TAKEN). Choose another address."
fi

say "Checking that $DOMAIN points at this server"
MY_IP=$(curl -4fsS --max-time 10 https://api.ipify.org || true)
PUBLIC_IP=$(curl -fsS --max-time 10 -H 'accept: application/dns-json' \
  "https://cloudflare-dns.com/dns-query?name=$DOMAIN&type=A" | grep -oE '"data":"[0-9.]+"' | head -1 | grep -oE '[0-9.]+' || true)
echo "this server: ${MY_IP:-unknown}   $DOMAIN: ${PUBLIC_IP:-no address}"
[ -n "$MY_IP" ] && [ "$PUBLIC_IP" = "$MY_IP" ] \
  || die "$DOMAIN does not point here yet. Add an A record to ${MY_IP:-this server}, wait a few minutes, and run this again."

# ---- settings and secrets
if [ ! -f .env ]; then
  read -rsp "Gemini API key for this demo only (nothing shows as you paste): " KEY; echo
  [ ${#KEY} -ge 20 ] || die "that does not look like a Gemini key"
  secret() { openssl rand -base64 48 | tr -d '/+=\n'; }
  ( umask 077
    cat > .env <<EOF
SPIDY_DOMAIN=$DOMAIN
POSTGRES_PASSWORD=$(secret)
SPIDY_DB_PASSWORD=$(secret)
SPIDY_JWT_SECRET=$(secret)
SPIDY_DATA_KEY=$(secret)
GEMINI_API_KEY=$KEY
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODEL=gemini-3-flash-preview
SPIDY_INTEGRITY_VERIFIER=dev
# The judge demo (ADR 0048), with low AI limits: anyone with the link gets a demo family.
SPIDY_DEPLOYMENT=judge_demo
SPIDY_DEMO_MODE=true
EXPO_PUBLIC_SPIDY_DEMO=1
SPIDY_DEMO_HOURS=24
SPIDY_DEMO_STARTS_PER_HOUR=30
SPIDY_DEMO_MAX_RUNNING=200
SPIDY_AI_REQUESTS_PER_HOUR=40
SPIDY_AI_MONTHLY_ACTIONS=50
SPIDY_AI_MONTHLY_BUDGET_USD=0.30
SPIDY_AI_DAILY_BUDGET_USD=5
EOF
  )
  unset KEY
  echo "Wrote .env (readable by root only)."
fi
if [ "$MODE" = shared ] && ! grep -q '^SPIDY_LOCAL_PORT=' .env; then
  for PORT in $(seq 18080 18180); do
    [ -n "$(ss -ltnH "sport = :$PORT")" ] || break
  done
  echo "SPIDY_LOCAL_PORT=$PORT" >> .env
fi

# The web export needs about 3 GB; without that much free, a swap file keeps the build (and any other app
# on the server) from being killed.
SWAP=/swapfile
[ ! -f "$SWAP" ] || SWAP=/swapfile-spidy
if [ "$(awk '/MemAvailable|SwapFree/ {s+=$2} END {print int(s/1024)}' /proc/meminfo)" -lt 5000 ] && [ ! -f "$SWAP" ]; then
  say "Adding a 4 GB swap file"
  fallocate -l 4G "$SWAP" && chmod 600 "$SWAP" && mkswap "$SWAP" >/dev/null && swapon "$SWAP"
  echo "$SWAP none swap sw 0 0" >> /etc/fstab
fi

# ---- build and start
say "Building and starting (the first time takes about 5 to 15 minutes)"
if [ "$MODE" = own ]; then
  if command -v ufw >/dev/null; then
    ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw --force enable >/dev/null
  fi
  "${COMPOSE[@]}" up -d --build
else
  "${COMPOSE[@]}" up -d --build db app   # not caddy: Nginx has the ports
  PORT=$(sed -n 's/^SPIDY_LOCAL_PORT=//p' .env)
  for _ in $(seq 60); do
    curl -fsS --max-time 3 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && LOCAL=1 && break
    sleep 3
  done
  if [ -z "${LOCAL:-}" ]; then
    "${COMPOSE[@]}" logs --tail 40 app
    die "SPIDY did not start; its last log lines are above. Your other sites were not touched."
  fi

  # Reads SPIDY's own site from stdin; takes it away again if Nginx does not accept it.
  put_site() {
    rm -f "$OLD_SITE"
    sed -e "s#@DOMAIN@#$DOMAIN#g" -e "s#@PORT@#$PORT#g" > "$SITE"
    if ! nginx -t 2>/tmp/spidy-nginx.txt; then
      cat /tmp/spidy-nginx.txt
      rm -f "$SITE"
      die "Nginx refused SPIDY's site, so it was removed. Your other sites were not touched."
    fi
    local after
    after=$(nginx -T 2>/dev/null | awk -v site="# configuration file $SITE:" \
      '$0 == site {on=1; file=""; next} /^# configuration file / {file=$4} on && file && /^[^#]*(^|[[:space:];{])listen[[:space:]]/ {print file}')
    if [ -n "$after" ]; then
      rm -f "$SITE"
      die "Nginx reads other sites after SPIDY's, which could change what they answer. SPIDY's site was removed."
    fi
    systemctl reload nginx
  }

  if [ ! -f "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" ]; then
    say "Getting a certificate for $DOMAIN"
    mkdir -p /var/www/spidy-acme
    put_site <<'EOF'
# SPIDY judge demo (deploy/hostinger/judge-demo.sh). To remove it: delete this file and reload Nginx.
server {
    listen 80;
    listen [::]:80;
    server_name @DOMAIN@;
    location /.well-known/acme-challenge/ { root /var/www/spidy-acme; }
    location / { return 404; }
}
EOF
    if ! certbot certonly --webroot -w /var/www/spidy-acme -d "$DOMAIN" --non-interactive --agree-tos \
        --register-unsafely-without-email --deploy-hook "systemctl reload nginx"; then
      rm -f "$SITE"
      systemctl reload nginx
      die "no certificate was given (the reason is above). SPIDY's site was removed; your other sites were not touched."
    fi
  fi
  put_site <<'EOF'
# SPIDY judge demo (deploy/hostinger/judge-demo.sh). To remove it: delete this file and reload Nginx.
server {
    listen 80;
    listen [::]:80;
    server_name @DOMAIN@;
    location /.well-known/acme-challenge/ { root /var/www/spidy-acme; }
    location / { return 301 https://$host$request_uri; }
}
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name @DOMAIN@;
    ssl_certificate /etc/letsencrypt/live/@DOMAIN@/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/@DOMAIN@/privkey.pem;
    client_max_body_size 25m;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;
    # Live voice (ADR 0056): the one path that upgrades to a WebSocket.
    location = /api/v1/me/voice/live/socket {
        proxy_pass http://127.0.0.1:@PORT@;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 1900s;
        proxy_send_timeout 1900s;
    }
    location / {
        proxy_pass http://127.0.0.1:@PORT@;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        # The visitor's own address, never one they send: the demo-start limit counts by it.
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_buffering off;  # SPIDY's live steps arrive as they happen
        proxy_read_timeout 600s;
    }
}
EOF
fi

# ---- check it
say "Waiting for https://$DOMAIN"
for _ in $(seq 60); do
  curl -fsS --max-time 5 "https://$DOMAIN/health" 2>/dev/null | grep -q '"product":"personal"' && UP=1 && break
  sleep 5
done
if [ -z "${UP:-}" ]; then
  "${COMPOSE[@]}" ps
  "${COMPOSE[@]}" logs --tail 30
  die "the site did not answer. The last log lines are above."
fi

say "Checking it as a judge would"
FAILED=0
check() { if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1 (got $2, expected $3)"; FAILED=1; fi; }
check "the page opens" "$(curl -s -o /dev/null -w '%{http_code}' "https://$DOMAIN/")" 200
check "a demo family starts with no sign-in" \
  "$(curl -s -o /dev/null -w '%{http_code}' -X POST "https://$DOMAIN/api/v1/demo/start")" 201
check "the database applies row security to the app" \
  "$("${COMPOSE[@]}" exec -T db psql -U postgres -tAc "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'spidy'")" f
check "SPIDY starts again after a reboot" \
  "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$("${COMPOSE[@]}" ps -q app)")" unless-stopped
[ "$FAILED" = 0 ] || die "a check failed. See: cd $PWD && ${COMPOSE[*]} logs --tail 50 app"

say "Ready: https://$DOMAIN"
echo "Open it in a private window: it must land on the Haddad family with no sign-in."
echo "Then ask SPIDY one question: that is the only check of the Gemini key."
