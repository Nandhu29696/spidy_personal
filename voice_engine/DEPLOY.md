# Deploying SPIDY Voice on a VPS and connecting SPIDY

## Which VPS

| Engine you serve | VPS |
|---|---|
| Piper (trained voice) | **CPU is enough.** 2 vCPU and 4 GB RAM is a reasonable start (Assumption). Ubuntu 22.04 or 24.04 |
| ElevenLabs | Any small VPS. It only forwards requests |
| XTTS / Chatterbox | An NVIDIA GPU VPS for usable speed. They run on CPU, but slowly |

**Location.** Recordings and voices are personal data. If SPIDY's users are in the UAE, a VPS in the UAE avoids a cross-border transfer. If the VPS is elsewhere, set `SPIDY_VOICE_ENGINE_CROSS_BORDER=true` in SPIDY so the app can say so.

## Option A: Docker (recommended)

1. **On the VPS:**
   ```bash
   git clone <your spidy_personal repo> && cd spidy_personal/voice_engine
   bash deploy/setup-vps.sh            # Docker, firewall (22/80/443), data/ owner-only, .env with a new token
   nano .env                           # set VOICE_DOMAIN=voice.yourdomain.com and ENGINE=piper (or xtts|chatterbox|elevenlabs)
   ```
2. **DNS.** Point an **A record** for `voice.yourdomain.com` at the VPS IP. Caddy fetches the HTTPS certificate automatically.
3. **Copy the speaker data** from the machine where you prepared or trained it. It contains consent, dataset and voices:
   ```bash
   rsync -av data/ user@vps:~/spidy_personal/voice_engine/data/
   ```
4. **Start the stack:**
   ```bash
   docker compose up -d --build
   docker compose logs -f voice
   curl https://voice.yourdomain.com/health
   ```
5. **Run CLI commands inside the container.** The data folder is mounted at /data:
   ```bash
   docker compose run --rm voice python -m spidy_voice voice list
   docker compose run --rm voice python -m spidy_voice consent revoke --speaker her
   ```

**GPU VPS:**
1. Install the NVIDIA driver and `nvidia-container-toolkit`.
2. Set `ENGINE=xtts` (or chatterbox).
3. Run:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
   ```

## Option B: no Docker (systemd)

```bash
sudo useradd --system --home /opt/spidy-voice spidyvoice
sudo mkdir -p /opt/spidy-voice && sudo cp -r spidy_voice requirements*.txt .env.example deploy /opt/spidy-voice/
cd /opt/spidy-voice && sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt -r requirements-prep.txt -r requirements-piper.txt
sudo cp .env.example .env && sudo nano .env && sudo chmod 600 .env
sudo mkdir -p data && sudo chown -R spidyvoice:spidyvoice /opt/spidy-voice && sudo chmod 700 data
sudo cp deploy/spidy-voice.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now spidy-voice
```

Then put Caddy in front: `sudo apt install caddy`, with a Caddyfile containing `voice.yourdomain.com { reverse_proxy 127.0.0.1:8020 }`.

## Connect SPIDY's backend

Set these in the SPIDY Personal backend's environment: Render, or `backend/.env` locally.

```
SPIDY_VOICE_ENABLED=true
SPIDY_VOICE_PROVIDER=selfhosted
SPIDY_VOICE_ENGINE_URL=https://voice.yourdomain.com
SPIDY_VOICE_ENGINE_TOKEN=<the VOICE_API_TOKEN from the VPS .env>
SPIDY_VOICE_ENGINE_VOICE=her
SPIDY_VOICE_ENGINE_LANGUAGE=en
SPIDY_VOICE_ENGINE_USERS=your-spidy-login@email.com
SPIDY_VOICE_ENGINE_REGION=uae            # where the VPS is
SPIDY_VOICE_ENGINE_CROSS_BORDER=false    # true if the VPS is outside the UAE
# SPIDY_VOICE_STORE_DIR=/var/spidy-voice # only for the in-app recording studio (V1/V2); speaking does not need it
```

**Checks:**
- In production SPIDY refuses to start unless the URL is `https://` and the token and voice are set.
- The token only lives on the backend. The app never sees it.
- **Only the accounts in `SPIDY_VOICE_ENGINE_USERS` get the personal voice.** Everyone else hears the device voice.

**How the app uses it:**
- `speakReply(client, messageId, text)` in `app/src/home/voice.ts` calls `POST /api/v1/me/voice/speak` with a reply's id.
- The backend asks the voice server for that reply's text and returns the audio, labelled "AI voice".
- On the web the app plays it. On phones, and whenever the voice is unavailable, the app uses the device voice.

## Train her voice from the app (optional, ADR 0052)

Instead of the CLI, she can record her consent and her takes in SPIDY, and you start training from the
Personal voice card in More.

1. On the VPS, add to `.env` and restart:
   ```
   VOICE_REMOTE_TRAINING=true
   VOICE_ADMIN_TOKEN=<a NEW secret: python -m spidy_voice token>   # never the same as VOICE_API_TOKEN
   # required (default): her consent recording must pass the Whisper check, so install faster-whisper
   ```
   The Docker image already installs faster-whisper (`requirements-prep.txt`); build it with the engine you want to offer.
   The card only offers what the server can run: XTTS needs `COQUI_TOS_AGREED=1`; ElevenLabs needs
   `ELEVENLABS_API_KEY`; fine-tuning (XTTS, Piper) needs an NVIDIA GPU, and Piper also needs
   `VOICE_PIPER_TRAIN_PYTHON` and `VOICE_PIPER_BASE_CKPT`.
2. In SPIDY's backend, add `SPIDY_VOICE_ENGINE_ADMIN_TOKEN=<that admin token>`. `SPIDY_VOICE_ENGINE_VOICE`
   is then optional: the voice you choose in the app reads your replies.
3. In the app, open More → Personal voice → "Another person's voice" → Add a voice:
   - she types nothing; you type her name, and **she reads the consent line aloud** into the microphone;
   - the voice server transcribes it and refuses it unless it matches the line;
   - you tick that she agreed and that it is her own voice (and accept the transfer if the VPS is
     outside the UAE);
   - she records takes (the English script lines, or free speech in Tamil or Hindi);
   - pick a way to train, start it, and the card follows the job; then play a sample and choose
     "Use for replies".
4. "Remove" withdraws her consent on the voice server and deletes every file of hers there at once.

**What the admin API refuses:** anything without the admin token (401); everything when
`VOICE_REMOTE_TRAINING` is off (404); recordings for a speaker without consent in force (403);
a training route the server cannot run (409, with the reason); a second job for the same speaker (409).
Jobs run one at a time in a worker on the voice server; each step is a CLI subprocess with its log in
`data/jobs/<id>.log`. A job left running when the server restarts is marked failed: start it again.

## Operating it

- **Rotate the tokens:** the same steps for `VOICE_ADMIN_TOKEN` and `SPIDY_VOICE_ENGINE_ADMIN_TOKEN`.
- **Rotate the token:**
  1. Run `python -m spidy_voice token`.
  2. Update the VPS `.env` and SPIDY's `SPIDY_VOICE_ENGINE_TOKEN`.
  3. Restart both.
- **Audit:** `data/audit.jsonl` lists each request: time, voice, character count, audio length and duration. It never stores the text.
- **Backups:** `data/` holds her recordings and consent. Back it up encrypted, or not at all. The VPS disk should be encrypted, or the provider's at-rest encryption on.
- **Updates:** `git pull && docker compose up -d --build`.
- **Stop her voice now:** `docker compose run --rm voice python -m spidy_voice consent revoke --speaker her`.
