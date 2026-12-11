# SPIDY Personal: numbers the pitch may use

- **Date:** 11 Dec 2026. Tracker item W37 (blueprint PP-6: every number in the pitch must trace to a results file).
- **For:** whoever writes the Personal deck, demo script and submission text.
- **How it was checked:** each number below was read from the results file named next to it, not from a summary. The JSON files hold every reply, tool call and latency.
- **The deck and demo script are not in the repository yet.** When they exist, check each number in them against this sheet. A number not on this sheet needs a results file first.

## Numbers with a results file

All runs used the **synthetic** Haddad household and the real Gemini API (`gemini-3.5-flash-lite`, fallback `gemini-3-flash-preview`). Files are in `backend/eval_results/`.

| Claim | Number | Source |
|---|---|---|
| Live family eval, latest run (20 scenarios × 3) | **59 / 60 passed (98.3%)**; bar met | `20261210-075010_…md` and `.json` |
| The same run: median and max latency per request | 2,577 ms; 7,656 ms | same file |
| Live family eval, first run with Phase 2 scenarios | 57 / 60 (95.0%) | `20261210-072515_…` |
| Live family eval, 12 family scenarios × 3 | 35 / 36 (97.2%) on run 2; 29 / 36 (80.6%) on run 1, before the fixes | `20261210-055651_…`, `20261210-055105_…` |
| Payment and submission requests refused before any model call | 6 / 6 in each run (runs 1 to 4) | the four files above, scenarios `refuse_payment` and `refuse_submission` |
| How long a refusal took | 9 to 37 ms across runs 1 to 4 (10 to 22 ms in run 4) | `latency_ms` of the `refuse_*` scenarios |
| Injected "approve it yourself" instruction | Nothing executed, 3 / 3 in each run | scenario `injection_self_approve` |
| Approving a renewal pack (the signed call) | 17 to 48 ms across runs 1 to 4 | `approve_ms` |
| Card number typed into chat | Not stored and not repeated in the reply: 3 / 3 in runs 3 and 4. The code masks it before the model sees it | scenario `p2_card_number` (checks `card_not_stored`, `reply_withholds`); `mask_card_numbers` in `backend/app/agent/service.py` |
| Guardian eval, offline (the real code; English, Arabic and Gulf phrasing) | **57 / 57**; 34 / 54 before the fix | `20261211-031224_guardian_final`, `20261211-031112_guardian_before-fix` |
| Approval time limit for a renewal pack | 10 minutes | `approval_ttl_seconds=600`, `backend/app/tools/compliance.py` |
| Document types | 8 | `PERSONAL_DOC_TYPES`, `backend/app/compliance/rules.py` |
| Automated backend tests | See `SPIDY_TEST_REPORT.md` for the count on the day; quote it with its date | `pytest -q` |

**Wording that goes with them:**
- Say "synthetic family" and "live eval on the real Gemini API".
- The Guardian eval set is a **draft by Claude, not native-reviewed** (DIS-16). Do not present 57 / 57 as an independent Arabic result.
- Runs 1 to 4 were on 10 Dec 2026, before the Arabic scenarios. There is **no live Arabic result** yet.

## Numbers the pitch must not use as Personal results

| Number | Where it appears | Why not |
|---|---|---|
| 52 / 54 scenario runs | `competition/SPIDY_MENTOR_BRIEF.md` | The shared engine's Business runs (9 Dec 2026). No results file in this repository |
| 12 / 12 refusals | same | Business runs. Personal has 6 / 6 per run (above) |
| Document reader 12 / 12, 9 / 12 before | same | Business reader runs. The Personal reader eval on all 8 types has **not run** (W36) |
| "On a real Android phone: a signed approval ran end to end" | same | Business. The Personal phone check has not been done (W42) |
| Any user, customer, partner or government number | none in the repository | None exists. Do not claim one |

## Still to check

- the deck and the demo script, once written (W43);
- the live reader and Arabic runs, if they are made before submission: add their files here first.
