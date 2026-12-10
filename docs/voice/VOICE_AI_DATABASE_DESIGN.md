# SPIDY Personal Voice: database design

- **Status:** Plan, 10 Dec 2026. Nothing here exists yet.
- **Conventions:** these follow the existing schema:
  - UUID primary keys;
  - `timestamptz` in UTC;
  - names like `uq_<table>__<cols>`, `ix_<table>__<cols>` and `ck_<table>__<rule>`;
  - forced RLS on PostgreSQL. SQLite has no RLS; repository filters apply there, as today.
- **Users table:** the existing `users` table is reused; no column is added to it.
- **Placement:** the tables go in one Alembic revision. If W24 (the schema move) lands first, they go in the `personal` schema.

## 1. ER diagram

```mermaid
erDiagram
  users ||--o{ voice_consent_records : "gives"
  users ||--o{ voice_profiles : "owns"
  users ||--o| voice_settings : "has"
  users ||--o{ voice_usage : "is metered"
  voice_consent_records ||--o{ voice_profiles : "authorises"
  voice_profiles ||--o{ voice_recordings : "has"
  voice_recordings ||--o| voice_quality_reports : "has"
  voice_profiles ||--o{ voice_training_jobs : "has"
  jobs ||--o| voice_training_jobs : "runs"
  voice_profiles ||--o{ voice_generation_requests : "used by"
  conversation_messages ||--o{ voice_generation_requests : "source text"
  voice_generation_requests ||--o| generated_audio : "optional cache"
  voice_profiles ||--o{ voice_verification_challenges : "verified by"
```

## 2. Tables

The RLS policy on every table is the same: `USING (user_id = app_current_user()) WITH CHECK (user_id = app_current_user())`, forced. The worker reaches the rows it needs through its own role (ADR 0021) with column grants; it gets no wider read.

### `voice_consent_records` (append-only)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users ON DELETE CASCADE | |
| purpose | varchar(40) | `voice_clone`, `voice_clone_cross_border` |
| granted | boolean | A withdrawal is a new row with `false` |
| statement_version | varchar(32) | e.g. `voice-clone/1` |
| statement_sha256 | char(64) | Hash of the exact text shown |
| typed_name | varchar(200) | Normalised |
| spoken_object_key | varchar(200) null | The encrypted consent clip |
| provider, provider_region | varchar(32) null | For cross-border consent |
| device_id | uuid FK devices ON DELETE SET NULL | |
| ip_hash | char(64) null | Salted hash, not the raw IP |
| created_at | timestamptz | |

- **Index:** `ix_voice_consent_records__user_id_purpose_created_at`.
- **Current consent:** the latest row per (user, purpose).
- **Retention:** for the life of the account. After account deletion, per counsel review (W41). Proposal: 6 years, as evidence of consent.

### `voice_profiles`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users ON DELETE CASCADE | |
| consent_id | uuid FK voice_consent_records | The consent in force when it was created |
| name | varchar(80) | |
| state | varchar(24) | `ck_voice_profiles__state` over the states in the API spec |
| languages | varchar(64) | Comma list of `en`, `ar`, `hi`, `ta` |
| provider | varchar(32) | `elevenlabs`, `chatterbox`, `fake` |
| tier | varchar(16) | `instant`, `professional` |
| provider_voice_id | varchar(128) null | Never shown to clients |
| failure_reason | varchar(200) null | |
| verify_failures | smallint default 0 | |
| locked_until | timestamptz null | |
| speaker_match_score | real null | The last verification score |
| transcript_check | varchar(16) | `not_checked`, `passed`, `failed` |
| activated_at, deactivated_at, deleted_at | timestamptz null | |
| created_at, updated_at | timestamptz | |

- **Constraint:** a partial unique index `uq_voice_profiles__user_id_active WHERE state = 'active'` allows at most one active profile.
- **Indexes:** `ix_voice_profiles__user_id`.

### `voice_recordings`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users ON DELETE CASCADE | Denormalised for RLS |
| profile_id | uuid FK voice_profiles ON DELETE CASCADE | |
| script_line_id | varchar(32) null | |
| object_key | varchar(200) null | Cleared on deletion |
| sha256 | char(64) | Of the original bytes, to catch duplicates |
| mime | varchar(40) | |
| duration_ms | integer | |
| status | varchar(16) | `analysing`, `accepted`, `rejected`, `deleted` |
| used_for_training | boolean default false | |
| created_at, deleted_at | timestamptz | |

- **Constraint:** `uq_voice_recordings__profile_id_sha256` blocks duplicate uploads.
- **Indexes:** `ix_voice_recordings__profile_id`.

### `voice_quality_reports`

| Column | Type | Notes |
|---|---|---|
| recording_id | uuid PK, FK voice_recordings ON DELETE CASCADE | One report per recording |
| user_id | uuid | For RLS |
| sample_rate | integer | |
| channels | smallint | |
| rms_dbfs, peak_dbfs | real | |
| clipped_ratio | real | |
| snr_db | real | Estimated |
| speech_ratio | real | |
| single_speaker | boolean null | null = not checked |
| verdict | varchar(16) | `accepted`, `rejected` |
| reasons | varchar(200) | Comma list of codes |
| analyser_version | varchar(16) | |
| created_at | timestamptz | |

