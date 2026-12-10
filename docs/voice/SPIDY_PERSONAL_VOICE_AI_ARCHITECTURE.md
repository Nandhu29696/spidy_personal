# SPIDY Personal Voice: architecture and plan

- **Status:** Plan only. No voice-cloning code exists. Three decisions in §17 need the account owner before Phase V3.
- **Date:** 10 Dec 2026.
- **Branch it will land on:** `phase-1-foundation`, after the Priority 1 and 2 engineering items (see `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`). The competition branch `phase-0-competition` is not touched (code freeze, W43).
- **Companion documents:**
  - `VOICE_AI_API_SPECIFICATION.md`
  - `VOICE_AI_DATABASE_DESIGN.md`
  - `VOICE_AI_IMPLEMENTATION_ROADMAP.md`
  - `VOICE_AI_TESTING_STRATEGY.md`

Labels used throughout:
- **Verified:** read on the provider's own page during this research (10 Dec 2026).
- **Secondary:** from a third-party page; not confirmed by the provider.
- **Unverified:** an assumption, or something to confirm before relying on it.
- **Target:** an acceptance threshold we set. Nothing here is a measured result.

---

## 1. Product requirements

**Goal.** SPIDY speaks its own replies to the account owner in the owner's consented, cloned voice, as an option. Text stays the primary output.

### 1.1 What is new compared with the blueprint

The blueprint (§7.3, §18.6, §21.4) plans text-to-speech only as:
- device TTS (`expo-speech`, built);
- Azure neural voices for Arabic, later.

Voice cloning is not in the blueprint. Adding it changes four things:

| Area | Blueprint today | With voice cloning |
|---|---|---|
| **Scope** | Device TTS, Azure neural voices | A new capability. It needs an ADR (0025) and a blueprint addendum. |
| **Data class** | Voice recordings are not stored | Recordings and a voice model are **biometric, sensitive personal data**. UAE PDPL commentary lists voice and biometric data among the specially protected categories (Secondary). |
| **Cost** | Device TTS to protect margins (§21.4, R-13) | A per-character provider cost (§12). |
| **Cross-border data** | STT and TTS planned inside the UAE where possible | The recommended provider stores data in the US by default. EU and India residency are Enterprise-only (Verified: ElevenLabs data-residency docs). |

### 1.2 Functional requirements

| ID | Requirement | Notes |
|---|---|---|
| VR-1 | Record in the app (web and Android microphone), or upload files | Several sessions per profile |
| VR-2 | Per-recording quality report | Duration, level, clipping, estimated noise (SNR), share of speech, single-speaker check, sample rate |
| VR-3 | Guided script | Statements, questions, numbers, dates, emotion and speed variations, pauses. English first; Arabic, Hindi and Tamil scripts in V6 |
| VR-4 | Delete or replace any recording | Immediate |
| VR-5 | Training progress | Clean minutes collected against the target, and job state |
| VR-6 | Explicit consent before anything is uploaded, and an ownership check before a profile can be used | See §11 |
| VR-7 | Speak a SPIDY reply in the profile's voice | Play, pause, resume, stop, replay, speed, profile choice |
| VR-8 | Personal voice mode on or off | Default off. Device TTS stays the fallback |
| VR-9 | Instant deactivation, and deletion | Deletion covers recordings, the provider-side voice and cached audio |
| VR-10 | Usage and history | Characters, seconds, estimated cost, per day and per month. No audio is kept by default |
| VR-11 | Multilingual | English, then Arabic, Hindi, Tamil and Tanglish where the provider supports them (§8) |
| VR-12 | Realtime conversation with barge-in | Later: the blueprint's realtime voice is [Advanced], Phase 4 (W40) |

### 1.3 Non-functional requirements

| Area | Requirement |
|---|---|
| **Privacy** | Voice data is visible to its owner only: never to household members, never to staff by default. Envelope-encrypted at rest. Nothing leaves the device without consent for cross-border processing |
| **Misuse** | The synthesis API takes a SPIDY message id, never free text. Audio goes only to the owner's registered devices, with no download endpoint. Every clip carries an "AI voice" disclosure (§11) |
| **Latency (Target)** | Non-streaming reply of up to 300 characters in 2.5 s or less at p95. Streaming: first audio in 800 ms or less at p95 (§14) |
| **Availability** | A provider failure never blocks the answer. The text is shown, and device TTS speaks with a "device voice" label |
| **Cost** | Metered per user. A monthly character quota. Budget caps reuse the Model Gateway caps (W26) |

---

## 2. Where it fits in today's code

