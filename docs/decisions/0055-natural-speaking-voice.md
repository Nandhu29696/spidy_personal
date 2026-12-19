# 0055. Natural voice, step 1: SPIDY's replies read by an AI voice

- **Status:** Accepted (19 Dec 2026). The user approved voice going to Google (Gemini) for natural voice
  ("yes, start natural voice").
- **Relates to:**
  - `docs/programme/DUBAI_DEMO_PLAN.md` (feature 2, Voice AI);
  - ADR 0030 (model gateway and meter);
  - ADR 0051 (personal voice) and ADR 0052 (in-app speaker voice training);
  - the AI switch (`cross_border_model_calls`).

## Context

SPIDY reads its replies with the device's speech engine. On most browsers that voice sounds robotic,
especially in Arabic. The Dubai demo needs SPIDY to sound natural.

The post-demo security brief keeps *voice data* off until consent, storage and access checks are done.
Voice data means recordings of a person. Reading SPIDY's own text aloud records no one.

Gemini has text-to-speech models on the project's key. A live check on 19 Dec used `gemini-3.8-flash-tts`
and `gemini-3.8-flash-lite-tts` with the voice "Kore". Both returned clear English and Arabic audio
(WAV, 24 kHz, mono, 16-bit) in about 3–4 seconds per sentence.

## Decision

Natural voice comes in two steps. **This record covers step 1 only.**

1. **What leaves the server:** only the text of one of SPIDY's own replies, sent to Google's TTS model.
   The family's own voice is never sent or recorded. Listening stays as before, with the browser's speech
   recognition, and goes through the same typed-chat path (guard, tools, approvals, meter).
2. **What the app can ask for:** `POST /me/voice/natural` takes a message id, never free text. The id must
   name a reply from SPIDY in the caller's own conversations; anything else gets 404. So the route cannot
   be used to make SPIDY's voice say arbitrary words.
3. **The same rules as chat:**
   - The AI switch must be on (403 `ai_consent_off`). This is checked for a replay too.
   - A new reading counts against the monthly AI allowance (429 `quota_exceeded`) and the hourly AI limit.
   - It is metered as usage kind `speech`, with the message id as the action id. Migration 0032 allows that
     kind.
4. **Replays:** the last 32 readings are kept in the server's memory only, so pressing "read aloud" again
   isn't billed twice. Nothing is written to disk, and a restart clears them.
5. **Off by default:** `SPIDY_SPEECH_PROVIDER=off`. Set it to `gemini` to turn it on. The model and voice are
   settings (`SPIDY_SPEECH_MODEL`, default `gemini-3.8-flash-lite-tts`; `SPIDY_SPEECH_VOICE`, default
   `Kore`).
6. **In the app** (web), a reply is read:
   - in the personal voice, when the account has one (ADR 0051);
   - else in the natural voice, when it is on, and the chat says "Read by SPIDY's AI voice";
   - else in the device voice, as before.

   If the natural voice is refused, takes more than 10 seconds, or the browser blocks playback, the device
   voice reads instead. Home's automatic read-aloud uses the same order. Phones keep the device voice until
   the app has a native audio player.
7. **Labelled as AI:** every answer from the route says `ai_generated: true` and the label "AI voice".
8. **When Google refuses** (added 19 Dec 2026, after the public demo hit Google's free limit for voice):
   - The route no longer waits and retries the same model, which made each refused reading take about
     8 seconds. It tries a second model once instead: `SPIDY_SPEECH_FALLBACK_MODEL`, default
     `gemini-3.8-flash-tts`. Empty, or the same as `SPIDY_SPEECH_MODEL`, means no second model.
   - When every model is refused (Google's 429 or 503), the natural voice pauses for 5 minutes for the whole
     server. During the pause a reading is refused at once with `503 voice_paused` and a `Retry-After`
     header, and Google is not asked. Replays from memory still work.
   - The app remembers the pause and reads replies in the device voice straight away until it ends.
   - Other failures (a fault, no audio) do not pause the voice; the next reading asks Google again.
   - A refused call is not metered.

## Consequences

- SPIDY sounds natural on the web in English and Arabic, without any recording of the family.
- Each new reading is a paid model call. The TTS models are not in SPIDY's price list yet. Until Google's
  prices are added, the meter records them at the highest price in SPIDY's list and marks them
  `price_known=false`. That cost is a placeholder: Google's real price for audio may be higher or lower.
- The reading starts about 3–4 seconds after the reply. Step 2 removes most of that wait.
- **Not built yet, step 2: live two-way conversation** with a Gemini Live model. Audio would stream through
  SPIDY's backend over a WebSocket, so the key never reaches the browser and the guard, tools and approvals
  still apply to what is said. It sends the family's voice to Google, so it needs its own record and the
  brief's voice-data checks before it is turned on.
