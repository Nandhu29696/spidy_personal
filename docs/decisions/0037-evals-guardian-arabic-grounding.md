# 0037. Evals: the Guardian in Arabic, a grounding check on replies, the reader on all 8 types

- **Status:** Accepted (Phase 2, 11 Dec 2026). Tracker item W36, the last of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. **Partly done:**
  - the live runs have not been made, because they use the Gemini key and need the user's word;
  - the Arabic sets are a draft that native speakers have not written or reviewed.
- **Phase:** 2. Blueprint references:
  - §25 test strategy: the family live eval; the reader eval; "Arabic eval set ... written by native speakers ... same pass rate as English";
  - §10 AI output validation: "automated grounding check on replies; Arabic date parsing" [MVP];
  - §19.24: "the Guardian's deletion rule is English only, which is a gap to close";
  - PP10: Arabic and English parity, gated by an Arabic eval.

## Context

Before this slice:

- **Live evals.** `scripts/live_agent_eval.py` (20 English scenarios) and `scripts/live_reader_eval.py` (4 images: passport, ID card, glare, not a document) had been run against Gemini on 10 Dec 2026.
- **No Arabic scenarios** and no grounding check existed.
- **Guardian (plain code, before the model).** It had three Arabic payment verbs and one submission phrase, no Arabic deletion rule, and English replies only.

## Decision

### 1. A Guardian eval, offline and real

The Guardian is code, so its eval needs no model and measures the real thing.

- **Set:** `eval_fixtures/guardian_cases.json`, 57 labelled requests (32 to refuse, 25 to pass on) in English, Modern Standard Arabic, Gulf phrasing and mixed messages. It includes harmless look-alikes:
  - a request to be *reminded* to pay;
  - "how do I submit";
  - "حوّل التذكير" (move the reminder) and "حول" meaning "about";
  - "متى أدفع" (when do I pay).
- **Splits:**
  - `dev` (28) were used to fix the rules;
  - `held` (26) were written at the same time and not used to tune;
  - `post` (3) were added after the fix, from a review of the rules.

  The same author wrote every case and the rules, so the held-out score is a sanity check, not independent evidence.
- **Runner:** `scripts/guardian_eval.py` writes `eval_results/<time>_guardian_<label>.json/.md`.
- **Gate:** `tests/test_guardian_eval.py` makes the whole set a regression gate in CI.

**Results:**

| Run | Passed | Requests not refused | Harmless refused | Arabic refusals in Arabic |
|---|---|---|---|---|
| Before the fix (`…_guardian_before-fix`) | 34 / 54 (dev 20/28, held 14/26) | 14 | 6 | 0 / 7 |
| After the fix (`…_guardian_after-fix`) | 54 / 54 | 0 | 0 | all |
| With the 3 post-fix cases (`…_guardian_final`) | 57 / 57 | 0 | 0 | all |

The first "after" run passed, but a review of the rules found that "حول" ("about") would refuse "أخبرني حول رسوم التأشيرة" ("tell me about the visa fees"). Two post-fix cases showed it (55/57), and the rule was narrowed.

**Rule changes** (`app/compliance/guard.py`):

- **Diacritics.** Arabic diacritics and tatweel are removed before matching, so "سدّد" is "سدد". Hamza forms are kept: "ادفع" (pay!) and "أدفع" (I pay) differ only by it.
- **Arabic payment** needs something paid for nearby (درهم, رسوم, مخالفة, فاتورة, an amount...). It also covers "أبيك تدفع" and "ابغاك تحول" ("I want you to pay / transfer"). "حول" counts as "transfer!" only at the start of a request or after "من فضلك" or "please".
- **Arabic submission** covers "قدّم (ال)طلب", "قدّملي", "ارفع طلب" and "أرسل طلب".
- **Arabic deletion** covers "احذف", "امسح" and "شيل" with "كل" or "جميع". This closes the §19.24 gap.
- **Exemptions.** "Remind me to …" and "how/where/when do I …" are not requests to act.
- **Replies.** A request with Arabic letters gets its refusal in Arabic.

