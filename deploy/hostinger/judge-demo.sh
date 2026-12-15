#!/usr/bin/env bash
# Sets up the public judge demo on a Hostinger VPS (ADR 0048): no sign-in, the synthetic family only.
#   sudo bash judge-demo.sh                     # asks for the address and the Gemini key
#   sudo bash judge-demo.sh demo.example.com    # the address given
# Run it again after new code is copied: it keeps .env (and its secrets) and rebuilds.
# Never put a real family's data on this server.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run it as root (sudo bash judge-demo.sh)"
command -v docker >/dev/null || die "Docker is missing: in hPanel choose the operating system 'Ubuntu 24.04 with Docker'"
docker compose version >/dev/null 2>&1 || die "the Docker Compose plugin is missing (apt-get install docker-compose-plugin)"
docker info >/dev/null 2>&1 || die "Docker is installed but not running (systemctl start docker)"

if [ -f .env ]; then
  say "Using the .env already here"
  grep -q '^SPIDY_DEMO_MODE=true$' .env || die ".env is not a judge demo (SPIDY_DEMO_MODE is not true). Not touching it."
  DOMAIN=$(sed -n 's/^SPIDY_DOMAIN=//p' .env)
  [ -z "${1:-}" ] || [ "$1" = "$DOMAIN" ] || die ".env is for $DOMAIN. Edit SPIDY_DOMAIN in .env to change it."
else
  DEFAULT=$(hostname -f 2>/dev/null || hostname)
  DOMAIN=${1:-}
  if [ -z "$DOMAIN" ]; then
    read -rp "Address for the demo, without https:// [$DEFAULT]: " DOMAIN
    DOMAIN=${DOMAIN:-$DEFAULT}
  fi
fi
[[ "$DOMAIN" =~ ^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ ]] || die "'$DOMAIN' is not a full address such as demo.example.com"

say "Checking that $DOMAIN points at this server"
MY_IP=$(curl -4fsS --max-time 10 https://api.ipify.org || true)
DNS_IP=$(getent ahostsv4 "$DOMAIN" | awk 'NR==1 {print $1}' || true)
# The server's own name can resolve to itself through /etc/hosts, so ask a public resolver too.
PUBLIC_IP=$(curl -fsS --max-time 10 -H 'accept: application/dns-json' \
  "https://cloudflare-dns.com/dns-query?name=$DOMAIN&type=A" | grep -oE '"data":"[0-9.]+"' | head -1 | grep -oE '[0-9.]+' || true)
echo "this server: ${MY_IP:-unknown}   $DOMAIN: ${PUBLIC_IP:-${DNS_IP:-no address}}"
[ -n "$MY_IP" ] && [ "$PUBLIC_IP" = "$MY_IP" ] || die "$DOMAIN does not point here yet. Add an A record to ${MY_IP:-this server}, wait a few minutes, and run this again."

if [ ! -f .env ]; then
  read -rsp "Gemini API key for this demo only (nothing shows as you paste): " KEY; echo
  [ ${#KEY} -ge 20 ] || die "that does not look like a Gemini key"
  secret() { openssl rand -base64 48 | tr -d '/+=\n'; }
  umask 077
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
SPIDY_DEMO_MODE=true
EXPO_PUBLIC_SPIDY_DEMO=1
SPIDY_DEMO_HOURS=24
SPIDY_DEMO_STARTS_PER_HOUR=30
SPIDY_DEMO_MAX_RUNNING=200
SPIDY_AI_REQUESTS_PER_HOUR=20
SPIDY_AI_MONTHLY_ACTIONS=25
SPIDY_AI_MONTHLY_BUDGET_USD=0.25
EOF
  unset KEY
  echo "Wrote .env (readable by root only)."
fi

# The web export needs about 3 GB; a small VPS gets a swap file so the build is not killed.
if [ "$(awk '/MemTotal|SwapTotal/ {s+=$2} END {print int(s/1024)}' /proc/meminfo)" -lt 5000 ] && [ ! -f /swapfile ]; then
  say "Adding a 4 GB swap file"
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

if command -v ufw >/dev/null; then
  say "Opening only SSH, HTTP and HTTPS"
  ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw --force enable >/dev/null
fi

say "Building and starting (the first time takes about 5 to 15 minutes)"
docker compose up -d --build

say "Waiting for https://$DOMAIN"
for _ in $(seq 60); do
  curl -fsS --max-time 5 "https://$DOMAIN/health" >/dev/null 2>&1 && UP=1 && break
  sleep 5
done
if [ -z "${UP:-}" ]; then
  docker compose ps
  docker compose logs --tail 30 app caddy
  die "the site did not answer. The last log lines are above."
fi

say "Checking it as a judge would"
FAILED=0
check() { if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1 (got $2, expected $3)"; FAILED=1; fi; }
check "the page opens" "$(curl -s -o /dev/null -w '%{http_code}' "https://$DOMAIN/")" 200
check "a demo family starts with no sign-in" \
  "$(curl -s -o /dev/null -w '%{http_code}' -X POST "https://$DOMAIN/api/v1/demo/start")" 201
check "the database applies row security to the app" \
  "$(docker compose exec -T db psql -U postgres -tAc "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'spidy'")" f
check "the server restarts by itself after a reboot" \
  "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$(docker compose ps -q app)")" unless-stopped
[ "$FAILED" = 0 ] || die "a check failed. See: docker compose logs --tail 50 app"

say "Ready: https://$DOMAIN"
echo "Open it in a private window: it must land on the Haddad family with no sign-in."
echo "Then ask SPIDY one question: that is the only check of the Gemini key."
