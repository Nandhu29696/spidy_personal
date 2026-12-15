# SPIDY Personal Voice: API specification

- **Status:** Plan, 10 Dec 2026. Nothing here exists yet.
- **Context:** the architecture is in `SPIDY_PERSONAL_VOICE_AI_ARCHITECTURE.md`.

## Conventions

The same as every SPIDY route:
- **Base and auth:** the base path is `/api/v1`; every route needs `Authorization: Bearer <access token>`.
- **Writes:** writes carry the device signature headers (§10.6) and may carry `Idempotency-Key` (ADR 0011).
- **Errors:** errors are Problem Details (`application/problem+json`, `code` field).
- **Ownership:** every route is **owner-only**: a profile, recording or message that is not the caller's returns **404**, never 403, so that nothing about its existence leaks. Voice data is personal and is never reached through `/households/...`.
- **Levels:** levels follow §10; L3 and L4 actions are `PendingAction` proposals approved through `POST /actions/{id}/authorize`, and L4 adds the `X-Spidy-StepUp` passkey assertion (ADR 0016).

## 1. Consent

### `GET /me/voice/consent`

```json
{
  "statement": {"version": "voice-clone/1", "sha256": "…", "text": "I, the account holder, agree that SPIDY records my voice …",
                "spoken_line": "I agree that SPIDY may create an AI copy of my own voice for my own use."},
  "voice_clone": {"granted": false, "at": null},
  "voice_clone_cross_border": {"granted": false, "at": null, "provider": "elevenlabs", "region": "US"}
}
```

### `POST /me/voice/consent` (signed; multipart)

| Field | Type | Rule |
|---|---|---|
| `version` | string | Must equal the current statement version |
| `purpose` | `voice_clone` or `voice_clone_cross_border` | Cross-border requires `voice_clone` first |
| `typed_name` | string | Must match the account's profile name, ignoring case and spaces (normalised) |
| `spoken` | file (`audio/webm`, `audio/mp4`, `audio/wav`, `audio/mpeg`; ≤ 2 MB) | Required for `voice_clone`. Quality-checked; stored encrypted |

- **201:** `{"id": "…", "purpose": "voice_clone", "granted": true, "at": "…"}`
- **Errors:**
  - `422 consent_version_stale`
  - `422 consent_name_mismatch`
  - `422 recording_unusable` (quality report attached)

### `DELETE /me/voice/consent/{purpose}` (signed)

Withdraws the consent at once. Every profile becomes `inactive`, and a `voice.delete` job is queued for provider-side data. **200** returns the deactivated profile ids.

## 2. Profiles

### `POST /me/voice/profiles` (signed)

- **Body:** `{"name": "My voice", "languages": ["en"]}`. Languages are from `en`, `ar`, `hi` and `ta`, depending on the provider's capabilities.
- **201:** a profile in state `draft`.
- **Errors:**
  - `409 voice_consent_required`
  - `409 voice_profile_limit` (Target: 2 profiles per user)

### `GET /me/voice/profiles` and `GET /me/voice/profiles/{id}`

```json
{
  "id": "…", "name": "My voice", "state": "collecting", "languages": ["en"],
  "provider": "elevenlabs", "tier": "instant",
  "progress": {"accepted_seconds": 96, "target_seconds": 180, "categories_covered": 5, "categories_total": 8},
  "verification": {"speaker_match": null, "transcript_match": "not_checked", "locked_until": null},
  "created_at": "…", "activated_at": null
}
```

States: `draft`, `collecting`, `ready_to_train`, `training`, `pending_verification`, `active`, `inactive`, `failed`, `deleting`, `deleted`.

### `GET /me/voice/script?lang=en`

The guided recording script. Each line has a `category`: `statement`, `question`, `numbers`, `dates`, `excited`, `calm`, `fast`, `slow`, `pauses` or `names`.

## 3. Recordings

### `POST /me/voice/profiles/{id}/recordings` (signed; multipart)

| Field | Type | Rule |
|---|---|---|
| `file` | audio (≤ 10 MB) | As above |
| `script_line_id` | string, optional | Ties the take to a script line |

- **Response:** **202** `{"id": "…", "status": "analysing"}`, then a `voice.analyse` job runs.
- **Errors:**
  - `409 voice_profile_locked`: the state is `training` or later.
  - `413 recording_too_large`
  - `415 unsupported_audio`

### `GET /me/voice/profiles/{id}/recordings`

A list with each recording's quality report:

```json
{"id": "…", "duration_s": 7.4, "status": "accepted", "script_line_id": "en-q-03",
 "quality": {"sample_rate": 48000, "rms_dbfs": -19.2, "peak_dbfs": -1.1, "clipped_ratio": 0.0, "snr_db": 31.5,
             "speech_ratio": 0.83, "single_speaker": true, "verdict": "accepted", "reasons": []}}
```

`verdict` is `accepted` or `rejected`. `reasons` uses these codes: `too_quiet`, `too_loud`, `clipping`, `noisy`, `too_little_speech`, `too_short`, `too_long`, `low_sample_rate` and `multiple_speakers`.

### `DELETE /me/voice/profiles/{id}/recordings/{rid}` (signed)

Deletes the object and its row at once. **204**.

## 4. Training, verification, activation

### `POST /me/voice/profiles/{id}/train` (signed)

