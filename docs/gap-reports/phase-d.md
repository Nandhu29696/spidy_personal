# Gap report: Phase D (Figma screens), interim

- **Date:** 10 Dec 2026
- **Branch:** `phase-d-figma`
- **Verdict:** Phase D is **finished**: the user approved the sample screens on 10 Dec 2026 ("approved, start phase 0"). One item carries into Phase 0 and later: a native speaker's review of the Arabic.
- **Update 4, 10 Dec 2026:** approval recorded in `design/README.md`; the 13 approved frames are Done in `TRACEABILITY.md` (AR/05 stays In progress until the native Arabic review). At the user's request an Arabic web Home image was added (`design/screens/14-home-web-arabic.png`, `ARW/05 Home/Default`), which awaits approval.
- **Update 2, 10 Dec 2026:** at the user's request ("we should win the competition") the screens were restyled to the new **SPIDY Night** theme (ADR 0004, DD-29 to DD-31). Contrast check: 58 `core` pairs and 66 `brand` pairs pass.
- **Update 3, 10 Dec 2026:** at the user's request ("web page also show image") web versions were added for Chat, Documents, Approval, Tasks and Finance (`design/screens/09-…` to `13-…`), plus a gallery page `design/screens/index.html`. 13 images now cover 14 frames.
- **Update, 10 Dec 2026:** the user waived the Figma file ("No need figma, just create some sample screens img"). D3 is now 8 sample screen images in `design/screens/`, rendered from HTML that uses the tokens and the spec copy. The rest of the 240 frames are no longer drawn; those states are built in code from `FIGMA_SPEC.md`.

## Gap check output

Command: `python docs/scripts/trace_check.py`

```
Blueprint items required: 625; rows in TRACEABILITY.md: 625
By status: Done 0, In progress 119, Built 79, Not started 148, Deferred 38, N/A 241
Missing: 0
No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.
```

Every blueprint item has a row, so nothing is missing from the matrix. "Missing" below means missing from the Phase D deliverable.

## Phase D step status

| Step | Status | Evidence |
|---|---|---|
| D1 Design tokens | Done | `design/tokens.json`, `design/contrast-pairs.json`. `python design/scripts/check_contrast.py` reports 54 of 54 allowed pairs pass, 7 forbidden pairs confirmed failing, 24 blueprint ratios recomputed within ±0.02. A negative test (adding `muted` on `panel2`) exits 1 |
| D2 Figma build spec | Done (draft for review) | `design/FIGMA_SPEC.md`: 7 pages, 29 components, 18 screens, 240 named frames, 9 flows |
| D3 Create the Figma file | **Replaced** by sample screens (user waiver, 10 Dec 2026) | `design/screens/01-home.png` to `08-home-web.png`, from `design/screens/src/*.html` via `python design/scripts/render_screens.py`. Covers `M/05 Home/Default`, `M/06 Chat/Thread-Approval` and `Thread-Refusal`, `M/15 Documents/MemberDetail`, `M/16 Approval/L3-Review`, `M/11 Tasks/Default`, `M/12 Finance/Default`, `AR/05 Home/Default`, `W/05 Home/Default` |
| D4 Design review and approval | **Waiting for the user** | Each image was rendered and checked by eye; fixes made: Arabic frame clipped in RTL, the L3 tag wrapping, a floating button covering text, a faded done-task below contrast, and two invented dates removed. Approval is recorded in `design/README.md` |

## 1. Missing items (Phase D cannot finish until these exist)

1. **User approval of the 13 sample screens**, with the date recorded in `design/README.md`.
2. **Native Arabic review** of the RTL copy (`07-home-arabic.png` and the Arabic in `FIGMA_SPEC.md`). This can follow approval, but must happen before any Arabic ships.

No longer missing, because the user waived the Figma file on 10 Dec 2026: the Figma file and its 7 pages, the 240 frames (231 are now N/A, 9 are covered by the images), the 29 components as Figma components, the 9 flow prototypes, and frame links in the `SCR-…` rows. The components and flows are built in code in Phase 0 and later, from `FIGMA_SPEC.md` §4 and §7.

## 2. Items marked Done without evidence

None. No row in `TRACEABILITY.md` has the status Done, and the checker refuses Done without evidence.

## 3. New unverified assumptions (introduced in Phase D)

