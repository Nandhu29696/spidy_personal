# SPIDY Personal Voice: testing strategy

- **Status:** Plan, 10 Dec 2026.
- **Targets:** every number below is a **Target**, not a measured result. Measured results go in `SPIDY_TEST_REPORT.md`, with the date and the setup used.

## Ground rules

- **Synthetic voices only** in automated tests. Signals are generated in code; test speakers come from openly licensed TTS output that is labelled synthetic. No real person's voice is in the repo.
- **No live provider calls in CI.** Adapters are tested against recorded HTTP fixtures, with keys stripped. Live runs are manual and are recorded in the test report.
- **SQLite and PostgreSQL:** each feature has SQLite tests and PostgreSQL RLS tests, as for every other table.

## 1. Recording quality gates (the analyser)

| Measure | Accept if (Target) |
|---|---|
| Sample rate | ≥ 16 kHz, 44.1 or 48 kHz preferred |
| Clipping | ≤ 0.1% of samples at or above −0.1 dBFS |
| Loudness | RMS between −30 and −12 dBFS |
| Noise | Estimated SNR ≥ 25 dB |
| Speech | ≥ 70% of frames voiced |
| Length | 3 to 60 s per take; ≥ 3 min accepted in total for IVC (≥ 30 min for PVC) |
| Coverage | ≥ 6 of the 8 script categories |

**Tests:**
- Each gate is tested with generated signals:
  - silence;
  - a tone at −6 and −40 dBFS;
  - hard clipping;
  - white noise at a known SNR;
  - speech-like bursts with pauses.
- The analyser must give the expected verdict and reason codes. The thresholds come from settings, so they can be tuned without code changes.

## 2. Clone quality

Each check is measured per provider and per language, manually, then recorded:

| Measure | Method | Target |
|---|---|---|
| Speaker similarity | ECAPA cosine similarity, cloned output vs held-out reference clips | ≥ 0.75 |
| Naturalness | MOS, 5 or more listeners, 20 sentences | ≥ 4.0 |
| Intelligibility | WER of an STT transcript of the output vs the source text | ≤ 10% (en); measured and reported for ar, hi, ta |
| Pronunciation | Numbers, dates, currency (AED), names from the script | Reviewed; failures listed |

Languages the provider does not support are not tested; they route to the device voice.

## 3. Latency and load

| Measure | Target |
|---|---|
| Non-streaming speak, 200 characters | ≤ 2.5 s p95 |
| Streaming first audio byte | ≤ 800 ms p95 |
| Server overhead (excluding provider) | ≤ 100 ms p95 |
| Concurrency | 50 simultaneous streams per instance with no errors on the fake provider |

**Tools:**
- a load script against the fake provider, which injects a configurable delay;
- the real provider measured with a small manual run.

## 4. Failure and fallback

Each failure case must fall back to the device voice, or show a clear message:
- provider timeout;
- 5xx;
- 429;
- a malformed stream;
- the network dropping mid-stream.

| Case | Expected |
|---|---|
| Provider down | `503 voice_provider_unavailable`, `Retry-After`; the app speaks with the device voice and labels it |
| Quota or budget reached | `429`; the device voice |
| Echo guard | `409 voice_echo_blocked`; the device voice; a trace event |
| Cancel | Stream closed in ≤ 200 ms; the usage row reflects only what was sent |
| Training job failure | Retries with backoff, then `failed` with a reason; no half-active profile |

## 5. Security and privacy

**Storage:**
- No audio bytes in any DB row: a test scans every voice table's columns after a full flow.
- The objects on disk are ciphertext: the test checks they have no RIFF or ID3 header and do not decrypt with another user's key.
- Deleting a profile removes its objects, its cache and its provider voice (the fake provider records calls).

**Consent and authorisation:**
- With no consent, every voice route except consent returns `409 voice_consent_required`.
- Withdrawing consent deactivates profiles at once.
- Training and activation require an L4 step-up; a token without it gets 403.
- Deletion needs L3 approval; deactivation needs none.
- User B gets 404 for user A's profile, recording, message and generation, over HTTP and under PostgreSQL RLS.

**Misuse:**
- `speak` with a `text` field returns 422.
- `speak` with a user-role message, or another user's message, returns 404.
- The echo guard trips at 8 or more consecutive words, or 40% overlap, with the user's own messages from the last 7 days.
- Verification rejects a different synthetic speaker, and locks the profile after 3 failures.
- **Secrets:** the provider key never appears in logs, traces or Problem Details (a log-capture test).

## 6. App tests

**Web (headless Chrome, port-8002 scratch build, as for earlier slices):**
- the consent flow;
- the recorder, using a fake media stream;
- the take verdicts;
- the approval cards;
- the playback badge;
- the fallback label.

**Android:**
- recording and playback on the user's phone, once the phone check resumes;
- until then, the result is recorded as "not run".

**Arabic:** the layout is checked right-to-left in Arabic for every voice screen.

## 7. Release checklist for voice

Before any real user's voice is accepted:
- W59 (data gate) clears;
- counsel reviews the consent statement and retention (W41);
- the provider's data processing terms are reviewed;
- the cross-border consent wording is approved;
- the gates in sections 1 to 5 pass and are recorded in the test report.