| Today | Path | Voice uses it for |
|---|---|---|
| Agent turn produces the reply text | `backend/app/agent/service.py` `run_agent_turn`; stored in `conversation_messages` (`ConversationMessage`: user_id, role, text) | **The integration point.** Synthesis takes a `conversation_messages.id` with `role = model`, owned by the caller |
| Device read-aloud | `app/src/home/voice.ts` `speak()` (`expo-speech`) | The fallback, and the default when voice mode is off |
| Provider abstraction | `backend/app/providers/llm.py` (`LLMProvider` Protocol), `gemini.py` | Same pattern for `VoiceCloneProvider` (§3.3) |
| Approvals L0 to L4, passkey step-up | `backend/app/actions/service.py`, `backend/app/auth/passkeys.py` (ADR 0016, 0017) | Activating a cloned voice is L4; deletion is L3 |
| Consents per purpose | `/me/consents`, the app's Privacy card (a `voice` purpose exists) | Two new purposes (§11.1) |
| Jobs and worker | `backend/app/worker/`, `jobs` table (ADR 0012) | Training and deletion jobs: no new queue |
| Envelope encryption | `backend/app/security/fieldcrypt.py` (ADR 0010) | Encrypting the audio objects (a per-user data key) |
| RLS | `backend/app/db/tenancy.py`, forced policies | Voice tables are user-scoped (`user_id = app_current_user()`) |
| Trace and audit | `agent_events` via `Trace` | Consent, training, activation, generation and deletion events |

---

## 3. System architecture

### 3.1 Modular monolith or microservices

| | Modular monolith (a `voice` module in the FastAPI app, plus worker jobs) | Separate voice microservices |
|---|---|---|
| **Fit with today** | Same auth, RLS, approvals, jobs, deploy (Render) | New auth hop, service identity, deploys and monitoring |
| **Latency** | One hop to the provider | An extra internal hop |
| **Failure isolation** | Training runs in the worker, not the API | Better, but the worker already gives it |
| **Ops cost** | None new | A new service on Render and Neon, or later on Azure |
| **When a service is justified** | — | Only for **self-hosted GPU inference** (the alternative in §5): one stateless inference container behind an internal HTTP API |

**Decision:** a modular monolith. The only new process is the optional GPU inference container, if the self-hosted alternative is chosen. No Kafka, RabbitMQ or Kubernetes: the existing `jobs` table and worker carry the training, deletion and quality-analysis jobs.

### 3.2 Components

```mermaid
flowchart LR
  subgraph App["Expo app (web, Android)"]
    REC["Voice Studio<br/>record, upload, script"]
    PLAY["Reply player<br/>play, pause, stop, speed"]
    DEV["Device TTS fallback<br/>(expo-speech)"]
  end
  subgraph API["FastAPI (modular monolith)"]
    VAPI["voice router<br/>/me/voice/*"]
    QA["Audio quality analyser"]
    VPM["Voice profile manager<br/>consent, verification, state"]
    SYN["Synthesis service<br/>message-id only, quota"]
    ORCH["Agent turn<br/>(run_agent_turn)"]
    APPR["Approvals L3/L4<br/>passkey step-up"]
    STORE["Audio store<br/>envelope-encrypted objects"]
    METER["Usage meter<br/>+ Model Gateway budget caps"]
  end
  subgraph Worker["Worker (jobs table)"]
    TJ["voice.train"]
    DJ["voice.delete"]
    QJ["voice.analyse"]
  end
  subgraph Ext["Providers behind VoiceCloneProvider"]
    EL["ElevenLabs (primary)"]
    CB["Self-hosted Chatterbox<br/>(alternative, GPU)"]
  end
  DB[("PostgreSQL / Neon<br/>RLS by user")]
  OBJ[("Object storage<br/>(W52 pending; local encrypted store in dev)")]

  REC --> VAPI --> QA --> STORE --> OBJ
  VAPI --> VPM --> APPR
  VPM --> TJ --> EL
  TJ -.-> CB
  ORCH --> DB
  PLAY --> VAPI --> SYN --> EL
  SYN -.-> CB
  SYN --> METER --> DB
  SYN -. provider down or quota .-> DEV
  DJ --> EL
  DJ --> STORE
  VPM --> DB
```

### 3.3 Component responsibilities