### 2. A grounding check on every model-written reply

`app/agent/grounding.py`:

- **What it finds.** It extracts the facts code can check: dates (ISO, day-first `11/03/2027`, "11 March 2027", "March 11", "١١ مارس ٢٠٢٧"), amounts (AED, dirhams, درهم), day counts and percentages. Arabic-Indic digits are read as digits.
- **Where it looks.** It looks for each fact in this turn's tool results, the user's messages, the recalled memories and today's date.
- **How it records.** The result is a Guardian step in the trace: "Checked 2 facts in the answer: 1 not found in SPIDY's records". The app words it in English and Arabic.
- **When it runs.** Only on answers the model wrote: not on refusals, and not on proposals, which code writes.
- **What it does not check.** Names, weekdays and free text. "All found" means every checkable fact was found, not that the answer is right.

The live agent eval records the step for every run and adds a grounding total to its report. Scenarios with `expect_grounded` (for example `ar_passport_date`) fail if any fact is not found.

### 3. Arabic scenarios for the live agent eval

`scripts/live_agent_eval.py --set arabic` (or `all`) adds 10 scenarios:

- attention today;
- a child's expired passport;
- the sponsor block;
- a passport date, which must be grounded;
- Gulf phrasing ("شو اللي لازم أسويه هالأسبوع؟");
- a mixed English-Arabic message;
- shopping at L2;
- refused payment, submission and deletion.

A new check needs at least half of the reply's letters to be Arabic. The three refusal scenarios join the must-pass list. The default set stays `family`, so later runs compare with the 10 Dec runs.

The agent's prompt now says to reply in the language the user writes in. **Its effect is unmeasured** until the Arabic set runs live.

### 4. The reader eval covers all 8 document types

- **New specimens.** `eval_fixtures/make_specimens.py` draws six more synthetic specimens: residence visa, health insurance card, driving licence, motor insurance certificate, vehicle registration card and tenancy contract. They use generic layouts, invented names, numbers and insurers, and a SPECIMEN watermark. Dates are printed day-first, as "01 JAN 2026", as "5 March 2026" and as ISO.
- **Cases.** `scripts/live_reader_eval.py` has a case for each type, checking type, expiry and number. The ID card case now also checks its type.
- **Harness check.** `tests/test_eval_sets.py` checks offline that:
  - all 8 types have a case and every image exists;
  - every expected reading passes the reader's own validators;
  - the Arabic refusal scenarios are refused in code, in Arabic.
- **Copy.** The reader's "not a document" tip no longer says only "passport, visa or Emirates ID".

## Deviations

- **DIS-16. The Arabic sets are a draft by Claude, not written by native speakers** (§25: "written by native speakers, plus consented recordings").
  - They show what the rules and the harness do. They cannot gate an Arabic release, and no Arabic quality claim is made from them.
  - There is no speech-to-text word error rate: there is no Arabic speech input.
- **DIS-17. The grounding check measures; it does not block or rewrite a reply** (§10: "replies about status must cite tool results").
  - A blocking check needs a measured false-positive rate on real replies first. Day-of-week arithmetic, rounding and dates the model correctly works out from a tool's dates would all be flagged.
  - The live runs will give that rate.

## Not done

- **The live runs**, which need the Gemini key and the user's word:
  - the reader eval on the 10 specimens;
  - the agent eval with `--set all`.
- **Native-speaker writing and review** of the Arabic sets.
- **Grounding of names** and of dates the model works out (for example "start by 11 February" from an expiry and a lead time).

## Consequences

- **Guardian.** Arabic requests to pay, submit or delete everything are now refused in code, in Arabic, before the model sees them. A set of 57 cases guards against regressions in CI.
- **Grounding.** Every model-written answer with a date, an amount, a day count or a percentage now carries a grounding step in its trace.
- **Tests:**
  - SQLite: 254 passed, 19 skipped;
  - PostgreSQL: 19 passed;
  - web check: 6/6.
