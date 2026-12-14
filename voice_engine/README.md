# SPIDY Voice

Train or clone **one consenting speaker's voice** and serve it to SPIDY, so SPIDY reads its replies in that voice.
You run it on your own VPS. SPIDY's backend calls it over HTTPS with a secret token.

```
recordings ──► consent ──► prepare ──► (train on a GPU) ──► voice ──► server (VPS) ──► SPIDY backend ──► app plays reply
```

- [TRAINING.md](TRAINING.md): how to record, prepare and train, for every engine
- [DEPLOY.md](DEPLOY.md): putting the server on a VPS and connecting SPIDY

## Choose an engine

Each engine has different trade-offs. You can build more than one voice and compare them by ear.

The facts below were checked on 14 Dec 2026 against each project's own pages. Re-check the licences before any commercial use.

| Engine | How it learns the voice | Languages | Runs on a CPU VPS? | Commercial use | Data leaves your server? |
|---|---|---|---|---|---|
| **Piper** | Fine-tune training on a GPU (hours). Then it runs fast on CPU | English, **Tamil**, Hindi and more (espeak-ng) | **Yes, fast** | Code is GPL-3.0. The voice inherits the licence of the base checkpoint, so use a CC0 or CC-BY base | No |
| **XTTS-v2** | Zero-shot from 3–10 s clips, **or** fine-tune on a GPU | 17 incl. English, Hindi. **No Tamil** | Slow (seconds per sentence) | **No**: the model weights are non-commercial (CPML) | No |
| **Chatterbox** | Zero-shot from one ~10 s clip. No official fine-tuning | English; multilingual model has 23 incl. Hindi. **No Tamil** | Slow, except the small English "nano" model | Yes (MIT). Every output is watermarked. Upstream is no longer maintained | No |
| **ElevenLabs** (instant clone) | Upload 1–2 min of clips | Many, incl. **Tamil**, Hindi | Yes (it is an API) | Yes, on paid plans (Starter at USD 6/month and above) | **Yes**: recordings and voice are stored by ElevenLabs (US) |
| fake | A tone, for tests | | | | |

**Recommendation for the best real result on a CPU VPS:**
1. **This week:** try a **zero-shot** voice to hear what her voice sounds like with very little data. Use XTTS or Chatterbox on your PC or a GPU, or ElevenLabs if she agrees to her recordings going to them.
2. **For the voice you keep:** record **1–2 hours** of her speech. Fine-tune **Piper** on a rented GPU for a few hours. Serve it from a cheap CPU VPS. It is fast, private, works in Tamil, and has no per-use cost.

Not included:
- **ElevenLabs professional cloning:** it only allows the speaker to clone *her own* voice on *her own* account and share it.
- **OpenAI and Azure custom voices:** both are gated (sales or Limited Access approval).
- **F5-TTS:** its weights are non-commercial, with no Tamil.
- **GPT-SoVITS:** no Tamil or Hindi.

## Consent comes first (built in, not optional)

Nothing can be prepared, trained or spoken until the speaker has recorded her own consent:
- `consent create` keeps her recording reading the consent line, with a hash.
- Whisper checks that the recording actually says the line.
- Every voice is pinned to that consent record.
- `consent revoke` stops all of her voices at once (the server returns 403 from then on).

Other safeguards:
- Voices are only built with the CLI on the server. Audio can never be uploaded through the API.
- Every API answer carries `X-AI-Generated: true`.
- The audit log records each request but never its text.
- SPIDY only speaks **its own replies** (by message id, never free text), and only for the accounts you list.

## Quick start (your PC or the VPS)

Install ffmpeg first. On Ubuntu, `sudo apt install ffmpeg espeak-ng`.

