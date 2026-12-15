# 0041. Personal voice V1: consent, draft voices, the provider interface, an encrypted store

- **Status:** Accepted (11 Dec 2026). Tracker item W72, phase V1 of `docs/voice/VOICE_AI_IMPLEMENTATION_ROADMAP.md`. It is built under ADR 0025 (D-V1, D-V2, D-V3, approved by the user on 10 Dec 2026), after the Priority 1 and 2 work, as D-V3 says.
- **Phase:** add-on ([MVP+]). Blueprint references: §10.2 (levels), §10.4 and §12.6 (encryption), §12.7 (RLS).

## Context

- The voice plan in `docs/voice/` splits the work into V1 to V8. V1 and V2 need no provider account and no real voice: they use a fake provider and synthetic audio.
- D-V2 says that no real voice may be recorded, stored or sent anywhere until the production data gate (W59) clears. The user stays on Render and Neon, so the gate is still open.

## Decision

1. **Off unless turned on.** `SPIDY_VOICE_ENABLED` is false by default, so the deployed demo offers no voice recording. `GET /me/voice/consent` always answers, with `enabled`. When the feature is off, every other voice route is a 404 `voice_not_enabled`. The app's card says the feature is off and why.
2. **Consent** (`GET`, `POST /me/voice/consent`; `DELETE /me/voice/consent/{purpose}`):
   - Records are append-only in `voice_consent_records`. A withdrawal is a new row.
   - Each record holds the statement version and the SHA-256 of the exact text shown, the typed name, the device, and a keyed hash of the IP address (never the address).
   - **Typed name.** The typed name must match the name on the account holder's own person record in their household, ignoring case, spaces, punctuation and accents. The `users` table has no name; this is the nearest the account has.
   - **Spoken line.** The spoken line is checked by the quality analyser and kept encrypted in the voice store.
   - **Cross-border consent.** `voice_clone_cross_border` needs `voice_clone` first. It is refused as not needed while the provider is the fake one, which sends nothing abroad.
   - **Withdrawal.** Withdrawing either purpose switches every profile off at once.
   - **Draft statement.** The statement text is a draft for legal review (W41).
3. **Profiles** (`POST`, `GET /me/voice/profiles`, `GET`, `DELETE /me/voice/profiles/{id}`):
   - A profile needs consent in force. It starts as a `draft`.
   - A user may keep 2 profiles, a Target from the API spec.
   - Another user's profile is a 404.
   - Training, verification and activation are not in V1.
4. **Script.** `GET /me/voice/script?lang=en` returns 20 English lines in 10 categories. The names, numbers and dates in them are invented. Other languages come in V6.
5. **Provider interface.**
   - `VoiceCloneProvider` covers `create_voice`, `synthesize` and `delete_voice`.
   - `FakeVoiceProvider` is a MOCK. It records its calls and speaks a sine tone, and the API and app label it as a mock.
   - ElevenLabs (D-V1) waits for a provider account (V3).
6. **Storage.**
   - **Objects.** Audio is never stored in a row. It is an object, `nonce | AES-256-GCM`, with the object's key as associated data.
   - **Voice data key.** The object is sealed with the user's voice data key. That key is kept only wrapped by `SPIDY_DATA_KEY` in `voice_keys`.
   - **Wrap label.** The wrap uses its own label (`voice-dek|`), so a household key and a voice key cannot stand in for each other.
   - **Rotation.** `python -m app.ops.data_key verify`, `check-backup` and `rotate` now cover voice keys too. `--new-deks` leaves them as they are, because their objects are files.
   - **Location.** `LocalEncryptedStore` writes under `SPIDY_VOICE_STORE_DIR` and refuses a folder inside the repository. A cloud driver comes with W52.
   - **Erasure.** When an account is erased (ADR 0032), the purge removes the user's voice objects. The rows go through the FK cascade.
7. **Audio format.**
   - The app records in the browser and converts the recording to 16-bit PCM WAV with Web Audio before sending it. The server then needs no decoder.
   - Clips are base64 in JSON, as document scans are, not multipart (DIS-19).
   - Android recording waits for a development build and the phone check (W42).
8. **Quality analyser** (`app/voice/audio.py`):
   - It is energy-based. It measures the level (RMS and peak), clipping, speech as 20 ms frames 10 dB above the quiet floor, and an SNR estimate.
   - It gives reasons: `too_quiet`, `too_loud`, `clipping`, `noisy`, `too_little_speech`, `too_short`, `too_long` and `low_sample_rate`.
   - Every threshold is a Target, to be calibrated in V2. It cannot tell speech from a tone, and it does not tell one speaker from another (V4).
9. **Database.**
   - Migration `0024` adds `voice_consent_records`, `voice_profiles`, `voice_settings` and `voice_keys`, in schema `personal`.
   - Each table has forced RLS: `user_id = app_current_user()`. The worker role gets nothing.
   - On downgrade the tables are dropped and the objects stay. Clear them by deleting `SPIDY_VOICE_STORE_DIR/voice/`.
10. **Deleting a profile.** A profile with no recordings and no provider voice is deleted at once, as a signed L1 write, because there is nothing to lose. Once recordings exist (V2), deleting becomes the L3 proposal of the API spec (DIS-19).
11. **Web check.**
    - `webcheck/checks/voice.py` runs with Chrome's fake microphone, which plays a generated tone file. The server runs with voice on, with a store under the run's output folder.
    - The check covers consent with the typed name and a recorded line, the encrypted object, a draft voice, and withdrawal.

## Consequences

- No real voice can reach the server unless someone turns the feature on, and the card tells them not to record a real one.
- **Voice keys and rotation.** Key rotation and backup checks now include voice keys. The rotation role must own `voice_keys` as well; on Render that role is the migration owner, which it already is.
- **Not built yet:**
  - V2: recordings of the script, their quality reports and the progress meter;
  - V3: training through a provider;
  - V4: verification and activation;
  - V5: speaking replies, settings and usage.
- **Before any real voice:** the statement, the retention rules and the provider's terms still need counsel review (W41).
