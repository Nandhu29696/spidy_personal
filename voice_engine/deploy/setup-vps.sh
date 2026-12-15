#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 22.04/24.04 VPS for SPIDY Voice (Docker route).
# Run as a sudo user:  bash deploy/setup-vps.sh
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo ">> Installing Docker (official convenience script)"
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
  echo ">> Log out and back in (or run 'newgrp docker') so docker works without sudo."
fi

echo ">> Firewall: allow SSH, HTTP, HTTPS only"
sudo apt-get update -y
sudo apt-get install -y ufw
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable

if command -v nvidia-smi >/dev/null 2>&1; then
  echo ">> NVIDIA GPU found:"; nvidia-smi --query-gpu=name,memory.total --format=csv
  if ! dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
    echo ">> For GPU containers install nvidia-container-toolkit (see DEPLOY.md, GPU section)."
  fi
else
  echo ">> No NVIDIA GPU: use ENGINE=piper (fast on CPU) or elevenlabs; xtts/chatterbox on CPU are slow."
fi

mkdir -p data
chmod 700 data          # recordings and voices are personal data: owner-only
if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
  sed -i "s|^VOICE_API_TOKEN=.*|VOICE_API_TOKEN=${TOKEN}|" .env
  {
    echo "ENGINE=piper"
    echo "TORCH=cpu"
    echo "VOICE_DOMAIN="
  } >> .env
  echo ">> Created .env with a new VOICE_API_TOKEN. Set VOICE_DOMAIN and ENGINE in .env next."
fi
echo ">> Done. Next: point a DNS A record at this server, edit .env, then: docker compose up -d --build"
