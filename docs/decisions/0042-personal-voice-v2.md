# 0042. Personal voice V2: takes of the script lines, their quality reports, the progress meter

- **Status:** Accepted (11 Dec 2026). Tracker item W72, phase V2 of `docs/voice/VOICE_AI_IMPLEMENTATION_ROADMAP.md`. Built under ADR 0025 (D-V1, D-V2, D-V3) on top of ADR 0041 (V1).
- **Phase:** add-on ([MVP+]). Blueprint references: §10.2 and §10.5 (levels and approvals), §10.4 and §12.6 (encryption), §12.7 (RLS).

## Context

- After V1, a user with voice consent can keep up to 2 draft voices, but cannot record anything for them.
- V2 is the last phase that needs no provider account. Training (V3) needs ElevenLabs or another provider. D-V2 still applies: synthetic voices only until the data gate (W59).

## Decision

1. **Takes** (`POST`, `GET /me/voice/profiles/{id}/recordings`; `DELETE /me/voice/profiles/{id}/recordings/{rid}`):
   - **Format.** A take is a 16-bit PCM WAV of one script line, sent as base64 in JSON with an optional `script_line_id`. This is the same format as the consent clip (DIS-19), up to 10 MB.
   - **Checked at once.** The server analyses the take while the request waits and answers **201** with the take, its quality report and the profile's progress. The API spec's `202` plus a `voice.analyse` job is not used (DIS-20).
   - **Only accepted takes keep audio.** Their audio is sealed with the user's voice data key, as the consent clip is. A rejected take keeps its row and its report, with no audio, so the owner can see why it was rejected.
   - **Duplicates.** The same bytes twice in one profile are refused with `409 recording_duplicate`, using the SHA-256 of the bytes.
   - **Script lines.** An unknown script line is `422 script_line_unknown`.
   - **Deleting a take.** A take is deleted at once, as a signed L1 write: its object, its row and its report go together (API spec §3).
   - **Locked states.** Takes can be added or deleted only while the voice is `draft`, `collecting` or `ready_to_train`. Otherwise the answer is `409 voice_profile_locked`.
2. **Progress and states:**
   - **What counts.** Progress counts the accepted seconds and the script categories they cover. Each profile response carries `progress`: accepted seconds, the target, categories covered, needed and in total, accepted takes, and the list of categories covered.
   - **States.** A voice is `draft` with no takes and `collecting` with some. It becomes `ready_to_train` once it has 180 s of accepted speech covering 8 of the 10 categories. Both numbers are Targets.
   - **Moving back.** Deleting a take can move a voice back from `ready_to_train` to `collecting`.
   - **Take length.** A take must be 2 to 30 s long (a Target).
3. **Deleting a voice:**
   - **L3 approval.** If the voice keeps the audio of any take, deleting it is the L3 proposal `voice_profile_delete`, approved on a signed device. The request answers **202** with the PendingAction. The tool is app-only and never shown to the model or to MCP clients.
   - **On approval.** Approving erases the takes' objects, clears their keys and marks the voice `deleted`. The take rows stay as metadata, as database design §4 says.
   - **Nothing to lose.** A voice that keeps no audio is still deleted at once (200). That includes a voice whose takes were all rejected.
   - **DIS-19.** This closes DIS-19's open point.
4. **Withdrawal.**
   - Withdrawing `voice_clone` now also erases the audio of every take, and keeps the rows.
   - Withdrawing `voice_clone_cross_border` switches the voices off but keeps the takes: they never left the server.
5. **Export and erasure.**
   - The data export (L4) lists each take's line, length, status, verdict and reasons, and whether its audio is kept. It never includes the audio.
   - Account erasure already removes the user's whole folder in the voice store. The rows go through the FK cascade.
6. **Database.**
   - Migration `0025` adds `voice_recordings` (unique per profile and SHA-256) and `voice_quality_reports` (one per take) in schema `personal`, each with forced RLS `user_id = app_current_user()`.
   - The approval runs as the app role, and the PostgreSQL test covers that path.
7. **App.**
   - **Each voice in the Personal voice card shows:**
     - a progress meter;
     - "Record lines", which opens the takes panel;
     - Delete.
   - **The takes panel:**
     - shows the next line still without an accepted take, with its number and category;
     - records it with "Record this line", and "Stop and check" sends it;
     - shows the verdict with the reasons;
     - moves to the next line;
     - lists the takes, each with its own Delete.
   - **Deleting a voice with takes** places the L3 approval among the others at the top of More. The approval card says which voice and how many takes. The English uses plural forms; the Arabic is a draft.
8. **Web check.**
   - `webcheck/checks/voice.py` now also records a take of line 1 from Chrome's fake microphone and checks the verdict, the meter and the encrypted object.
   - It then deletes the voice through the L3 approval card and checks that the take's audio is gone and its row kept.

## Consequences

- **What V2 completes.** All of the voice work that needs no provider account is now built: consent, voices, takes, quality and progress.
- **The analyser.**
  - Its thresholds are still the V1 Targets. They are checked only on synthetic signals: a tone with pauses passes, silence, noise and clipping fail.
  - It cannot tell speech from a tone, or one speaker from another (V4). Calibrating it needs real voices, which D-V2 forbids until the data gate.
- **Not built yet:**
  - V3: training, needing a provider account and the cross-border consent;
  - V4: verification and activation;
  - V5: speaking replies, settings and usage.