### `voice_training_jobs`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid | |
| profile_id | uuid FK voice_profiles ON DELETE CASCADE | |
| job_id | uuid FK jobs ON DELETE SET NULL | The worker job (ADR 0012) |
| action_id | uuid FK pending_actions | The L4 approval that allowed it |
| kind | varchar(16) | `train`, `upgrade`, `delete` |
| status | varchar(16) | `queued`, `running`, `succeeded`, `failed` |
| seconds_sent | integer | |
| recordings_sent | smallint | |
| provider_request_id | varchar(128) null | |
| error | varchar(300) null | |
| created_at, finished_at | timestamptz | |

### `voice_verification_challenges`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id, profile_id | uuid | |
| phrase | varchar(200) | |
| expires_at | timestamptz | 5 minutes |
| used_at | timestamptz null | One use |
| result | varchar(16) null | `passed`, `failed` |

### `voice_generation_requests`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid | |
| profile_id | uuid FK voice_profiles ON DELETE SET NULL | |
| message_id | uuid FK conversation_messages ON DELETE SET NULL | |
| device_id | uuid | |
| characters | integer | |
| seconds | real null | |
| provider, model | varchar(32) | |
| status | varchar(16) | `ok`, `failed`, `cancelled`, `blocked` |
| fallback_reason | varchar(40) null | e.g. `voice_echo_blocked`, `provider_unavailable` |
| first_byte_ms, total_ms | integer null | |
| cost_usd_micros | bigint | Estimated, from the configured price |
| created_at | timestamptz | |

- **Indexes:** `ix_voice_generation_requests__user_id_created_at`.
- **No text and no audio** is kept in this table.

### `generated_audio` (optional replay cache; off by default)

| Column | Type | Notes |
|---|---|---|
| generation_id | uuid PK, FK voice_generation_requests ON DELETE CASCADE | |
| user_id | uuid | |
| object_key | varchar(200) | Encrypted object |
| expires_at | timestamptz | Now + `replay_cache_hours` (24 at most) |
| created_at | timestamptz | |

The worker's hourly sweep deletes expired objects and rows.

### `voice_settings`

| Column | Type | Notes |
|---|---|---|
| user_id | uuid PK, FK users ON DELETE CASCADE | |
| personal_voice_mode | boolean default false | |
| default_profile_id | uuid null | |
| speed | real default 1.0 | 0.7 to 1.3 |
| latency_mode | varchar(16) default `balanced` | |
| replay_cache_hours | smallint default 0 | 0 or 24 |
| language_routes | varchar(200) | e.g. `ar:device,ta:profile` |
| updated_at | timestamptz | |

### `voice_usage` (monthly roll-up; the request rows are the detail)

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | |
| month | date | First day of the month, UTC |
| characters | bigint | |
| seconds | real | |
| requests | integer | |
| fallbacks | integer | |
| cost_usd_micros | bigint | |

- **Key:** PK (`user_id`, `month`).
- **How it is updated:** in the same transaction as the generation request row.

## 3. Object storage layout

```
voice/<user_uuid>/<profile_uuid>/rec/<recording_uuid>.enc
voice/<user_uuid>/consent/<consent_uuid>.enc
voice/<user_uuid>/cache/<generation_uuid>.enc
```

- **Objects:** each is `nonce ‖ AES-256-GCM(ciphertext ‖ tag)`, encrypted with a per-user data key. That key is wrapped by `SPIDY_DATA_KEY` and stored in a small `voice_keys` row: (user_id PK, `dek_wrapped`, `dek_key_version`), the same approach as `family_groups.dek_wrapped` in ADR 0010.
- **Keys** contain ids only: no names, no email.
- **Drivers:** `LocalEncryptedStore` (a directory from `SPIDY_VOICE_STORE_DIR`, outside the repo; dev and tests only) and a cloud blob driver once W52 provides storage.

## 4. Retention and deletion rules (proposal; counsel review in W41)

| Data | Kept | Deleted when |
|---|---|---|
| Recordings (objects + rows) | While the profile exists | Profile deleted, consent withdrawn, account deleted. The rows are kept with `object_key` cleared |
| Provider voice | While the profile is `active` or `inactive` | Same triggers; `voice.delete` job with retries; failure alerts |
| Consent clip | With the consent record | See `voice_consent_records` |
| Generated audio cache | 0 h by default, 24 h at most | Expiry sweep; profile deletion |
| Generation request rows, usage | 13 months | Monthly sweep |
| Verification challenges | 30 days | Daily sweep |

**Account deletion (W31)** runs `voice.delete` for every profile before the user row goes.

## 5. Migration notes

- **One revision**, `0016_voice` or later, as numbered at the time. It creates the tables, indexes and forced RLS policies and grants the worker role its columns.
- **The PostgreSQL isolation suite** gains these tables in `PROTECTED`, plus a cross-user test: user B cannot read or write user A's voice rows.
- **Downgrade** drops the tables; objects are left to the store's own sweep. This is documented in the ADR.