```bash
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-prep.txt
pip install -r requirements-piper.txt                 # and/or -xtts / -chatterbox (each best in its own venv)
cp .env.example .env && python -m spidy_voice token   # paste the token into VOICE_API_TOKEN in .env
python -m spidy_voice doctor                          # what is installed, CPU or GPU

python -m spidy_voice consent line   --full-name "Her Full Name" --owner "Your Name"
python -m spidy_voice consent create --speaker her --full-name "Her Full Name" --owner "Your Name" \
       --relationship partner --audio her_consent.wav
python -m spidy_voice prepare --speaker her --input ./her_recordings --language en   # or ta, hi
#   -> data/speakers/her/dataset/report.md tells you if there is enough clean speech for each route

# zero-shot (no training):
python -m spidy_voice voice create --name her-xtts --speaker her --engine xtts --languages en,hi
# or a trained Piper voice (see TRAINING.md):
python -m spidy_voice voice create --name her --speaker her --engine piper --onnx runs/her/en-her-medium.onnx \
       --base-checkpoint en_US-hfc_female-medium --base-licence "CC BY 4.0"

python -m spidy_voice say --voice her --text "Good morning. You have three tasks today." --out hello.mp3
python -m spidy_voice serve                           # http://127.0.0.1:8020 (test page at /)
```

## API

| Method | Path | Auth | What it does |
|---|---|---|---|
| GET | `/health` | none | `{"status":"ok","voices":N}` |
| GET | `/v1/voices` | Bearer | voices, their engine, languages, whether usable (consent in force), and licence note |
| POST | `/v1/tts` | Bearer | `{"voice","text","language":"en","speed":1.0,"format":"wav"\|"mp3"}` returns audio with `X-AI-Generated: true` |
| GET | `/` | none (token typed in the page) | a small test page to hear a voice |

**Admin API** (off unless `VOICE_REMOTE_TRAINING=true`; Bearer `VOICE_ADMIN_TOKEN`; used by SPIDY's backend to
train from the app, ADR 0052; see DEPLOY.md):

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/admin/capabilities` | training routes this server can run now (and why not), consent text |
| POST | `/v1/admin/speakers` | `{"speaker","full_name","owner","relationship","consent_wav_b64"}`: consent, Whisper-checked |
| GET | `/v1/admin/speakers/{s}` | consent state, recordings, voices, active job |
| POST / DELETE | `/v1/admin/speakers/{s}/recordings[/{name}]` | add (`{"name","wav_b64"}`) or delete one WAV take |
| POST | `/v1/admin/speakers/{s}/train` | `{"route","voice","language"}` returns 202 and a job |
| GET | `/v1/admin/jobs/{id}` | job state: queued, running (step), succeeded, failed, cancelled |
| POST | `/v1/admin/speakers/{s}/revoke` | `{"purge":true}` withdraws consent, stops jobs, deletes her files and voices |

**Errors:**
- 401: wrong or missing token
- 403: consent revoked or changed
- 404: unknown voice
- 413: text too long
- 422: language not supported by this voice
- 429: rate limit
- 503: engine not installed or its licence not accepted

## Status (14 Dec 2026)

**Verified on a CPU-only Windows PC:**
- The 27 unit tests pass (18 + 9 for the admin API). They use synthetic audio and a mock engine.
- The admin API was driven live by SPIDY's own backend client: speaker, 3 takes, a refused Piper route
  (not set up), a mock training job that succeeded, speech in the new voice, then revoke with purge,
  after which the voice was gone (404).
- An end-to-end run used Windows' synthetic "Zira" voice as the speaker:
  - the Whisper consent check passed the right clip and refused a wrong one;
  - prepare produced 8 clips and 80 s of speech;
  - a Piper voice from a **stock** pretrained model synthesized speech;
  - the live HTTP server answered; SPIDY's backend provider got MP3 back;
  - revoking consent turned every request into a 403.

**Not verified yet:**
- any real person's voice;
- XTTS, Chatterbox and ElevenLabs synthesis (packages not installed here, and XTTS needs you to accept its licence);
- XTTS and Piper training (needs an NVIDIA GPU);
- the Docker image build and a real VPS deploy;
- Tamil quality.