| Component | Responsibility | Lives in (planned) |
|---|---|---|
| **Voice router** | REST endpoints (`VOICE_AI_API_SPECIFICATION.md`); device-signed writes; owner-only | `backend/app/voice/router.py` |
| **Audio quality analyser** | Decodes to mono PCM and computes the duration, RMS level, peak and clipping ratio, an estimated SNR (energy-based voice activity detection), speech ratio and sample rate. It writes a `voice_quality_reports` row. Pure Python plus `numpy` and `soundfile`; no network | `backend/app/voice/quality.py` |
| **Voice profile manager** | States `draft → collecting → ready_to_train → training → pending_verification → active ⇄ inactive → deleted`; the consent check; the ownership check (§11.3); the L4 activation proposal | `backend/app/voice/profiles.py` |
| **`VoiceCloneProvider` (protocol)** | `create_voice(samples) → provider_voice_id`, `delete_voice(id)`, `synthesize(text, voice, lang, speed) → bytes`, `stream(...) → AsyncIterator[bytes]`, `capabilities()` | `backend/app/providers/voice.py` |
| **Synthesis service** | Takes a message id; checks the owner, the active profile, consent, quota and budget; runs the verbatim-echo guard (§11.5); calls the provider; meters; returns or streams audio | `backend/app/voice/synthesis.py` |
| **Audio store** | `put/get/delete` encrypted objects (AES-256-GCM with a per-user key wrapped by `SPIDY_DATA_KEY`, as in ADR 0010). Two drivers: `LocalEncryptedStore` (dev, synthetic audio only) and a cloud blob driver (W52) | `backend/app/voice/store.py` |
| **Usage meter** | `voice_usage` rows per call; monthly quota; the budget cap is shared with the Model Gateway (W26) | `backend/app/voice/usage.py` |
| **Worker jobs** | `voice.analyse` (quality, off the request path), `voice.train` (upload samples to the provider), `voice.delete` (provider voice, objects, cache) with retries | `backend/app/worker/handlers.py` |
| **App: Voice Studio** | Screens in §9 | `app/src/screens/Voice*.tsx` |

### 3.4 How the parts talk

| From → to | How | Notes |
|---|---|---|
| App → API | HTTPS, bearer token. Writes are device-signed (§10.6) | As every other route |
| App ← API audio | `audio/mpeg` streamed over chunked HTTP (`Cache-Control: no-store`) | Web: an `<audio>` element with `MediaSource`. Android: `expo-audio` |
| API → worker | A `jobs` row (outbox, ADR 0012) | `voice.train`, `voice.delete`, `voice.analyse` |
| API or worker → provider | HTTPS, with the key from env (`SPIDY_VOICE_PROVIDER_KEY`), never in code | Timeout, retry, circuit breaker (§13.2) |
| Worker → object storage | Driver API | Envelope-encrypted before upload |

---

## 4. Technology comparison

Criteria are from the brief: similarity, naturalness, emotion, pronunciation, latency, API, self-hosting, privacy, price, commercial rights, languages. Similarity and naturalness are **not measured here**. They are the V3 listening tests (§14); the table only says what each option offers.

