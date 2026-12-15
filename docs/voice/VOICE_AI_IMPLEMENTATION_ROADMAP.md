# SPIDY Personal Voice: implementation roadmap

- **Status:** Plan, 10 Dec 2026. No voice code exists yet.
- **Companion documents:** the architecture, API and database documents in this folder.
- **Rule for every phase:** synthetic voices only until the production data gate (W59) clears. The one exception is a decision under D-V2.

## Decisions this roadmap waited on

**Approved on 10 Dec 2026**, as recommended; see ADR 0025. What is still needed: a provider account for V3, and the data gate before any real voice.

| Id | Decision | Blocks |
|---|---|---|
| D-V1 | Which provider: ElevenLabs IVC then PVC (recommended), self-hosted Chatterbox, or both behind the abstraction | V3 onwards |
| D-V2 | Whether the owner's real voice may be used before the data gate, as a written personal exception | Real-voice testing in V3 to V5 |
| D-V3 | Scope: build voice now, after Priority 1 and 2 work, or as a paid add-on after W39 billing; also ADR 0025 | The order below |

V1 and V2 need none of these decisions: they use a fake provider and synthetic audio.

## Phases

### V1: Consent, profiles and the provider abstraction

**Built on 11 Dec 2026 (slice 32, ADR 0041).** Off by default. It differs from this plan where ADR 0041 says: audio as base64 WAV in JSON, a draft deleted at once (DIS-19), the encrypted store and the analyser brought forward for the consent clip, and English script only.

- **Objectives:**
  - the consent capture, append-only;
  - profile states;
  - the `VoiceCloneProvider` protocol, with a `FakeVoiceProvider` that returns a sine-wave tone. The fake is labelled as a mock.
- **Tasks:**
  - the `app/voice/` package: `provider.py`, `fake.py`, `consent.py`, `profiles.py` and `router.py`;
  - the consent statement versioning;
  - the ADR 0025, on voice cloning scope and safeguards.
- **API:** `GET`/`POST`/`DELETE /me/voice/consent`, profiles CRUD (without train or activate), `GET /me/voice/script`.
- **DB:**
  - `voice_consent_records`, `voice_profiles`, `voice_settings`, `voice_keys`;
  - the migration with forced RLS.
- **UI:**
  - **More → Personal voice:** the consent screen, with the statement, the typed name and a spoken-line recording;
  - the empty profile list.
- **Tests:**
  - consent required; the name mismatch; a stale version; a withdrawal deactivates;
  - a PostgreSQL cross-user isolation test.
- **Acceptance:** a user can grant and withdraw consent and create a draft profile on web. The suites stay green.
- **Depends on:** nothing new.

### V2: Recordings and the quality analyser

**Built on 11 Dec 2026 (slice 33, ADR 0042).** It differs from this plan where ADR 0042 says: a take is analysed while the request waits and answered 201, not by a job (DIS-20); only accepted takes keep audio; deleting a voice that keeps takes is the L3 proposal `voice_profile_delete`. The thresholds are still checked only on synthetic signals.

- **Objectives:**
  - upload, encrypted storage and the quality report;
  - the guided script;
  - the progress meter.
- **Tasks:**
  - `LocalEncryptedStore` (AES-256-GCM, a per-user DEK);
  - `voice.analyse` job: decode, then measure sample rate, RMS, peak, clipping, SNR estimate and speech ratio with a simple energy-based voice activity detector. No ML dependency.
  - duplicate detection by sha256.
- **API:** recordings upload, list and delete.
- **DB:** `voice_recordings`, `voice_quality_reports`.
- **UI:**
  - the recorder: `MediaRecorder` on web, `expo-audio` on Android;
  - a level meter, the per-take verdict with reasons, re-record, and the progress toward 3 minutes.
- **Tests:**
  - the analyser on generated signals (silence, clipping, white noise, tone with pauses);
  - upload limits; encryption at rest (the bytes on disk do not contain the plain WAV);
  - deletion removes the object.
- **Acceptance:** synthetic recordings get correct verdicts, and no audio bytes are in any DB row.
- **Depends on:** V1. W52 for cloud storage in production, but not for dev.

### V3: Training through the provider (needs D-V1)

- **Objectives:**
  - the L4 train proposal;
  - the provider adapter;
  - the job with retries.
- **Tasks:**
  - the `ElevenLabsVoiceProvider` (IVC first): create voice, delete voice, synthesise and stream, all with timeouts;
  - the secret `SPIDY_ELEVENLABS_API_KEY` from the environment only;
  - the cross-border consent gate;
  - cost estimation from config.