This creates an **L4** proposal (`voice_clone_train`). The summary names:
- the number of minutes;
- the provider and its region;
- the cross-border transfer;
- the expected cost, if any.

| Response | Meaning |
|---|---|
| **202** | A `PendingAction` (as `POST /me/export`) |
| `409 voice_not_ready` | Below the training targets |
| `409 voice_consent_required` | `voice_clone_cross_border` is missing, when the provider is outside the UAE |

On approval, a `voice.train` job runs and the profile moves `training → pending_verification`, or `failed` with a reason.

### `POST /me/voice/profiles/{id}/verify/challenge` (signed)

Returns `{"challenge_id": "…", "phrase": "eight random common words …", "expires_at": "…"}`, valid for 5 minutes.

### `POST /me/voice/profiles/{id}/verify` (signed; multipart)

Takes `challenge_id` and `file`.

```json
{"verified": true, "speaker_match": {"score": 0.81, "threshold": 0.75}, "transcript_match": "not_checked"}
```

- **Errors:**
  - `422 voice_verification_failed`: carries the score; after 3 failures the profile is locked for 24 h, giving `423 voice_locked`.
  - `410 challenge_expired`

### `POST /me/voice/profiles/{id}/activate` (signed)

This creates an **L4** proposal (`voice_profile_activate`), allowed only from `pending_verification` (verified) or `inactive`. On approval the profile becomes `active`. At most one profile is active at a time.

### `POST /me/voice/profiles/{id}/deactivate` (signed)

Immediate: **200** with `state: "inactive"`. It never needs approval.

### `DELETE /me/voice/profiles/{id}` (signed)

This creates an **L3** proposal (`voice_profile_delete`). On approval:
- the profile becomes `deleting`;
- a `voice.delete` job removes the provider voice, the objects and the cache;
- the profile then becomes `deleted`.

Metadata rows stay for usage history; their object keys are cleared.

## 5. Speaking

### `POST /me/voice/speak` (signed)

| Field | Type | Rule |
|---|---|---|
| `message_id` | uuid | A `conversation_messages` row with `role = model`, owned by the caller, at most 7 days old |
| `profile_id` | uuid, optional | Defaults to the active profile |
| `speed` | number, 0.7 to 1.3, optional | Default from settings |
| `stream` | bool, default `true` | Chunked audio |

- **Response 200:** `Content-Type: audio/mpeg`, `Cache-Control: no-store`, `X-Spidy-AI-Voice: true`, `X-Spidy-Voice-Profile: <id>`, and `X-Spidy-Generation: <id>`. The body is audio (chunked when streaming).
- **Errors:**

  | Status and code | When |
  |---|---|
  | `404 message_not_speakable` | |
  | `409 voice_profile_inactive` | |
  | `409 voice_consent_required` | |
  | `409 voice_echo_blocked` | The verbatim-echo guard tripped |
  | `429 voice_quota_exceeded` or `429 voice_budget_exceeded` | Carries `RateLimit-*` headers (W28) |
  | `503 voice_provider_unavailable` | Has `Retry-After` |

  For any of these errors, the app speaks the text with the device voice and shows "Device voice".
- **The body never contains text to speak.** A request with a `text` field is rejected: `422 free_text_not_allowed`.

### `POST /me/voice/speak/{generation_id}/cancel` (signed)

Stops a streaming generation (barge-in, V7). **204**.

## 6. Settings, usage, history

### `GET /me/voice/settings` and `PUT /me/voice/settings` (signed)

```json
{"personal_voice_mode": false, "default_profile_id": null, "speed": 1.0, "latency_mode": "balanced",
 "replay_cache_hours": 0, "languages": {"ar": "device", "ta": "profile"}}
```

- `latency_mode`: `quality`, `balanced` or `fastest`.
- `replay_cache_hours`: `0` (default) or `24`.
- `languages` sets, per language, whether to use the profile or the device voice.

### `GET /me/voice/usage?month=2027-02`

```json
{"month": "2027-02", "characters": 18240, "seconds": 1214, "requests": 61,
 "cap_characters": 30000, "estimated_cost_usd": 1.37, "fallbacks": 3}
```

`estimated_cost_usd` is computed from the configured price; it is not an invoice.

### `GET /me/voice/history?cursor=…&limit=30`

A cursor-paginated list of generation requests. Each item has `{id, message_id, profile_id, characters, seconds, provider, latency_ms, first_byte_ms, status, fallback_reason, created_at}`. **No audio.**

## 7. Streaming design

- **Chunked MP3:**
  - **Web:** the app plays it through `MediaSource`.
  - **Android:** `expo-audio` plays the progressive download.
  - **The server:** it passes provider chunks straight through, with no buffering beyond 64 KB.
- **Realtime (V7):** `POST /me/voice/speak` with `run_id` instead of `message_id`. The server attaches to the agent run's text stream (SSE steps, W06) and feeds text chunks to the provider's input stream. Only text the agent produces in that run is spoken, and the echo guard applies per sentence.

## 8. Rate limits and quotas

| Limit | Value |
|---|---|
| Rate | 30 speak requests a minute per user; 5 recording uploads a minute |
| Quota | `SPIDY_VOICE_MONTHLY_CHAR_CAP` per user (default 30,000) |
| Budget | The monthly voice cost cap is part of the Model Gateway budget (W26) |
| Headers | `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset` (draft IETF), shared with W28 |