| Option | Cloning from user audio | API | Self-host | Languages relevant to us | Commercial use | Privacy / residency | Notes |
|---|---|---|---|---|---|---|---|
| **ElevenLabs** Instant Voice Cloning (IVC) and Professional Voice Cloning (PVC) | Yes, both through the public API (Secondary: several 2026 reviews; the IVC endpoint is documented) | Yes; REST and streaming | No | Multilingual v2: 29 languages, including **Tamil, Arabic and Hindi**; Flash v2.5: 32 languages, low latency (Verified for Tamil and Arabic on the official FAQ; Hindi appears on the official FAQ's Spanish page; to re-check) | Starter plan and up include a commercial licence (Secondary) | US storage by default; EU and India residency for Enterprise; optional Zero Retention Mode (Verified, data-residency docs) | Best fit for quality, languages and latency today |
| **OpenAI** custom voices | Only for approved customers through sales (Secondary: an August 2026 community reply; consent clip, 30 s samples, 20 voices per organisation) | Gated | No | Many | Per contract | US | Not available to us without a sales process |
| **Azure AI Speech** personal voice | Yes, **Limited Access**: an intake form, approved use cases, a recorded consent statement from the speaker (Verified, Microsoft Learn overview) | Yes, after approval | No | 91 languages and more than 100 locales (Verified) | Per approved use case. The 2023 launch post excluded reading open-ended or user-generated content (Secondary); if that still holds, reading model replies may not qualify (**Unverified**) | Azure regions; UAE North availability for personal voice **Unverified** | Best residency story if approved. Worth applying in parallel |
| **Coqui XTTS-v2** | Zero-shot from a short sample | Self-host only | Yes (GPU) | Includes Arabic and Hindi; Tamil not listed | **No**: the weights are under the Coqui Public Model License, non-commercial only, and Coqui closed in Jan 2024 (Secondary, several sources) | Ours | Rejected: licence |
| **Piper** | No zero-shot cloning; a voice is fine-tuned per speaker from a base checkpoint, which needs a GPU and a curated dataset (Secondary: training guides) | Self-host | Yes (CPU inference) | Many base voices; Tamil and Arabic availability varies | `piper1-gpl` code is GPL-3.0 (Secondary); weight licensing unresolved | Ours | Good offline generic TTS; poor fit for per-user cloning |
| **Chatterbox Multilingual** (Resemble AI) | Zero-shot cloning from a short reference | Self-host (also hosted by third parties) | Yes (GPU) | 23 languages, including **Arabic and Hindi**; **Tamil not found** (Secondary: model card) | **MIT** (Resemble's own page says commercial use is allowed); the NVIDIA NIM packaging adds its own terms (Secondary) | Ours, so it could run in a UAE region | Every output carries Resemble's PerTh watermark (Secondary) |
| **IndicF5** (AI4Bharat) | Zero-shot, 11 Indian languages, **including Tamil** | Self-host | Yes (GPU) | Tamil and Hindi | Labelled MIT but gated. A derivative claims the upstream training data is non-commercial (Secondary): **licence unclear** | Ours | Research option for Tamil only; legal review before any use |
| **Sarvam Bulbul v3** | Consent-based cloning described on Sarvam's site; self-serve status disputed (Secondary) | Hosted | No | 11 Indian languages, including Tamil | Paid API | India | Follow-up candidate for Tamil |

---

## 5. Provider evaluation and recommendation

### 5.1 Primary: ElevenLabs Instant Voice Cloning, then Professional Voice Cloning

- **Why:**
  - the only option open to us today that has a public cloning API, streaming, low-latency models and Tamil, Hindi, Arabic and English in one voice model;
  - IVC needs only minutes of audio, so the owner can try it quickly;
  - PVC is the upgrade for a closer likeness.
- **Model choice:** Multilingual v2 for quality in non-realtime replies, and Flash v2.5 for realtime mode (V7).
- **Costs and limits:**
  - US data storage by default;
  - per-character pricing (§12);
  - a cross-border transfer of biometric data, so an explicit consent purpose (§11.1) and the DPIA in Phase 5 (W41).
- **Recording amounts (Unverified: to re-check against ElevenLabs' current docs before V3):** IVC works from about 1 to 2 minutes of clean speech; PVC wants at least 30 minutes, ideally hours.
- **SPIDY's own collection targets (Target):**
  - at least 3 minutes of clean speech across the guided script before IVC is allowed; the best 1 to 2 minutes are sent;
  - at least 30 minutes before a PVC upgrade is offered.

### 5.2 Alternative: self-hosted Chatterbox Multilingual

- **Why:**
  - MIT licence;
  - no per-character fee;
  - audio can stay in our own region, including the UAE;
  - a built-in watermark.
- **Costs:**
  - a GPU service to run and scale;
  - **no Tamil**;
  - quality must be proven in our own listening tests.
- It sits behind the same `VoiceCloneProvider` protocol, so switching is configuration plus one inference container.

### 5.3 Not chosen, with the reason

| Option | Why not |
|---|---|
| XTTS-v2 | Non-commercial licence; vendor closed |
| OpenAI custom voices | Sales-gated |
| Piper | No per-user zero-shot cloning |
| IndicF5 | Licence unclear |
| Azure personal voice | Gated, with possible use-case limits. **Apply in parallel**: if approved, it is the best residency answer |

---

## 6. Database (summary)

The full DDL is in `VOICE_AI_DATABASE_DESIGN.md`.

```mermaid
erDiagram
  users ||--o{ voice_consent_records : gives
  users ||--o{ voice_profiles : owns
  users ||--|| voice_settings : has
  voice_profiles ||--o{ voice_recordings : "trained from"
  voice_recordings ||--|| voice_quality_reports : "analysed by"
  voice_profiles ||--o{ voice_training_jobs : "trained by"
  voice_training_jobs }o--|| jobs : "runs as"
  voice_profiles ||--o{ voice_generation_requests : speaks
  conversation_messages ||--o{ voice_generation_requests : "text from"
  voice_generation_requests ||--o| generated_audio : "cached as"
  users ||--o{ voice_usage : "metered in"
  voice_consent_records ||--o{ voice_profiles : "authorises"
```

- **Scope:** every voice table is **user-scoped** with forced RLS, `user_id = app_current_user()`. Voice is personal, not a household record.
- **Audio location:** raw audio never sits in a relational column. Rows hold an object key, a SHA-256 hash, the duration and the format.

---

## 7. API (summary)

The full specification is in `VOICE_AI_API_SPECIFICATION.md`. All routes are under `/api/v1/me/voice`.

| Method and path | Level |
|---|---|
| `POST /consent`, `GET /consent` | Consent statement version, with typed and spoken confirmation |
| `POST /profiles`, `GET /profiles`, `GET /profiles/{id}` | Profile lifecycle |
| `POST /profiles/{id}/recordings` (multipart), `GET` and `DELETE /recordings/{rid}` | Recordings |
| `POST /profiles/{id}/train` | **L4** proposal (passkey step-up) |
| `POST /profiles/{id}/verify` | Ownership challenge |
| `POST /profiles/{id}/deactivate` | Immediate (L1: reduces risk) |
| `POST /profiles/{id}/activate` | **L4** |
| `DELETE /profiles/{id}` | **L3** proposal |
| `POST /speak` | `{message_id, profile_id?, speed?, stream?}` → `audio/mpeg` |
| `GET` and `PUT /settings`, `GET /usage`, `GET /history` | Settings, metering, history |

---

## 8. Voice training workflow

```mermaid
sequenceDiagram
  autonumber
  actor O as Owner
  participant A as App (Voice Studio)
  participant API as FastAPI /me/voice
  participant W as Worker
  participant S as Audio store
  participant P as VoiceCloneProvider
  O->>A: Open Voice Studio
  A->>API: GET /consent
  API-->>A: statement v1 (not given)
  O->>A: Reads the statement, types their name, speaks it
  A->>API: POST /consent {version, typed_name, audio}
  API->>S: store consent clip (encrypted)
  API-->>A: consent id
  A->>API: POST /profiles {name, languages}
  loop each script line
    O->>A: Record
    A->>API: POST /profiles/{id}/recordings (multipart, signed)
    API->>S: put (encrypted)
    API->>W: job voice.analyse
    W->>API: quality report (level, SNR, clipping, speech ratio)
    A->>API: GET /profiles/{id} (progress)
  end
  O->>A: Train my voice
  A->>API: POST /profiles/{id}/train
  API-->>A: L4 proposal (summary: what is sent, where, cost)
  O->>A: Approve with device key + passkey
  A->>API: POST /actions/{id}/authorize (+ X-Spidy-StepUp)
  API->>W: job voice.train
  W->>S: get best samples (decrypt in memory)
  W->>P: create_voice(samples)
  P-->>W: provider_voice_id
  W->>API: profile → pending_verification
  O->>A: Speak the random challenge phrase
  A->>API: POST /profiles/{id}/verify (audio)
  API->>API: speaker match against training set (+ transcript match when STT exists)
  API-->>A: profile active (default off until voice mode is on)
```

The quality gates (Target) are in `VOICE_AI_TESTING_STRATEGY.md` §2.
- **A recording is accepted when:** it is mono or downmixed; its sample rate is at least 16 kHz (at least 22.05 kHz preferred); at most 0.1% of samples are clipped; the RMS level is between −30 and −12 dBFS; the estimated SNR is at least 25 dB; at least 70% is speech; and it lasts 3 to 60 s.
- **Training is offered when:** at least 3 minutes of accepted speech cover at least 80% of the script categories.

---

## 9. Reply-to-voice workflow

```mermaid
sequenceDiagram
  autonumber
  actor O as Owner
  participant A as App
  participant API as FastAPI
  participant AG as Agent turn
  participant SY as Synthesis service
  participant P as VoiceCloneProvider
  O->>A: "Spidy, explain today's important tasks"
  A->>API: POST /agent/message
  API->>AG: run_agent_turn
  AG-->>API: reply text, stored as conversation_messages (role=model)
  API-->>A: reply + message_id (text shown at once)
  alt personal voice mode on
    A->>API: POST /me/voice/speak {message_id, speed} (signed)
    API->>SY: owner? active profile? consent? quota? budget? echo guard?
    SY->>P: stream(text, voice, lang, speed)
    P-->>SY: audio chunks
    SY-->>A: audio/mpeg chunks (no-store) + "AI voice" header
    A->>O: plays, with "Your AI voice" label and controls
    SY->>API: voice_usage row, generation request row
  else off, or any check fails, or the provider fails
    A->>O: device TTS (expo-speech) with "Device voice" label
  end
```

- **Synthesis input:** the stored message text, re-read on the server. The client never sends text to speak.
- **Controls:** play, pause, resume, stop, replay and speed (0.7× to 1.3×) are client-side. Replay uses the in-memory buffer; after it is gone, a new synthesis is counted.
- **History:** generation rows keep the message id, characters, seconds, provider, latency and cost. **No audio** unless the owner turns on the 24-hour replay cache (§10).

---

## 10. Realtime voice workflow (Phase V7, the blueprint's [Advanced] realtime voice)

```mermaid
sequenceDiagram
  autonumber
  actor O as Owner
  participant A as App
  participant STT as Speech-to-text (W49 pending; device STT on web today)
  participant API as FastAPI (SSE agent steps)
  participant P as Streaming TTS (Flash v2.5 / WebSocket)
  O->>A: speaks
  A->>STT: audio stream
  STT-->>A: partial + final transcript
  A->>API: POST /agent/message (stream=true)
  API-->>A: SSE tokens / steps
  API->>P: text chunks as they arrive (input streaming)
  P-->>A: audio chunks (first audio Target ≤ 800 ms p95)
  O->>A: interrupts (voice activity while playing)
  A->>A: stop playback (barge-in)
  A->>API: cancel run_id
  API->>P: close stream
```

- **Quality setting:** a `latency_mode` (`quality`, `balanced` or `fastest`) chooses the model and chunking. Quality is never silently traded for speed.
- **Dependencies:** STT (W49), and the streaming agent turn (built: step streaming over SSE, W06).

---

## 11. Security architecture

### 11.1 Consent (explicit, versioned, provable)

- **Two new consent purposes** (in the existing per-purpose consent model):
  - `voice_clone`: recording, storing and analysing the owner's voice to build a synthetic voice;
  - `voice_clone_cross_border`: sending recordings to, and storing the voice with, a provider outside the UAE. This one is needed for ElevenLabs, and not needed for a self-hosted UAE deployment.
- **Each consent record holds:**
  - the statement version and its hash;
  - the typed full name;
  - the device and IP;
  - the time;
  - a **spoken consent clip**: the owner reads the statement's key sentence, which is stored encrypted.
- **Withdrawing either consent** deactivates every profile at once and queues `voice.delete`.

### 11.2 Who can do what

| Action | Who | Level | Why |
|---|---|---|---|
| Record, upload, delete own recordings | Owner of the profile | L1 (signed) | Own data |
| Start training (data leaves the device and the UAE) | Owner | **L4** (passkey step-up) | Creates a biometric replica and is a cross-border transfer |
| Activate a verified profile | Owner | **L4** | Turns on use of the replica |
| Deactivate | Owner | L1, immediate | Reduces risk; always easy |
| Delete profile (recordings, provider voice, cache) | Owner | L3 | Irreversible (as forget-all memory) |
| Speak a reply | Owner, on a registered device of theirs | L0 plus a device signature | Read-only use of own data |
| Anyone else (household members, platform staff) | — | — | 404. Voice tables are user-scoped under RLS; staff have no grant |

### 11.3 Ownership verification (before activation)

1. **The challenge:** the server issues a random 8-word phrase, valid for 5 minutes.
2. **The recording:** the owner records it in the app.
3. **Speaker match:** the API compares a speaker embedding of the challenge recording with the training recordings and the consent clip. The model is open-source ECAPA (SpeechBrain, Apache-2.0), running on CPU. The threshold is a Target, calibrated in V2 on synthetic voices and the owner's own consenting recordings.
4. **Transcript match:** when STT is available (W49), the transcript must also match the phrase.
5. **Until then:** the transcript step is recorded as `not_checked`, and activation shows that to the owner.
6. **Three failures** lock the profile for 24 hours.

### 11.4 Data protection

| Data | Where | Protection | Retention (proposal; counsel review in Phase 5, W41) |
|---|---|---|---|
| Recordings and consent clip | Object storage (dev: local encrypted store) | AES-256-GCM per object; a per-user data key wrapped by `SPIDY_DATA_KEY` (ADR 0010); the object key has no PII | While the profile exists; deleted with it. The consent clip is kept with the consent record |
| Provider voice | ElevenLabs (US by default) | Provider controls; Zero Retention Mode where available | Deleted through the API when the profile is deleted or consent is withdrawn |
| Generated audio | Not stored by default. The optional replay cache lasts 24 h, encrypted | As recordings | 24 h, then deleted by the worker |
| Metadata (usage, history) | PostgreSQL, RLS by user | — | 13 months (billing) |
| Provider API key | Render env `SPIDY_VOICE_PROVIDER_KEY` | Never logged; config validator | Rotated with the procedure in W29 |

### 11.5 Anti-misuse controls (impersonation and fraud)

| Threat | Control |
|---|---|
| Making the owner's voice say arbitrary words (a scam recording) | `/speak` takes a **message id** only, never text. The server re-reads the stored model reply |
| "Repeat after me" through the agent | **Verbatim-echo guard:** if the reply contains 8 or more consecutive words from the user's last prompt, or more than 40% overlap, the clip is spoken in the device voice instead and the event is logged |
| A stolen session plays the voice elsewhere | Audio only to the owner's registered, signing devices; `no-store`; no download route; quota per day |
| Cloning someone else's voice | Consent clip, spoken challenge and speaker match must agree; three failures lock the profile; a profile cannot be shared or transferred |
| A household member uses the owner's voice | Not possible: user-scoped tables; family accounts have no route to another user's profile |
| AI audio passed off as real | The UI label "Your AI voice" on every play. A response header `X-Spidy-AI-Voice: true`. A provider or model watermark where offered (Chatterbox PerTh: Secondary; ElevenLabs classifier: Unverified) |
| Audit | Trace events: consent, train requested and approved, voice created, verified, activated, deactivated, deleted, every generation (metadata only) |

---

## 12. Cost analysis

All figures are **estimates** from Secondary pricing pages (prices differ across sources and models). Re-check against the provider's own pricing page before any commitment.

### 12.1 Assumptions

| Assumption | Value |
|---|---|
| Spoken replies per active voice user per day | 10 (heavy) or 3 (light) |
| Average spoken reply | 350 characters |
| Characters per user per month | Heavy 10 × 30 × 350 = **105,000**; light **31,500** |
| ElevenLabs API price per 1,000 characters | **USD 0.05 to 0.10**, depending on model and plan (Secondary; sources disagree) |
| Exchange rate | AED 3.6725 = USD 1 (the AED peg) |
| Premium plan price (blueprint §21.3, an Assumption) | AED 29 a month ≈ USD 7.90 |

### 12.2 Monthly provider cost (list price, no volume discount, no caching)

| Users with voice mode on | Light use (31.5k chars) | Heavy use (105k chars) |
|---|---|---|
| 100 | USD 158 to 315 | USD 525 to 1,050 |
| 1,000 | USD 1,575 to 3,150 | USD 5,250 to 10,500 |
| 10,000 | USD 15,750 to 31,500 | USD 52,500 to 105,000 |

- **Per heavy user** that is USD 5.25 to 10.50 a month, **more than the Premium price** (about USD 7.90).
- **What follows for the plans:**
  - personal voice must be a **metered add-on** or a capped allowance, with device TTS as the fallback;
  - a proposed allowance is 30,000 characters a month, about USD 1.50 to 3.00 at list price;
  - this needs W39, billing.
- **Self-hosted alternative:**
  - one always-on GPU instance at an estimated USD 0.50 to 1.20 an hour, about USD 365 to 876 a month (**Unverified**; depends on cloud and region);
  - how many users one GPU serves is unknown until benchmarked in V3. Do not plan capacity on a guess.
- **Azure personal voice:** priced by sales (Verified: the pricing page says contact sales). Standard neural TTS is USD 15 per million characters in UAE North (blueprint, Azure Retail Prices API, 9 Dec 2026).

### 12.3 MVP recommendation

- ElevenLabs IVC on the lowest plan that includes API cloning and a commercial licence, for **one consenting owner account** in development;
- voice mode off by default;
- a hard monthly character cap in configuration;
- device TTS fallback;
- no caching of audio.

Re-decide at 100 users with real usage numbers.

---

## 13. Reliability, monitoring and errors

### 13.1 Errors (Problem Details, ADR 0011)

| Code | Status |
|---|---|
| `voice_consent_required` | 409 |
| `voice_profile_inactive` | 409 |
| `voice_quota_exceeded` | 429 |
| `voice_budget_exceeded` | 429 |
| `voice_echo_blocked` | 409; the app falls back to device TTS |
| `voice_provider_unavailable` | 503 |
| `voice_verification_failed` | 422 |
| `voice_locked` | 423 |
| `message_not_speakable` | 404; not the caller's, or not a model reply |

### 13.2 Retries

- **Synthesis:** one retry on 429 or 5xx, with 300 ms jitter, then fallback. **Never** retried after audio has started streaming.
- **Training and deletion:** worker jobs with exponential backoff, 5 attempts, then `failed` with the owner notified.
- **Circuit breaker:** it opens after 5 provider failures in 60 s, for 60 s. While it is open, `/speak` answers 503 immediately and the app uses device TTS.

### 13.3 Metrics

- time to first audio byte, and total time;
- characters, cost per user and per day;
- provider error rate;
- fallback rate;
- echo-guard blocks;
- verification failures.

Log metadata only; never text or audio.

---

## 14. Testing strategy (summary)

Full plan in `VOICE_AI_TESTING_STRATEGY.md`.
- **Automated:** quality analyser on synthetic audio; consent, auth and RLS tests; echo guard; quota and budget; provider failure and fallback with a fake provider; storage encryption; deletion end to end.
- **Listening and measurement (Targets):**
  - speaker similarity of 0.75 or more (ECAPA cosine) against held-out reference;
  - naturalness MOS of 4.0 or more from 10 or more consenting listeners;
  - STT word error rate on generated English audio of 10% or less;
  - native-speaker review for Arabic and Tamil;
  - latency targets in §1.3.

---

## 15. Deployment architecture

| Environment | Provider | Audio store | Notes |
|---|---|---|---|
| Local dev and tests | `FakeVoiceProvider` (deterministic sine-wave MP3), optionally ElevenLabs with a dev key | `LocalEncryptedStore` under a configured folder outside the repo | Synthetic voices only (see §17, D-V2) |
| Render demo (current) | ElevenLabs | Blob storage once W52 exists; until then voice stays **off** on Render | `SPIDY_VOICE_PROVIDER`, `SPIDY_VOICE_PROVIDER_KEY`, `SPIDY_VOICE_MONTHLY_CHAR_CAP` |
| Production (Phase 3, W39) | ElevenLabs Enterprise with residency, or Azure personal voice, or self-hosted Chatterbox in-region | Cloud blob storage in-region | Decided after the DPIA |

The optional GPU service (self-hosted alternative) is a single container image with an internal HTTP API, no public ingress, and scale-to-zero where the platform allows it.

---

## 16. Risks and mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| VR-R1 | Voice used for impersonation or fraud | Medium | High | §11.5 controls; no free text; no download; watermark or label; audit |
| VR-R2 | Biometric data leaves the UAE without a lawful basis | Medium | High | Explicit cross-border consent; DPIA (W41); residency or self-host path |
| VR-R3 | Cost exceeds plan revenue | High | High | Add-on or cap; device fallback; budget caps (W26); measure before scaling |
| VR-R4 | Likeness is poor in Tamil or Arabic | Medium | Medium | Per-language listening tests; label languages as beta; separate training sets per language if needed |
| VR-R5 | Provider terms or prices change | Medium | Medium | Provider protocol; the alternative kept tested with the fake and one real benchmark |
| VR-R6 | Real voice data before the production gate (W59) | High if rushed | High | Synthetic voices only until D-V2 is decided |
| VR-R7 | Verification without STT is weaker | Medium | Medium | Speaker match plus consent clip; transcript step added with W49; shown to the owner as not yet checked |
| VR-R8 | Scope distracts from the competition (15 Dec) and Phase 1 gate items | Medium | Medium | Voice work starts after Priority 1 and 2 items; never on the competition branch |

---

## 17. Decisions needed from the account owner

**Decided on 10 Dec 2026:** the user approved all three recommendations below ("yes, approve all three"). The decisions are recorded in ADR 0025 (`docs/decisions/0025-personal-voice-cloning.md`).

| ID | Decision | Recommendation | Blocks |
|---|---|---|---|
| **D-V1** | Provider for V3 | ElevenLabs IVC (primary), with self-hosted Chatterbox as the tested alternative. Apply for Azure personal voice in parallel | V3 onward. A provider account and key are needed; it is a paid service |
| **D-V2** | Real voice before the production gate | Until W59 clears, **synthetic voices only** in tests. The owner's own voice is used only if you explicitly accept it as a personal, consented exception: stored only in the local encrypted store and the provider, never on Render | V3 with your real voice |
| **D-V3** | Scope and placement | Add voice cloning to the blueprint as an [MVP+] add-on (ADR 0025). Schedule V1 and V2 after Priority 1 and 2 items, and V3 after D-V1 and D-V2. Price as a metered add-on | Billing design (W39) |

V1 (studio and recording) and V2 (quality analysis) need none of these decisions. They can be built with synthetic audio and the local encrypted store.

---

### Sources (accessed 10 Dec 2026)

- ElevenLabs: [supported languages FAQ](https://elevenlabs.io/docs/help-center/other/what-languages-do-you-support), [models](https://elevenlabs.io/docs/models), [data residency](https://elevenlabs.io/docs/overview/administration/data-residency)
- ElevenLabs pricing (Secondary): [bigvu.tv](https://bigvu.tv/blog/elevenlabs-pricing-2026-plan-worth/), [wireflow.ai](https://www.wireflow.ai/blog/elevenlabs-api-pricing), [goodvibecode.com](https://www.goodvibecode.com/text-to-speech/elevenlabs-api-pricing-explained), [MarkTechPost voice cloning APIs 2026](https://www.marktechpost.com/2026/09/21/best-voice-cloning-apis-in-2026-speaker-similarity-consent-checks-and-price-per-1m-characters/)
- OpenAI custom voices (Secondary): [OpenAI developer community](https://community.openai.com/t/custom-voices-in-the-api-not-available/1377611), [gradium.ai](https://gradium.ai/content/best-voice-cloning-apis-2026)
- Azure: [personal voice overview](https://learn.microsoft.com/azure/ai-services/speech-service/personal-voice-overview), [launch post (2023)](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/azure-ai-speech-launches-personal-voice-in-preview/3982957), [Speech pricing](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-api/)
- XTTS-v2 licence: [Hugging Face LICENSE](https://huggingface.co/coqui/XTTS-v2/commits/v2.0.3/LICENSE.txt), [Coqui discussion](https://github.com/coqui-ai/TTS/discussions/4145)
- Piper: [piper1-gpl](https://github.com/OHF-Voice/piper1-gpl/releases), [training notes](https://GitHub.com/rhasspy/piper/blob/master/TRAINING.md)
- Chatterbox: [Resemble AI](https://resemble.ai/chatterbox), [model card](https://huggingface.co/ResembleAI/chatterbox/blob/main/README.md)
- IndicF5: [AI4Bharat](https://huggingface.co/ai4bharat/IndicF5), [derivative's licence note](https://huggingface.co/dheeyantra/dhee-indic-f5)
- Sarvam: [Bulbul v3](https://sarvam.ai/blogs/bulbul-v3), [text to speech](https://www.sarvam.ai/text-to-speech)
- UAE PDPL (Secondary): [DLA Piper](https://www.dlapiperdataprotection.com/index.html?c=AE&t=transfer), [Chambers 2026](https://chambers.com/practice-guides/guides/data-protection-privacy-2026/uae/law-and-practice)