- **API:** `POST /me/voice/profiles/{id}/train`.
- **DB:** `voice_training_jobs`.
- **UI:** the approval card (minutes, provider, region, cost), then the training state.
- **Tests:**
  - the adapter against recorded HTTP fixtures (no live calls in CI);
  - the L4 step-up is required;
  - a failed job retries, then sets `failed`.
- **Acceptance:** with a provider account and a synthetic voice, one profile reaches `pending_verification`. The live run is recorded in the test report as a manual check.
- **Depends on:** V2, D-V1, a provider account, and D-V2 for any real voice.

### V4: Ownership verification and activation

- **Objectives:**
  - the challenge phrase;
  - the speaker match;
  - L4 activation and L1 deactivation.
- **Tasks:**
  - `SpeakerVerifier` protocol with an ECAPA implementation (SpeechBrain, Apache-2.0) running in the worker. The test fake compares stored embeddings.
  - the threshold and the lockout.
- **API:** verify challenge, verify, activate, deactivate.
- **DB:** `voice_verification_challenges`.
- **UI:** "Read these words", the result, then Activate.
- **Tests:**
  - a matching speaker passes and a different speaker fails (synthetic speakers);
  - lockout after 3 failures;
  - only one profile can be active.
- **Acceptance:** activation is impossible without a passing verification and an L4 approval.
- **Depends on:** V3. The model download runs on the worker host, which needs W52-sized storage.

### V5: Speaking replies in the cloned voice

- **Objectives:**
  - `POST /me/voice/speak` for a reply message;
  - the echo guard;
  - the device-voice fallback;
  - the AI-voice disclosure.
- **Tasks:**
  - the speak service: ownership, age and role checks on the message; the echo guard against the user's own recent messages; the quota and budget check; the provider stream passed through.
  - the app: play the stream, then fall back to `speak()` in `app/src/home/voice.ts`.
- **API:** speak, cancel, settings.
- **DB:** `voice_generation_requests`, `voice_usage`.
- **UI:**
  - the Personal Voice Mode toggle;
  - a "Your AI voice" badge while playing;
  - "Device voice" on fallback.
- **Tests:**
  - free text is rejected;
  - echo blocking;
  - quota and budget limits;
  - the fallback when the provider times out;
  - the headers.
- **Acceptance:** on web, a reply plays in the (synthetic) cloned voice within the latency targets, or falls back with a visible label.
- **Depends on:** V4, and W26 budget caps.

### V6: Usage, history, deletion and retention

- **Objectives:**
  - the usage and history screens;
  - the L3 profile deletion;
  - consent withdrawal clean-up;
  - the sweeps.
- **Tasks:**
  - the `voice.delete` job (provider, objects, cache);
  - the retention sweeps;
  - account deletion hooks (W31).
- **UI:**
  - the usage meter;
  - the history list;
  - Delete voice, with approval.
- **Tests:**
  - deletion leaves no objects and no provider voice (fake provider assertions);
  - the sweeps.
- **Acceptance:** after deletion, nothing derived from the voice remains except metadata rows with cleared keys.
- **Depends on:** V5, W31.

### V7: Realtime streaming and barge-in

- **Objectives:**
  - speak while the agent is still writing (sentence-level streaming);
  - stop when the user starts talking.
- **Tasks:**
  - attach to the agent run's SSE stream;
  - sentence chunking;
  - provider input streaming;
  - cancel on barge-in.
- **Tests:** first audio at or under 800 ms p95 in a staged environment; cancel stops billing.
- **Depends on:** V5, W49 (STT and voice-activity detection on the client), W61 (Android SSE).

### V8: Professional tier and the paid add-on

- **Objectives:**
  - the upgrade to PVC with 30 minutes or more of audio;
  - metered billing.
- **Depends on:** W39 billing, D-V3.

## Order and size

| Phase | Effort (estimate) | Can start |
|---|---|---|
| V1 | 1 slice | After the Priority 1 and 2 work, or earlier under D-V3 |
| V2 | 1 to 2 slices | After V1 |
| V3 | 1 slice | After D-V1 and a provider account |
| V4 | 1 slice | After V3 |
| V5 | 1 to 2 slices | After V4 and W26 |
| V6 | 1 slice | After V5 and W31 |
| V7 | 2 slices | After V5, W49 and W61 |
| V8 | 1 slice | After W39 |

A slice is one reviewed commit with tests, the TRACEABILITY update and a web check, the same as Phase 1 slices.
