# 0051. A self-hosted voice engine for an authorised speaker, and speaking SPIDY's replies

- **Status:** Accepted (14 Dec 2026), on the user's instruction: "do a setup to train only voice and give all option to train model with my girl voice … I'll deploy it in vps and that AI voice should speak my girl voice based on training".
- **Relates to:** ADR 0025 (D-V1, D-V2, D-V3), ADR 0041 (V1), ADR 0042 (V2). This ADR adds the V5 slice "speaking replies" for a self-hosted provider.

## Context

**What ADR 0025 decided:**
- ElevenLabs first, with self-hosted Chatterbox as the tested alternative.
- Only the account owner's own voice.
- No real voice before the data gate (W59).

**What the user now wants:**
- To clone a different, consenting speaker: the user's partner.
- To train and serve that voice on a VPS the user controls.
- SPIDY's replies spoken in her voice.

**What the research found (14 Dec 2026, sources in `voice_engine/README.md`):**
- XTTS-v2 weights are non-commercial, with no Tamil.
- Chatterbox is MIT-licensed, no longer maintained upstream, with no Tamil.
- Piper (GPL-3.0) is the one self-hosted engine confirmed to handle Tamil and to run fast on CPU. Its voices inherit the licence of their base checkpoint.
- ElevenLabs IVC accepts another person's voice with her explicit consent. PVC only lets a speaker clone her own voice.
- OpenAI and Azure custom voices are gated.

## Decision

1. **A separate engine.** `voice_engine/` (SPIDY Voice) is a separate, self-hosted service with its own CLI and HTTP API. It offers four engines behind one interface: Piper, XTTS-v2, Chatterbox and ElevenLabs IVC, plus a fake engine for tests.
   - Each engine is an optional install. One Docker image is built per engine.
   - Recommended path: zero-shot to try a voice, then a Piper fine-tune on a GPU, served from a CPU VPS.
2. **Speaker consent lives with the voice.** It is recorded on the engine, not in SPIDY.
   - The speaker records herself reading a consent line. It is transcribed and must match.
   - Every voice is pinned to that record's hash.
   - Revoking stops every voice of hers at once.
   - Voices are built only with the CLI on the server. The HTTP API cannot upload audio or create voices, so it cannot be used as an open cloning service.
3. **SPIDY gets a `selfhosted` provider** (`app/voice/selfhosted.py`) and `GET`/`POST /me/voice/speak` (`app/voice/speak.py`):
   - **Message ids only.** It speaks SPIDY's own replies by message id, never free text. It refuses replies that parrot the user (the ADR 0025 rule).
   - **An allowlist.** Only accounts listed in `SPIDY_VOICE_ENGINE_USERS` can use it.
   - **The token stays on the backend.** Production requires `https://`.
   - **Labelled audio.** The audio is labelled "AI voice", and the voice server must send `X-AI-Generated: true`.
   - **Format.** The audio comes back base64 in JSON (DIS-19).
4. **Supersedes part of D-V2.** The user's instruction supersedes D-V2's "no real voice before the data gate" for this self-hosted path only, with the speaker's recorded consent. The ElevenLabs path also sends her recordings to the US, so it needs her agreement to that as well; the docs say so.
5. **The in-app studio stays as built.** The V1/V2 studio (account-owner consent, takes, quality) is unchanged and is not connected to the engine yet.

## Consequences

- **The engine's guarantees are its own.** SPIDY's own consent tables do not cover the engine speaker. The engine's consent record and audit log are the evidence.
- **Counsel review (W41) still applies.** The consent wording is a draft, and voice is biometric data under the PDPL.
- **Phones use the device voice for now.** The app's `speakReply()` plays the personal voice on the web. Phones fall back to the device voice until an audio module is added in a development build. No chat screen calls `speakReply()` yet: `Chat.tsx` had uncommitted edits from other work, so the play button is left for when that work is committed.
- **Not verified:**
  - any real person's voice;
  - XTTS, Chatterbox or ElevenLabs synthesis;
  - training on a GPU;
  - the Docker build;
  - a real VPS deploy;
  - Tamil quality.
  
  Verified: unit tests, a Whisper consent check and dataset preparation on a synthetic voice, a stock Piper model through the live server and SPIDY's provider, and revocation returning 403.
