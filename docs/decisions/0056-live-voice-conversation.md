# 0056. Natural voice, step 2: live two-way conversation with Gemini Live

- **Status:** Accepted (19 Dec 2026), on the user's instruction "start voice step 2 with Gemini Live". The user had
  already agreed that voice audio may go to Google (Gemini) for natural voice.
- **Relates to:**
  - ADR 0055 (step 1, replies read by an AI voice);
  - ADR 0016 (approvals bound to a payload hash);
  - ADR 0030 (model gateway, meter and allowance);
  - ADR 0034 (conversations);
  - the post-demo security brief ("voice data must remain disabled until its consent, encryption, storage, and
    access controls are validated");
  - `docs/programme/DUBAI_DEMO_PLAN.md` (feature 2).

## Context

Step 1 made SPIDY's replies sound natural, but talking is still one question at a time: the browser hears a
sentence, SPIDY thinks, then the reply is read about 3–4 seconds later. The Dubai demo needs a real conversation,
where the person speaks, SPIDY answers aloud at once, and the person can interrupt.

Gemini Live (`bidiGenerateContent` over a WebSocket) does this: it takes a stream of the person's audio, answers
with a stream of audio, transcribes both sides, and can call functions. A probe on 19 Dec with
`gemini-3.8-live` on the project's key confirmed all of it: it heard "What's the weather in Dubai today?", called
the weather function, and started answering about half a second after the question ended.

**This step sends the family's own voice to Google.** That is new: until now only typed text and SPIDY's own
replies left the server.

## Decision

1. **The person's audio goes through SPIDY's server, never straight from the browser to Google.**
   - The browser streams microphone audio (16 kHz, 16-bit mono) to `wss://…/api/v1/me/voice/live`. The server
     relays it to Gemini Live and relays the spoken answer (24 kHz) back.
   - The Gemini key never reaches the browser.
   - Every tool call comes back to the server, so SPIDY's own rules still decide what runs.
2. **Nothing is recorded.** Audio passes through the server's memory only. It is never written to disk, a
   database, a log or a trace. Only the two transcripts are kept, as text, as in typed chat (point 6).
3. **Who may use it: four checks, at the ticket and again when the socket opens.**
   - **Server switch:** `SPIDY_LIVE_VOICE=gemini` (off by default) and a Gemini key.
   - **AI switch:** "AI processing outside the UAE" (`cross_border_model_calls`) must be on.
   - **Voice consent:** the person's own **"Live voice"** consent (`voice`) must be granted. Unlike the AI switch,
     it is never assumed on, not even in local work or the judge demo. The person turns it on themselves; the
     app explains what it means first.
   - **Allowance:** the household's monthly AI allowance must not be used up.
4. **Opening the socket: a one-time ticket, not the sign-in token.**
   - The signed-in app asks for a ticket: `POST /me/voice/live/ticket`, signed by the device like every write.
     The ticket is valid for 60 seconds and works once.
   - The ticket names the person and the device, so approvals made during the call belong to that device.
   - The browser sends the ticket in the WebSocket protocol header (`spidy.live`, ticket), not the address, so
     it does not end up in proxy logs.
   - The ticket's one use is claimed in the same nonce store that stops replayed signatures, so it is shared
     across server processes when Redis is on.
   - When the server lists allowed origins (`SPIDY_CORS_ORIGINS`), a socket from any other site is refused.
5. **SPIDY's rules apply to what is said.**
   - **Tools:** Live gets the same tools as typed chat.
     - Level 0–1 tools run at once through the same registry.
     - Level 2+ tools never run in the call. They become a PendingAction through the same `create_proposal` path
       as typed chat. Live is told the action is waiting for approval in the app, and the app shows the
       approval card. **Approving still needs the device-signed tap; nothing said aloud can approve anything.**
   - **Guard:** before any tool runs, the guard checks what the person said in that turn (the input
     transcript). If the guard refuses, no tool runs, and the refusal is recorded in the activity trace.
   - **Limit of this check:** the guard cannot stop Gemini from hearing the audio, because hearing is how the
     transcript is made. Gemini's own instructions are SPIDY's, the same rules as typed chat.
6. **The conversation is kept like typed chat.**
   - Each finished turn (what the person said and what SPIDY said, both as text) is stored in a new
     conversation. It shows in the chat list and can be deleted like any other.
   - Each turn is one run in the activity trace: heard, tools, approvals, replied.
7. **Cost and limits.**
   - (Changed by ADR 0071: a whole call is one AI action.) Each turn is one AI action, metered as usage kind `live_voice` from Gemini's usage reports (migration 0033).
   - Live models are not in SPIDY's price list. Until Google's audio prices are added, the meter records them at
     the highest listed price with `price_known=false`. That is a placeholder, not a real price.
   - **Time limit:** a call lasts at most `SPIDY_LIVE_MAX_SECONDS` (default 300 s; 420 s since ADR 0071).
   - **One call at a time** per person in each server process.
   - **Allowance:** after a turn that uses up the allowance, the call ends.
8. **The app (web only for now).**
   - A **"Talk live"** button in chat opens a panel that shows:
     - the state (connecting, listening, SPIDY speaking);
     - both live transcripts;
     - an **End** button;
     - the line "Your voice goes to Google to understand you; nothing is recorded."
   - The microphone is not sent while SPIDY is speaking, so on loudspeakers SPIDY never hears and answers itself.
     A **Stop** button cuts SPIDY short. The browser's echo cancellation and noise suppression are on too.
   - Phones keep typed chat and the step 1 voice until the app has native audio.
9. **Deployment.** The VPS's nginx site turns off WebSocket upgrades for every path. Live voice needs its own
   `location` with the `Upgrade` headers; `deploy/hostinger/judge-demo.sh` now writes it. Caddy, the
   single-site setup, passes WebSockets through already.

## Checks on 19 Dec 2026

- **Tests** (`tests/test_live_voice.py`) use a scripted Gemini Live; none reaches Google. They cover:
  - consent and the server switch;
  - ticket rules, including no reuse and no access token as a ticket;
  - other sites refused;
  - a spoken turn with a tool, audio both ways and the stored text;
  - an action said aloud becoming only an approval;
  - the guard refusing tools;
  - consent withdrawn after the ticket;
  - one call at a time;
  - the time limit.
- **A real call** through the bridge with `gemini-3.8-live`, using spoken questions generated by the TTS model
  and the synthetic family:
  - "What needs attention in my family's documents?" ran the records tool and was answered aloud.
  - "Please sort out my renewals." made only an approval request.
  - An Arabic general question was answered in Arabic.
  - The answer audio started 1.0–1.7 s after each question ended.
- **What the real call showed:**
  - After a tool call, Gemini ends that step with its own `turnComplete`, then speaks the answer as a second
    step. The bridge keeps both in one turn.
  - Gemini reports usage once per step. Each step re-reads SPIDY's instructions and tool list, about 7–10
    thousand input tokens. So a live turn costs noticeably more than a typed one.

## Consequences

- SPIDY can hold a real spoken conversation in English and Arabic, and tools and approvals still work the same.
- **The family's voice leaves the UAE for Google while a call is open.** That is why it needs its own consent,
  on top of the AI switch, and is off by default on every server. The brief's requirement is met for this
  feature in this way:
  - **Consent:** the voice consent.
  - **Encryption:** TLS from the browser to SPIDY, and from SPIDY to Google.
  - **Storage:** none for audio.
  - **Access:** a one-time ticket bound to the person and device.

  An independent review should still confirm this before real family data is used.
- **Google's own terms** say how long it may keep audio sent to the API. That needs checking against the paid
  tier's data terms before launch.
- **Guard gap:** the guard sees the transcript only, after Gemini has heard the audio (decision 5).
- **In the chat list** (added 19 Dec 2026): a call's chat shows a microphone, "Live call" and how long the call
  lasted. Migration 0034 adds `conversations.call_seconds`, set when the call ends (at least 1 s). Web
  sources found during a call are kept with SPIDY's reply, as in typed chat.
- **Not done here:** live voice on phones, Live session resumption after a network drop, and pricing for Live
  audio tokens.
