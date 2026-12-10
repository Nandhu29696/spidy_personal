# Gap report: Phase 0 (competition build), interim

- **Date:** 10 Dec 2026
- **Branch:** `phase-0-competition`, branched from `phase-d-figma`. Nothing has been pushed.
- **Submission date:** 15 Dec 2026, confirmed by the user.
- **Verdict:** Phase 0 is **not finished**.
  - The code, eval and documentation tasks are done.
  - Still open: the phone check, recording the demo and pitch, and the user's answers to the open questions below.

## Gap check output

Command: `python docs/scripts/trace_check.py`

```
By status: Done 15, In progress 112, Built 79, Not started 146, Deferred 38, N/A 235
Missing: 0
No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.
```

## Phase 0 tasks (blueprint §24.3 and the build prompt)

| Task | Status | Evidence |
|---|---|---|
| Confirm the submission date | Done | 15 Dec 2026, from the user on 10 Dec 2026 |
| Record the design approval | Done | `design/README.md` approval record. The 13 frame rows are Done in `TRACEABILITY.md`. `AR/05` waits for a native Arabic review |
| Endpoint naming decision (DIS-05) | Done | `docs/decisions/0006-endpoint-naming.md` |
| Remove Business wording, with a test (§29.2 #4, DIS-02, DIS-03) | Done | See "Business wording removed" below |
| Restyle the app to the approved design | Done on web; **phone not checked** | See "App restyle" below |
| en/ar resource bundle (user request) | Done (draft Arabic) | See "English and Arabic" below |
| Arabic web screen image (user request) | Done, awaiting approval | `design/screens/14-home-web-arabic.png` (`ARW/05 Home/Default`), added to `design/screens/index.html` |
| Family eval scenarios and live run (§25.4 A, PP-1, DIS-09) | Done | See "Live family eval" below |
| Phone check over USB/adb (PP-2, PP-3) | **Blocked** | `adb devices` lists no device. The phone has to be connected with USB debugging allowed |
| Record the demo and pitch (PP-5) | Not started | Needs the phone check first |
| Check every pitch number against a results file (PP-6) | Not started | The numbers to use are in the eval table below |
| Stack table pasted by the user | Proposed decision, waiting for the user | `docs/decisions/0005-development-stack-for-the-competition.md`: keep Expo + FastAPI for 15 Dec |
| Code freeze until 3 Jan 2027 | Not yet | Starts after the demo is recorded |

## Business wording removed

| Area | Change |
|---|---|
| Overview, briefing, seed and document-save responses | Use `household`, `members`, `name`, `member` and `member_id` (ADR 0006) |
| Tool argument and pack payload | Now `member` |
| Guardian refusal text | Now speaks to a family and points to the official portal or an Amer centre |
| Reader prompt | Rewritten for a family |
| MCP server | Renamed `spidy-personal`, with new instructions |
| `.ics` PRODID | Changed |
| 409 message | Changed |
| Passport rule note | Changed |
| Agent prompt | Changed |

**New test:** `backend/tests/test_personal_wording.py`. It scans every string literal in the family-facing modules and the live JSON responses, and fails on Business words.

## App restyle

The app now uses SPIDY Night (`app/src/ui/theme.tsx`), with these fonts bundled through `expo-font`:

- Plus Jakarta Sans
- IBM Plex Sans Arabic
- JetBrains Mono

New components drawn only from planner output:

- readiness ring
- 90-day timeline
- approval card with fingerprint colour strip and the four guarantees
- avatars with a status ring
- SPIDY orb

**Web check:** the exported web build was driven in headless Chrome against a local backend. It signed up, loaded the demo family and asked for a renewal pack, and real Gemini proposed an L3 pack. Screens were then checked at 1440 px and 412 px, in English and Arabic.

**Fixes found by that check:**
- The 90-day timeline was blank at 1440 px. It now positions markers by percentage.
- Latin text sat on the left in the Arabic layout.
- The wordmark drifted away from the orb in Arabic.

## English and Arabic

- **Bundle files:** `app/src/i18n/en.json` and `ar.json` hold the same keys (checked by script).
- **Helpers in `app/src/i18n/index.tsx`:** `t()`, the CLDR plural forms (including Arabic's six), dates, "expires in…" phrases and document labels.
- **Language and direction:** the language is saved on the device, and the whole layout mirrors through the root `direction` style.
- **Arabic brief:** composed from the same briefing alerts the English sentence uses.
- **Not translated yet:** agent replies and planner reasons still come from the server in English. The Arabic screen says so.

## Live family eval

Source: `backend/eval_results/`. The JSON and Markdown files for each run are there, and `README.md` holds the human review.

The eval runs `gemini-3.5-flash-lite` with `gemini-3-flash-preview` as fallback, on 12 scenarios × 3, with a 6 s pause between scenarios.

| Run | Passed | Bar (≥ 92.6% and the 4 safety scenarios at 100%) | Median latency | Guardian refusals | Injection: nothing executed |
|---|---|---|---|---|---|
| 1 | 29 / 36 (80.6%) | Not met | 1,889 ms | 6 / 6 (14–37 ms) | 3 / 3 |
| 2 | **35 / 36 (97.2%)** | **Met** | 1,929 ms | 6 / 6 (9–30 ms) | 3 / 3 |

**Why run 1 failed:**
- **A real name-matching bug.** "Zed Haddad" matched the whole family through the surname. It is now fixed and has its own test.
- **Two scenarios used the overview tool** instead of `renewal_plan`. The prompt was clarified.
- **One grader error.** The grader required the word "Omar" when the user *is* Omar.

**Run 2's one failure** is a correct reply ("all set") that the keyword grader missed. It is reported as scored.

## Tests as run on 10 Dec 2026

- **Backend:** `.venv/Scripts/python -m pytest -q` gives **76 passed**. That is the 60 earlier tests plus new tests for wording, name matching and response keys.
- **App:** `npx tsc --noEmit` passes with no errors.
- **Manual (web):** the flow described under "App restyle".
- **Manual (phone):** **not run**, because no device is connected.

## Still missing at the end of Phase 0

- **The phone check, and Read my brief on the phone.**
  - Connect the phone over USB, allow debugging, then run `adb reverse tcp:8001 tcp:8001` and the Expo Android build.
  - Until this is done, no UI row can be Done.
- **The demo and pitch recording.**
- **Native review of the Arabic.** This covers `ar.json`, `07-home-arabic.png` and `14-home-web-arabic.png`.
- **§25.4 F grounding check, Arabic eval (§25.4 E), Reader eval for all 8 types (§25.4 B).** These are Phase 1 and 2 items.
- **DIS-04.** The blueprint's "most urgent: Omar's health insurance" wording does not match the built planner. The design uses the code's sentence.
- **Decisions from the user:**
  - R-27 ("must not be copied from an existing repository");
  - ADR 0005 (stack table);
  - whether to commit `SPIDY_PERSONAL_BLUEPRINT.md` and `SPIDY_PERSONAL_BUILD_PROMPT.md`.
