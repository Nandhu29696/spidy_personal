# 0052. Training a consenting speaker's voice from the app

- **Status:** Accepted (14 Dec 2026), on the user's instruction: "yes build the in-app voice training now".
- **Relates to:** ADR 0051 (self-hosted voice engine, speaking replies), ADR 0025 (D-V2), ADR 0041 and 0042
  (the owner's own voice, V1 and V2). This ADR is the V3 "training" slice, for the ADR 0051 path only.

## Context

ADR 0051 built the voice server, but a voice could only be made there with its CLI. The user asked whether
training is available in the app and then asked for it. The in-app studio from V1 and V2 records the
account owner's **own** voice and checks the typed name against the account holder, so it cannot be used
for another person: her voice, her consent.

## Decision

1. **The voice server gets an admin API** (`voice_engine/spidy_voice/admin.py`, `jobs.py`).
   - Off unless `VOICE_REMOTE_TRAINING=true`; then every route answers 404, so the server does not reveal it.
   - Its own secret, `VOICE_ADMIN_TOKEN` (32+ characters). The server refuses to start if it equals
     `VOICE_API_TOKEN`, so the token that only speaks cannot train.
   - A speaker exists only after a recording of **her** reading the consent line passes the Whisper
     transcript check. `VOICE_CONSENT_CHECK=optional` skips the check and is for tests only.
   - Recordings are accepted only while her consent is in force. Revoking stops her job at once, and with
     `purge` deletes every file and voice of hers on the server.
   - Training runs as jobs, one at a time, each step a CLI subprocess (prepare → enough speech? → train →
     voice create → speak a test sentence). Routes are offered only when the server can run them, with
     the reason when it cannot (package missing, licence not accepted, no GPU, Piper not set up).
2. **SPIDY's backend drives it** (`backend/app/voice/engine_admin.py`, `speakers.py`, migration 0030).
   - `/me/voice/speakers` routes, the caller's own, writes device-signed. Off unless the personal voice is
     on, the account is in `SPIDY_VOICE_ENGINE_USERS` and `SPIDY_VOICE_ENGINE_ADMIN_TOKEN` is set.
   - The owner attests that she agreed and that the recording is her own voice; if the server is outside
     the UAE, the owner must accept that transfer.
   - Takes are analysed in SPIDY first; only accepted ones are forwarded. **SPIDY keeps no audio of hers**:
     only each take's hash and length (`voice_speaker_takes`) and the speaker record (`voice_speakers`),
     both with forced RLS on PostgreSQL.
   - Removing a speaker revokes and purges on the voice server, deletes the take rows, and keeps a
     tombstone without her full name.
   - The speaker chosen with "Use for replies" is the voice `POST /me/voice/speak` uses; otherwise
     `SPIDY_VOICE_ENGINE_VOICE`.
3. **The app** adds "Another person's voice" to the Personal voice card (`SpeakerVoices.tsx`): add a speaker
   with her consent recording, record takes (the English script, or free speech in Tamil or Hindi), pick a
   route, follow the job, play a sample, use it for replies, remove it. Strings in English and Arabic.
4. **Mock in development and tests:** with `SPIDY_VOICE_PROVIDER=fake`, `FakeEngineAdmin` stands in for the
   voice server and says so in the card.

## Consequences

- Her recordings travel app → SPIDY backend → voice server, and rest only on the voice server.
- Fine-tuning still needs a GPU on the voice server; on a CPU VPS the card offers only zero-shot routes
  (and ElevenLabs if its key is set). Training from a separate GPU machine stays a CLI task (TRAINING.md).
- **Not built:** a play button on chat replies. The chat state in the app does not carry the server's
  message ids yet, and those files have other work in progress. Until then the card's "Play a sample" is
  the way to hear the voice in the app, and `speakReply()` is ready for the chat.
- **Not verified:** any real person's voice through this path; the Whisper consent check through the
  admin API (it reuses the CLI's check, which was verified with a synthetic voice under ADR 0051);
  GPU training jobs; phones (recording in the app is web-only until a development build).