| # | Assumption | How to verify | By |
|---|---|---|---|
| A-D1 | `tokens.json` imports cleanly into Tokens Studio for Figma | No longer needed: the Figma file was waived. The tokens feed the app theme in Phase 0 instead | closed |
| A-D2 | The Material Symbols Rounded licence is Apache 2.0, and every icon name chosen exists in the set (`badge`, `approval`, `id_card`, `health_and_safety`, `directions_car`, `car_crash`, `local_shipping`, `home`) | Check the official Material Symbols repository and its icon search | D3 |
| A-D3 | Roboto and Roboto Mono are acceptable Figma stand-ins for the platform system font | Compare against screenshots from the user's Android phone | Phase 0 phone check |
| A-D4 | The Arabic copy in the spec is correct, natural and uses official names | Review by a native Arabic speaker (§19.24) | D4 |
| A-D5 | Navigation: bottom bar on mobile (Home, Chat, Documents, Tasks, More), rail on web (DD-19). The blueprint is silent on this | User approval | D4 |
| A-D6 | Breakpoints: compact below 600, medium 600 to 999, expanded from 1000 (DD-14) | User approval; check on the phone and on web | D4 / Phase 0 |
| A-D7 | The phase for each target table and endpoint (Phase 1 vs 2 vs 3) is this plan's Assumption. §24 does not list tables per phase | Re-check against §24.4 to §24.6 at each phase's planning step | Each phase |
| A-D8 | Demo data beyond the built seed (tasks, calendar, finance amounts, trip, memories) is invented for the design and labelled synthetic or illustrative | It is synthetic by design. Keep the labels | Ongoing |
| A-D9 | WCAG large text means 18.66 px bold or 24 px regular (14 pt / 18 pt). On that reading, §19.2's "bold 14 px" allowance is wrong (DD-04) | Re-read WCAG 2.2's definition of "large scale (text)" | D4 |

## 4. Desk review of the spec (D4, partial)

This review checks the **spec**. With the Figma file waived, the user reviews the 8 sample screens instead, and each built screen is checked against the spec in Phase 0.

| Requirement | Where the spec covers it | Result |
|---|---|---|
| §19 all 18 screens, with layout, components, actions with L-level, data and states | FIGMA_SPEC §6.1 to §6.18 | Covered |
| §19.3 standard states, including permission denied | §3 rule 2 and §3.1. Every screen lists `Default`, `Loading`, `Empty`, `Error`, `Offline` and `Denied`, or an N/A reason (8 N/A screen-state rows in TRACEABILITY) | Covered |
| §19.3 components | §4, C01 to C23, plus kit pieces C24 to C29 | Covered |
| 1.4.3 and 1.4.11 contrast | Tokens and pair list, checked by the script | Covered |
| 1.4.4 resize to 200% and 1.4.10 reflow at 320 px | §3 rule 7 check frames (5) | Covered in the spec. Must be checked on the frames |
| 2.4.11 focus not obscured | Composer and approval-sheet notes (§6.3, §6.6) | Covered |
| 2.5.7 dragging alternatives | Onboarding, tasks, calendar and voice notes | Covered |
| 2.5.8 target size | 44 × 44 `_target` on every control (§2.5, §4) | Covered |
| 3.2.6 consistent help | Help first in the AppBar overflow menu, and in Settings | Covered |
| 3.3.8 accessible authentication | §6.3: paste, password managers, passkeys, no CAPTCHA | Covered |
| §19.24 RTL: mirror rules, bidi isolates, Western digits, Noto Sans Arabic, no letter-spacing | §3.2, `type-arabic` token set | Covered |
| SyntheticBanner on every screen | §3 rule 1 | Covered |
| No pay, submit or send button; no voice approval | §3 rule 6, §6.7, §7.6 | Covered |
| Every screen row has a Figma frame link | Waived with the Figma file; the 6 screen rows with a sample image name it | **Closed** |

## 5. Blueprint corrections proposed

These are recorded as disagreements in `TRACEABILITY.md` or as design decisions:
- **DIS-04:** the §16.9 brief wording.
- **DIS-06:** the §19.21 quota example.
- **DIS-07:** the §19.22 subscription level.
- **DD-04:** the §19.2 "bold 14 px" allowance.

The blueprint is not edited in this phase. It is the user's document.
