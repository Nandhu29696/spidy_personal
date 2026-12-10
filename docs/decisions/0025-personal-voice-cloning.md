# 0025. Personal voice cloning: provider, data and scope

- **Status:** Accepted (10 Dec 2026). The user said "yes, approve all three" to decisions D-V1, D-V2 and D-V3 as recommended in `docs/voice/SPIDY_PERSONAL_VOICE_AI_ARCHITECTURE.md` §17.
- **Phase:** add-on after Phase 1 Priority 1 and 2 work. The user's brief is `PERSONAL VOICE CLONING.md`; the plan is in `docs/voice/`.

## Context

The user asked for SPIDY to reply in the account owner's own cloned voice. A voice is biometric personal data under the UAE PDPL. Using it needs:
- explicit consent;
- a lawful route for any transfer abroad;
- strong safeguards against misuse, since a clone can impersonate the owner.

The production data gate (W59) is still open: the user stays on Render and Neon, so only synthetic data is allowed.

## Decision

1. **D-V1, provider.** ElevenLabs is the first provider:
   - the quick clone (IVC) first, then the higher-quality clone (PVC);
   - behind a `VoiceCloneProvider` interface, so self-hosted Chatterbox (MIT licence; no Tamil) can be added as the tested alternative;
   - an application for Azure personal voice can be made in parallel;
   - the provider key comes from the environment only.
   - Using ElevenLabs needs a provider account, which is a paid service. Opening one is the user's step.
2. **D-V2, real voices.** Until the data gate (W59) clears, only synthetic voices are used, in tests and in demos. Nobody's real voice is recorded, stored or sent to a provider before then.
3. **D-V3, scope and order.**
   - Voice cloning is an add-on ([MVP+]), to be priced as a metered extra once billing exists (W39).
   - Building starts after the Priority 1 and 2 items in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`:
     - first V1 (consent, profiles, the provider interface with a fake provider);
     - then V2 (recordings and quality checks);
     - V3 (training with the provider) when a provider account exists.
   - It is never built on the competition branch.

## Safeguards that come with the decision

These are fixed by this ADR; the detail is in the plan:
- **Only the owner's voice:**
  - append-only consent, with a statement version, the typed name and a spoken consent line;
  - a separate consent for transfer abroad;
  - an ownership check: a random 8-word challenge read aloud, plus a speaker match.
- **Approval levels:**
  - training and switching on a voice are L4, with a passkey step-up;
  - deleting a voice is L3;
  - switching it off is L1, with no approval.
- **Only SPIDY's own replies are spoken:**
  - speaking takes the id of a reply message, never free text;
  - a guard refuses to speak a reply that repeats the user's own recent words (8 or more consecutive words, or 40% overlap).
- **Storage:**
  - audio is never stored in database rows;
  - recordings are encrypted with a per-user key;
  - generated audio is not kept unless the user turns on a cache of at most 24 hours.
- **Disclosure:** every played clip is marked as an AI voice, and the app falls back to the device voice with a visible label.

## Consequences

- **No voice code for now.** Voice code waits until the Priority 1 and 2 slices are done.
- **Counsel review before real voices.** Before any real voice, counsel must review the consent statement, the retention rules and the provider's data terms (W41).
- **Voice data is stored in the US.** ElevenLabs keeps voice data in the US unless the account is on the Enterprise plan. The cross-border consent must say so.
- **Costs are estimates.** Cost figures in the plan are estimates from published prices, not measured.
