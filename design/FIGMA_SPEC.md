# SPIDY Personal: Figma build spec

This spec lets a person, or a Figma tool, build the SPIDY Personal design file without guessing. It covers 18 screens, their components, every required state, English copy, Arabic copy for the RTL set, and the prototype flows.

**Sources.**
- `SPIDY_PERSONAL_BLUEPRINT.md`: §19 (screens, design system, components, accessibility, RTL), §5.13.1 (permission levels), §16 (workflows) and §5.14 (demo family).
- `design/tokens.json`: every colour, type, spacing, radius and size used below. Use token names, never raw hex.
- `design/contrast-pairs.json`: the only text and background combinations allowed. Check it with `python design/scripts/check_contrast.py`.
- Built app: `app/src/app/index.tsx`, `app/src/ui/*`, `app/src/home/Family.tsx`. Copy marked **[Built copy]** is the exact string in the code today.

**Status of this spec:** draft for review, 10 Dec 2026. No Figma file exists yet; see `design/README.md`.

---

## 1. File structure

Create one Figma file named **SPIDY Personal: Product design**, with these pages in this order:

| Page | Contents |
|---|---|
| `Cover` | Title, version, date, status ("Draft for review" until approved), and the line "All people and data shown are synthetic." |
| `Foundations` | Colour, typography, spacing and radii, icons, focus and motion, contrast table. See §2 |
| `Components` | Every component in §4, with variants and states, built with auto layout and token-bound styles |
| `Screens: Mobile` | 360 × 800 frames for all 18 screens and their states |
| `Screens: Web` | 1440 × 900 frames for all 18 screens, plus 768-wide checks for Home, Chat and Documents |
| `Screens: Arabic RTL` | RTL mirrors at 360 × 800 of Home, Chat, Documents, ApprovalSheet and Settings (minimum), plus 1440 × 900 Home |
| `Flows` | Clickable prototypes for the 8 workflows in §16 and the core demo. See §7 |

### 1.1 Frame naming

`<Set>/<NN> <Screen>/<State>`. The sets are `M` (mobile), `W` (web 1440), `T` (web 768 check) and `AR` (Arabic RTL mobile), plus `ARW` (Arabic RTL web).

Examples: `M/05 Home/Default`, `M/05 Home/Loading`, `W/15 Documents/Empty`, `AR/16 Approval/L3-Review`.

The states are `Default`, `Loading`, `Empty`, `Error`, `Offline` and `Denied` (permission denied). A screen may add named states such as `Default-Running` or `Retake`. Every frame in §5 must exist under this exact name, because `TRACEABILITY.md` links to frames by name.

### 1.2 Layout grids

| Set | Size | Grid | Margins | Gutter |
|---|---|---|---|---|
| `M`, `AR` | 360 × 800 (Android compact) | 4 columns | 16 (`spacing.4`) | 12 |
| `T` | 768 × 1024 | 8 columns | 28 (`spacing.6`) | 16 |
| `W`, `ARW` | 1440 × 900 | 12 columns, content max 1200 (`sizing.maxContent`), centred | 28 | 16 |

- **Mobile frames:** add the Android status bar (24) and gesture bar (16) as non-content layers.
- **Height:** frames may grow taller than 800 for scrolling content. Keep the first 800 px as the above-the-fold view.

---

## 2. Foundations page

1. **Colour.**
   - Show one swatch per token in `core.color`, with name, hex and its "use" from the token description.
   - Group them as Surfaces, Text, Accent, Status (dot plus text pairs side by side), Role (trace) and Focus.
   - Show the **forbidden** pairs from `contrast-pairs.json` with a red "Not allowed" label, so nobody reintroduces them.
2. **Contrast table.** Paste the output of `python design/scripts/check_contrast.py --markdown`.
3. **Typography.**
   - Two columns, Latin and Arabic, one row per style: display, title, heading, body, bodyStrong, bodySmall, label and mono.
   - Use sample text in each language.
   - Create Figma text styles named `Latin/<style>` and `Arabic/<style>` bound to the `type-latin` and `type-arabic` token sets.
   - Arabic styles have letter-spacing 0 and no case change.
4. **Spacing and radii.**
   - Spacing ruler: 4, 8, 12, 16, 20, 28, 40.
   - Radii: card 18, inner 14, control 10, full.
   - Border: 1 px hairline. Cards use borders, not shadows.
5. **Touch target.**
   - A 44 × 44 overlay component, `_target`, used to check every control.
   - Small buttons keep a 44 px hit area even when the visible pill is shorter.
6. **Icons.**
   - Use a single outline icon set at 20 px, 1.5 stroke: Material Symbols Rounded, which is Apache 2.0 licensed.
   - Every icon carries a text label next to it or an accessibility label.
   - **Document types** (they replace the built emoji):

     | Document type | Icon |
     |---|---|
     | passport | `badge` |
     | residence_visa | `approval` |
     | emirates_id | `id_card` |
     | health_insurance | `health_and_safety` |
     | driving_licence | `directions_car` |
     | vehicle_insurance | `car_crash` |
     | vehicle_registration | `local_shipping` (alternative: `garage`) |
     | tenancy_contract | `home` |

   - Never mirror these in RTL: checkmark, play, mic, the SPIDY logo.
   - Mirror these in RTL: back and forward arrows, chevrons.
7. **Focus.**
   - The focus ring is 2 px `focus` with a 2 px offset, following the control's radius.
   - Show it on button, chip, input, switch, row and card link.
8. **Motion.**
   - 150 ms for small state changes and 250 ms for sheets.
   - Note on the page: "Off when the system reduce-motion setting is on."

---

## 3. Global rules for every frame

1. **SyntheticBanner on every screen.**
   - Put it at the top of the content area, below the app bar, in every frame that shows household data.
   - On Splash, Onboarding and Sign-in, use the compact footnote variant: "Demo data is synthetic."
2. **States.**
   - Every screen in §5 has `Default`, `Loading`, `Empty`, `Error` and `Offline` frames.
   - `Denied` is added where the screen shows household items another member could open: screens 5, 6 and 8 to 17.
   - The copy for each state is given per screen. Where a screen says "standard", use the text from §3.1.
3. **Permission levels.** Every action is tagged in the spec with L0 to L4. In frames:
   - **L0:** the action just runs. Nothing extra.
   - **L1:** after it runs, show `UndoToast`.
   - **L2:** show `ConfirmCard` (one tap, "Confirm" signs with this device).
   - **L3:** show `ApprovalCard` inline, or `ApprovalSheet`, with fingerprint and expiry.
   - **L4:** show `ApprovalSheet/L4`, with the biometric or passkey step-up after the approve tap.
   - **Voice and MCP never approve.** No frame may show an approve control inside the voice sheet's spoken flow. Approvals are always taps.
4. **Never colour alone.**
   - Every status dot sits next to words such as "expires in 26 days" or "expired 3 days ago".
   - Over-budget, blocked and error states always carry text.
5. **Text colours.**
   - Status text uses the `*Text` tokens.
   - On `panel2`, secondary text uses `mutedStrong`, never `muted`.
6. **Never shown anywhere:**
   - a pay, submit or send button. Hand-offs say "Open in …" plus "You complete this there";
   - real people's names;
   - claims of government integration.
7. **Text scaling and reflow check frames.** Build these extra frames:
   - at 200% text size (WCAG 1.4.4): `M/05 Home/Text200`, `M/15 Documents/Text200` and `M/16 Approval/Text200`;
   - at 320 px wide (WCAG 1.4.10): `M/05 Home/Reflow320` and `M/16 Approval/Reflow320`.

   In these frames:
   - no text may be clipped;
   - text containers have no fixed heights;
   - the fingerprint wraps;
   - tables become stacked rows.
8. **Accessibility annotation layer.** Every screen frame has a hidden layer `_a11y` showing:
   - numbered focus order;
   - each control's accessible label;
   - which items are live regions.

### 3.1 Standard state copy (§19.3)

| State | English | Arabic (draft, needs native review) |
|---|---|---|
| Loading | Skeleton of the final layout, after 300 ms. No text | No text |
| Error | "Something went wrong. Nothing was changed." · **Retry** · **Details** (reveals "Trace ID: 6f1c0b7e…") | "حدث خطأ ما. لم يتغيّر شيء." · **إعادة المحاولة** · **التفاصيل** |
| Model outage | "I couldn't reach my reasoning model just now. Nothing was changed; please try again." [Built copy] | "تعذّر عليّ الوصول إلى نموذج التفكير الآن. لم يتغيّر شيء؛ حاول مرة أخرى." |
| Offline | Banner: "You're offline. Showing what was saved on this device." | "أنت غير متصل. نعرض ما حُفظ على هذا الجهاز." |
| Denied | "You don't have access to this." (no hint that the item exists) · **Go back** | "ليس لديك صلاحية الوصول إلى هذا." · **رجوع** |
| AI cap | "You've reached 60 AI requests this hour. Reading and your documents still work." | "لقد وصلت إلى 60 طلبًا للذكاء الاصطناعي في هذه الساعة. القراءة ومستنداتك ما زالت تعمل." |

### 3.2 Arabic and RTL rules for the `AR` frames (§19.24)

1. **Build method.** Duplicate the `M` frame, set auto layout direction to reverse where the content is a row, and switch text styles to `Arabic/*`.
2. **Mirror:**
   - back arrows and chevrons;
   - step indicators;
   - the two-column order on web (brief and approvals move to the right);
   - horizontal bars (they grow from the right);
   - list leading and trailing positions.
3. **Keep left-to-right, never mirrored:**
   - document numbers, the fingerprint (`mono`), phone numbers, emails;
   - times written as digits;
   - the SPIDY logo, checkmarks, media icons.
4. **Names and household data** are shown as entered ("Omar", "The Haddad family"). They are never translated, and they sit inside a bidi isolate. In Figma, mark these text layers with the `⟦bdi⟧` suffix in the layer name.
5. **Digits:** Western digits (0 to 9) by default.
6. **Dates:** Gregorian, written per `ar-AE`. Example: "15 ديسمبر 2026".
7. **Labels:** no capitals and no letter-spacing.
8. **AI replies carry a "تجريبي" (beta) chip** until the Arabic eval passes.

**All Arabic copy in this file is a draft written by the assistant. It must be reviewed by a native Arabic speaker before approval** (§19.24, "Arabic QA").

---

## 4. Components page

Build each component as a Figma component set with the variants listed. All variants follow these rules:
- Bind colours to tokens and text to text styles.
- Use auto layout with `spacing.*` gaps.
- Give every interactive component a 44 × 44 minimum hit area. If the visible shape is smaller, use invisible padding.
- Include `State=Focus` showing the focus ring.

| # | Component | Variants (property = values) | Anatomy and rules | Accessible label and role | Status |
|---|---|---|---|---|---|
| C01 | `Card` | `Title=Yes/No`, `Right slot=Yes/No`, `Tone=Default/Approval/Result/Danger` | `panel` fill, 1 px `line` border, radius 18, padding 16, gap 10. Title uses `label` style in `muted`. Approval tone: 1 px `status.urgent` border plus an "Approval needed" label. Result tone: `status.ok` border | Group with the title as heading | [Built] restyle |
| C02 | `Button` | `Kind=Primary/Ghost/Danger`, `Size=Default/Small`, `State=Default/Pressed/Focus/Disabled/Busy`, `Icon=None/Leading` | Primary: `accent` fill, `onAccent` label. Ghost: `panel2` fill, `lineStrong` 1 px border, `text` label. Danger: transparent, `status.expired` border, `status.expiredText` label. Radius 10. Default height 44. Small: visible 36, hit area 44. Busy shows a spinner and keeps the label. Disabled at 0.45 opacity | role button; label = visible text | [Built] restyle (small was 30 px) |
| C03 | `Badge` | `Tone=Neutral/Ok/Due/Urgent/Expired/Info`, `Dot=Yes/No` | Pill, 1 px border in the status colour, label in the matching `*Text` token, 12/16 bold. Never colour alone: always text | Text | [Built] restyle |
| C04 | `Chip` | `Kind=Suggestion/Filter/Type`, `Selected=Yes/No`, `State=Default/Pressed/Focus` | Radius full, 1 px `lineStrong` border, 13 px text, min hit 44. Selected: `accent` border plus a check icon | role button, or radio for Type | [Built] restyle |
| C05 | `Metric` | `Trend=None/Up/Down` | `panel2`, radius 12, value in `title`, label in `bodySmall` `mutedStrong`. A trend arrow always comes with words ("+12% vs October") | Text "value label" | [Built] |
| C06 | `CommandBar` | `State=Idle/Typing/Running/Listening/Disabled`, `Mic=Yes/No`, `Attach=Yes/No` | `panel2` row, radius 14, `lineStrong` border. Input 17 px. Mic is a 44 circle. Run is a primary button that reads "Working…" while running. Suggestion chips below. Uses start and end padding, not left and right | Input label "Task for SPIDY"; mic "Speak a task" or "Listening"; Run "Run task" | [Built] restyle |
| C07 | `TraceTimeline` | `State=Empty/Live/Done`, `Rows=1..8` | Vertical list. Each step: role dot (`role.*`), role name in text (Listener, Guardian, Planner, Reader, Doer, Watcher, SPIDY, Approval gate), title, duration. Empty: "Each step SPIDY takes appears here, live." [Built copy] | List, "How SPIDY worked it out"; each new step is a polite live region | [Built] |
| C08 | `WorkflowGraph` | `State=Running/Finished` | Nodes per role, edges, approval gate node. Labels in text, not colour only | Image with summary text | [Built] |
| C09 | `ApprovalCard` (L3 inline) | `State=Default/Busy/Expired/Declined`, `Draft=Yes/No` | Title "Renewal pack · {member}", spoken summary, bullet list of reminders and the calendar file, draft message box "Draft to {name} (not sent)", fingerprint row (`mono`, wraps, Copy button), expiry line, "Approving signs this exact content with this device's key." [Built copy], then "Approve with this device" (primary) and "Decline" (danger). Expired: greyed out with "Expired. Ask SPIDY again to prepare a new one" | Announced as "Approval needed", then the payload in order. Fingerprint announced as "fingerprint" with a Copy action | [Built] restyle |
| C10 | `ApprovalSheet` (L3, L4) | `Level=L3/L4`, `Step=Review/StepUp/Done/Failed` | Full-screen sheet on mobile, centred 560 dialog on web. Same content as C09 plus a "Who this affects" row and the expiry countdown. L4 `StepUp` shows the system biometric prompt mock-up: "Confirm it's you", "Use fingerprint or device PIN". Failed: "Not approved. Nothing was changed." | Dialog with a title; focus moves to the title on open; Escape closes on web | [MVP] |
| C11 | `ConfirmCard` (L2) | `State=Default/Busy/Done/Error` | Compact card: "Confirm this change", exactly what changes and for whom (for example "Add 'Dentist' reminder for Adam, Wed 17 Dec, 17:30"), then "Confirm" (primary) and "Not now" (ghost). Footnote "Signed with this device." | Group "Confirmation needed" | [MVP] |
| C12 | `UndoToast` (L1) | `State=Visible/Undone` | Bottom toast, `text` fill, `panel` text: "Reminder added." plus an **Undo** button. 6 s on screen; the undo stays available for 24 hours in Activity | Polite live region | [MVP] |
| C13 | `ResultCard` | `Draft=Yes/No` | "Done · {member}" [Built copy], "• 3 reminder(s) created", "• Calendar file ready", "• Draft message ready (you send it)", then "Calendar (.ics)", "Open in WhatsApp" and "Copy draft". `status.ok` border | Group "Done" | [Built] restyle |
| C14 | `ScanPanel` | `Step=Pick/Reading/Retake/Review/Saving/Saved/Error` | Type chips (8 types), "Take photo" or "Upload a document photo", Reader busy "The Reader is reading the document…", retake card with tip and issues, review form (Name on document, Document number, Issue date, Expiry date, Family member picker), "Confirm and save" disabled until expiry is valid | Form with field labels; errors linked to fields | [Built] restyle |
| C15 | `SignInCard` | `Mode=SignIn/CreateAccount`, `State=Default/Busy/Error/RateLimited` | Max 420. Email and password (show and hide), "Sign in", "Create account", "Continue with Google", "Use a passkey", "Forgot password?", footnote | Inputs labelled; error is a live region | [Built] plus [MVP] buttons |
| C16 | `FamilyWallet` (member card) | `Severity=Ok/Due/Urgent/Expired`, `Steps=0/1/many`, `Collapsed=Yes/No` | Avatar: **neutral `panel2` fill with `text` initial and a 3 px status ring** (changed from the built white-on-status fill). Name in `heading`, relationship · "visa sponsored by Omar". Document rows: icon, label, status dot, plain-words expiry in the `*Text` colour. Next-step box (`panel2`): "Next: … · start by …", reason in `mutedStrong`, "+ N more steps in order". Buttons "Why this order?" and "Prepare {first}'s renewals" | Avatar label "{name}, {severity in words}"; each document row read as one item | [Built] restyle |
| C17 | `SourceChip` | `Kind=Tool/Official/Place` | Small chip with a source icon: "From your documents", "Official: ICP" (opens `verify_at`), "Google Places · 10:42". The text shows the source, never only an icon | Link with the destination | [MVP] |
| C18 | `HandOffButton` | `Dest=DubaiNow/ICP/GDRFA/DHA/DEWA/Airline/Other` | Ghost button "Open in DubaiNow" plus an external-link icon, with the line "You complete this there" under it | Label "Open DubaiNow. You complete this there" | [MVP] |
| C19 | `SyntheticBanner` | `Size=Banner/Footnote` | `surface.warn` fill, info icon, "Synthetic demo family: invented names and dates." Footnote variant: "Demo data is synthetic." | Text (not a live region) | [Built] footnote; banner [MVP] |
| C20 | `Skeleton` | `Shape=Line/Card/Row/Avatar/Tile/Grid` | `panel2` blocks at the final layout's sizes, no shimmer when reduce-motion is on | Hidden from screen readers; container says "Loading" once | [MVP] |
| C21 | `EmptyState` | `Action=Yes/No` | Icon, one sentence, one primary action | Text plus button | [MVP] (copy [Built]) |
| C22 | `ErrorState` | `Kind=Generic/Model/Quota/Network`, `Details=Open/Closed` | `surface.danger` panel, error icon, sentence, Retry, Details (shows trace ID in `mono`) | Alert role | [MVP] |
| C23 | `OfflineBanner` | `State=Offline/Reconnected` | Full-width bar under the app bar, `surface.danger`, "You're offline. Showing what was saved on this device." Reconnected: "Back online" for 3 s | Polite live region | [MVP] |
| C24 | `AppBar` | `Kind=Home/Section/Sheet`, `Back=Yes/No` | Mobile top bar: back (mirrors in RTL), title, actions (notifications bell with unread count text), and an overflow menu that always lists **Help** first, then Settings (WCAG 3.2.6 Consistent Help) | Navigation | [MVP] |
| C25 | `NavBar` | `Platform=Mobile/Web`, `Active=Home/Chat/Documents/Tasks/More` | Mobile: bottom bar with 5 items, icon plus label, 44+ height. Web: start-side rail with the same items plus Calendar, Finance and Settings | Tab list; the selected tab is announced | [MVP] |
| C26 | `Row` | `Kind=Setting/Notification/Task/Memory/Expense/Device`, `Trailing=Chevron/Switch/Value/Checkbox` | 56 min height, leading icon, title plus secondary line, trailing control | Row is one focus stop; switch is labelled with the row title | [MVP] |
| C27 | `Switch`, `Checkbox`, `TextField`, `Select`, `SegmentedControl` | `State=Default/Focus/Error/Disabled`, `On=Yes/No` | Boundaries in `lineStrong`; on-state `accent`; error text in `status.expiredText` under the field | Labelled; errors linked | [MVP] |
| C28 | `Sheet` | `Kind=Bottom/Side/Full` | Mobile bottom or full sheet; web side sheet 480 (`sizing.sidePanel`) from the end side | Dialog, focus trapped, Escape closes | [MVP] |
| C29 | `ProgressMeter` | `Kind=Budget/Quota/Steps` | Bar plus text percentage ("62% of AED 6,000"). Over 100%: `urgentText` line "Over budget by AED 420" | Progress bar with a text value | [MVP] |

Components C24 to C29 are not named in §19.3. They are basic kit pieces that the 18 screens need. They are recorded as a design decision in `design/DESIGN_DECISIONS.md` (DD-20).

---
## 5. Demo data used in every frame (synthetic)

All of it is synthetic. The document values are the real output of the built planner (`backend/app/compliance/service.py` seed, run through `company_plans` on 9 Dec 2026), so frames match what the app shows. Figma's "today" is **Tue 15 Dec 2026**; days-left values are relative to the seed day and stay as below.

**Household:** "The Haddad family (synthetic demo)" [Built seed name], emirate Dubai.

| Member | Relationship label | Sponsor | Documents (status, days left) | Steps in order (planner output) |
|---|---|---|---|---|
| Omar Haddad | You (visa sponsor) | none | passport ok 900 · health insurance **due 12** · residence visa **due 26** · Emirates ID **due 26** · car insurance **due 9** · car registration **due 15** · driving licence ok 400 · tenancy contract **due 75** | 1 Renew health insurance ("The health insurance expires in 12 days.") · 2 Renew residence visa ("…Needs the health insurance step first. Family members' visas depend on this one.") · 3 Renew Emirates ID · 4 Renew car insurance · 5 Renew car registration ("Needs the car insurance step first.") · 6 Renew tenancy contract |
| Lina Haddad | Spouse | Omar | passport ok 700 · health insurance ok 200 · residence visa **due 30** · Emirates ID **due 30** | 1 Renew residence visa ("…Omar sponsors this visa, so Omar's residence visa is renewed first.", blocked by sponsor:Omar) · 2 Renew Emirates ID |
| Adam Haddad | Son | Omar | passport **expired −3** · health insurance ok 200 · residence visa **due 30** · Emirates ID **due 30** | 1 Renew passport ("The passport expired 3 days ago.") · 2 Renew residence visa (blocked by sponsor:Omar) · 3 Renew Emirates ID |

**Briefing sentence (built code output):** "1 item needs attention. Most urgent: Adam Haddad's passport expired 3 days ago. 10 more are coming up."
> Note: §16.9 of the blueprint expects "most urgent is Omar's health insurance in 12 days". The code classes 12 days as `due`, not `urgent`, for health insurance, so the code sentence above is used. The disagreement is logged in `TRACEABILITY.md` (DIS-04).

**Other synthetic data (design-only, illustrative):**
- **Tasks:**
  - "Buy school shoes for Adam" (Omar, today);
  - "Book car service" (Omar, Fri);
  - "Collect dry cleaning" (Lina, done).
  - Shopping list "Groceries": milk, eggs, bread, dates.
- **Calendar:**
  - "Adam: swimming class" Sat 10:00–11:00;
  - "Parents' evening" Thu 18:00;
  - renewal markers "Start: Renew passport (Adam)" and "Start: Renew health insurance (Omar)".
- **Finance (December 2026):**
  - Spent AED 3,720.00 of AED 6,000.00, which is 62%.
  - Groceries 1,240.00 · School 900.00 · Transport 610.00 · Utilities 540.00 · Dining 430.00.
  - Recurring: "DEWA bill, due 22 Dec, AED 540.00", which gets a "Pay in the DEWA app" hand-off.
- **Health (screen 13):**
  - "Adam: dental check-up reminder", Wed 17 Dec 17:30;
  - "Lina: evening walk" routine.
- **Travel (screen 14):**
  - "London, 3 to 10 Mar 2027", travellers Omar, Lina and Adam;
  - readiness "2 documents need action". Adam's passport is expired, and Adam's and Lina's visas follow Omar's.
- **Memory:**
  - Preference: "Omar prefers reminders in the morning" (You said, 2 Dec);
  - Fact: "Adam's school pickup is at 14:30" (You confirmed, household).
- **Plans and usage:** "312 of 600 AI actions" (illustrative; §21.3 Premium quota is 600; §19.21's example of 500 is out of date, see DIS-06).
- **Run meta:** "2,140 ms end to end, run 6f1c0b7e" (illustrative, as in §19.9).
- **Fingerprint:** `9f2c4e1a7b…` (illustrative, 64 hex characters, wrapped).

---

## 6. Screens

For every screen:
- **Frames** lists the frame names to create. Every `M/…` frame also has a `W/…` twin unless the screen says otherwise.
- **Copy** is exact English. Arabic appears for the RTL set (screens 5, 6, 15, 16-ApprovalSheet and 17).
- **L** gives the permission level of each action, from §5.13.1.

### 6.1 Screen 1: Splash (§19.4)

- **Frames:** `M/01 Splash/Default`, `M/01 Splash/Loading` (same as Default), `M/01 Splash/Error`, `M/01 Splash/Offline`. Empty and Denied do not apply, because no data is shown. Web: `W/01 Splash/Default`.
- **Purpose:** restore the session and route the user.
  - Signed in, with a household: go to Home.
  - Signed in, no household: go to Personalization.
  - First run: go to Onboarding.
  - Otherwise: go to Sign-in.
- **Layout:** full `bg`; the centred SPIDY Personal mark (logo, never mirrored); the name "SPIDY Personal" in `display`; a 24 px progress indicator 28 below it; the compact `SyntheticBanner` footnote at the bottom.
- **Data:** none. **Actions:** none (L0).
- **States:**
  - **Loading:** the indicator, routing within 2 s (Target).
  - **Error / Offline:** "Can't reach SPIDY right now." plus **Retry** (primary, 44).
  - **Refresh rejected:** route to Sign-in silently. No frame is needed; the Flows page notes it.
- **A11y:** the indicator is labelled "Loading SPIDY". Reduce-motion swaps it for a static "Loading…" text.

### 6.2 Screen 2: Onboarding (§19.5)

- **Frames:**
  - `M/02 Onboarding/Language`, `M/02 Onboarding/Promise-1`, `M/02 Onboarding/Promise-2`, `M/02 Onboarding/Promise-3`, `M/02 Onboarding/Choice`, `M/02 Onboarding/Offline`;
  - `W/02 Onboarding/Default` (one centred 560 card with all three promises);
  - `AR/02 Onboarding/Language` (the language page in RTL, so Arabic users see it first).
  - Loading, Empty, Error and Denied do not apply, because the content is static.
- **Layout:** progress dots (mirrored in RTL), an illustration (abstract shapes, no people), a `title` headline, a two-line `body`, then **Continue** (primary) and **Skip** (ghost). Swipe always has the buttons as an alternative (WCAG 2.5.7).
- **Copy:**
  - Language page: "Choose your language" / "اختر لغتك", with two large options "English" and "العربية". This page is always bilingual.
  - Promise 1: "SPIDY keeps your family's documents in the right order."
  - Promise 2: "SPIDY never pays, submits or sends anything for you."
  - Promise 3: "Nothing happens until you approve it on your own phone."
  - Choice page: **Create account** (primary), **Sign in** (ghost) and **Try the demo family** (ghost).
  - Privacy summary under the choice: "Your household data is stored by SPIDY. AI replies use model providers outside the UAE, only with your consent. You choose this after sign-up."
- **Actions:** choose language (L1, local only until sign-up); continue; skip; go to sign-up.
- **Offline:** the pages still show. Create account shows "You need a connection to create an account."
- **A11y:** each page has one heading. Progress is announced as "Step 2 of 4". Focus starts on the heading.

### 6.3 Screen 3: Registration and login (§19.6)

- **Frames:** `M/03 Auth/SignIn`, `M/03 Auth/CreateAccount`, `M/03 Auth/Busy`, `M/03 Auth/Error`, `M/03 Auth/RateLimited`, `M/03 Auth/DeviceFailed`, `M/03 Auth/Offline`. Empty and Denied do not apply. Plus `W/03 Auth/SignIn`.
- **Layout:** `SignInCard` (C15), max 420, centred on `bg`. App name "SPIDY Personal" in `display`.
- **Copy:**
  - Subtitle [Built copy]: "Your family's documents, handled. SPIDY watches every expiry date, plans renewals in the right order and gets them ready. You approve; it never pays or submits for you."
  - Fields: "Email", "Password", and a **Show** toggle that becomes **Hide**.
  - Buttons: **Sign in** · **Create account** · **Continue with Google** · **Use a passkey** · **Forgot password?**
  - Footnote [Built copy]: "This device gets its own signing key on first sign-in. Demo data is synthetic."
- **States:**
  - **Busy:** a spinner inside the pressed button.
  - **Error:** "Email or password is wrong." [Built copy]
  - **RateLimited:** "Too many attempts. Try again in 5 minutes."
  - **DeviceFailed:** "This device couldn't be registered. Try again."
  - **Offline:** "You're offline. Connect to sign in."
- **Actions:** sign up, sign in, Google, passkey (each L0, account creation).
- **A11y:** paste and password managers are allowed. No CAPTCHA. The focused field is never hidden by the keyboard (2.4.11). Errors are linked to the fields.

### 6.4 Screen 4: Personalization, household setup (§19.7)

- **Frames:**
  - `M/04 Setup/Step1-You`, `M/04 Setup/Step2-Household`, `M/04 Setup/Step2-AddMember`, `M/04 Setup/Step3-Voice`, `M/04 Setup/Step4-Watch`, `M/04 Setup/Consents`;
  - `M/04 Setup/Saving`, `M/04 Setup/Error`, `M/04 Setup/Validation`, `M/04 Setup/Offline`, `M/04 Setup/Empty` (no members added yet);
  - `M/04 Setup/Denied` (an adult who is not the owner opens setup);
  - `W/04 Setup/Default` (steps on the start side, live household preview on the end side).
- **Layout:** a four-step indicator: You · Household · How SPIDY talks · What SPIDY may watch. The link "Load the demo family instead" is always visible at the bottom.
- **Fields and copy:**
  - Step 1: "Your name" and "Emirate" (default Dubai).
  - Step 2:
    - "Who's in your household?" with **Add a person**.
    - Relationship picker: Self, Spouse, Child, Parent, Domestic worker, Other.
    - "Who sponsors this person's visa?"
    - Live preview line: "visa sponsored by Omar" [Built copy].
  - Step 3: "Tone": Warm or Brief. "Length": Short or Detailed. "Read replies aloud": switch.
  - Step 4:
    - "What may SPIDY watch for you?" with switches for Documents (suggested on), Bills, Family, Travel and Health, all off by default.
    - "Quiet hours": 22:00 to 07:00.
  - Consents:
    - "AI replies: your messages go to AI model providers outside the UAE. Needed for chat." Switch `cross_border_model_calls`.
    - "Long-term memory (optional)." Switch.
    - "Keep a copy of scans (optional)." Switch.
- **Actions:**
  - create household (L1, the user becomes owner);
  - add a member (L1 during setup, own household);
  - set the sponsor link;
  - give or decline each consent (L1);
  - load the demo family (L1, device-signed) [Built].
- **States:**
  - **Saving:** button spinner.
  - **Validation:** "A person can't sponsor themselves." and "Only one person can be 'Self'."
  - **Error:** "Couldn't save. Nothing was lost on this screen."
  - **Declined AI consent:** a note, "AI chat is off. Your document wallet and reminders still work."
  - **Empty:** "No one added yet. Add yourself first."
  - **Offline:** "You're offline. Setup needs a connection."
- **A11y:** the step indicator is announced. Each picker is labelled. Sponsor options exclude the person being edited.

### 6.5 Screen 5: AI home dashboard (§19.8) · RTL core

- **Frames:**
  - Checks (§3 rule 7): `M/05 Home/Text200`, `M/05 Home/Reflow320`;
  - Mobile: `M/05 Home/Default`, `M/05 Home/Default-Running`, `M/05 Home/Default-Approval`, `M/05 Home/Loading`, `M/05 Home/Empty`, `M/05 Home/Error`, `M/05 Home/Offline`, `M/05 Home/Denied`;
  - Web: `W/05 Home/Default` (two columns from 1000 px wide) and `T/05 Home/Default` (768, one column);
  - Arabic: `AR/05 Home/Default`, `AR/05 Home/Loading`, `AR/05 Home/Empty`, `AR/05 Home/Error`, `AR/05 Home/Offline`, `ARW/05 Home/Default`.
- **Layout (mobile order):**
  1. AppBar;
  2. SyntheticBanner;
  3. header;
  4. Today brief card;
  5. Today strip [MVP] (next 3 items);
  6. Needs your OK;
  7. Ask SPIDY;
  8. Family documents (collapsed member cards with "See all documents");
  9. Done;
  10. Add a document;
  11. trust note.
  On web the start column holds the brief, approvals, ask and done; the end column holds family, add and trust. `NavBar` is at the bottom on mobile and a rail on web.
- **Components:** C24 AppBar, C19, Brief card (`accent` fill, `onAccent` text), C29 budget glance, C09 ApprovalCard, C06 CommandBar, C07 TraceTimeline, C08 WorkflowGraph, C13 ResultCard, C16 FamilyWallet, C14 ScanPanel, quick actions (C02 small ghost buttons), C25 NavBar.
- **Data:** the briefing sentence, pending approvals with expiry, members and documents (§5 above), today's items, and the budget glance "Budget: AED 3,720 of AED 6,000 (62%)".
- **Actions:**

  | Action | Level |
  |---|---|
  | Ask a question | L0 |
  | Approve or decline a pack (device-signed) | L3 |
  | "Why this order?" | L0, sends a chat turn |
  | "Prepare Adam's renewals" | proposes L3 |
  | Scan a document | L1 |
  | Download the .ics | L0 |
  | Open the WhatsApp draft | T4, the user sends |
  | Quick actions Scan, Add task and Add expense | L1 |
  | Load the demo family | L1 |
- **Copy (EN / AR):**

| Element | English | Arabic (draft) |
|---|---|---|
| Eyebrow | SPIDY PERSONAL [Built copy] | SPIDY Personal ⟦bdi, LTR⟧ |
| Greeting | Good morning, Omar | صباح الخير، Omar ⟦bdi⟧ |
| Household line | The Haddad family (synthetic demo) | The Haddad family (synthetic demo) ⟦as entered⟧ |
| Read aloud toggle | Read aloud: on / Read aloud: off | القراءة بصوت عالٍ: مفعّلة / متوقفة |
| Bell | Notifications, 2 unread | الإشعارات، 2 غير مقروءة |
| Synthetic banner | Synthetic demo family: invented names and dates. | عائلة تجريبية مصطنعة: أسماء وتواريخ مختلَقة. |
| Brief label | TODAY | اليوم |
| Brief sentence | 1 item needs attention. Most urgent: Adam Haddad's passport expired 3 days ago. 10 more are coming up. | أمر واحد يحتاج إلى انتباهك. الأكثر إلحاحًا: جواز سفر Adam Haddad انتهى منذ 3 أيام. وهناك 10 أمور أخرى قادمة. |
| Brief button | Read my brief | اقرأ لي الملخّص |
| Today strip | Next: Adam: swimming class · Sat 10:00 | التالي: Adam: swimming class ⟦as entered⟧ · السبت 10:00 |
| Budget glance | Budget: AED 3,720 of AED 6,000 (62%) | الميزانية: AED 3,720 من AED 6,000 ‏(62%) |
| Quick actions | Scan · Add task · Add expense | مسح مستند · أضف مهمة · أضف مصروفًا |
| Card titles | NEEDS YOUR OK · ASK SPIDY · DONE · FAMILY DOCUMENTS · ADD A DOCUMENT | بانتظار موافقتك · اسأل SPIDY · تم · مستندات العائلة · أضف مستندًا |
| Placeholder | e.g. Sort out my renewals [Built copy] | مثلًا: رتّب تجديداتي |
| Suggestions [Built copy] | What does my family need to renew? · Sort out my renewals · Why does Lina's visa have to wait? · Pay my car fine | ما الذي تحتاج عائلتي إلى تجديده؟ · رتّب تجديداتي · لماذا يجب أن تنتظر إقامة Lina؟ · ادفع مخالفة سيارتي |
| Run button | Run / Working… | تنفيذ / جارٍ العمل… |
| Trace heading | HOW SPIDY WORKED IT OUT · 2,140 ms end to end, run 6f1c0b7e | كيف توصّل SPIDY إلى ذلك · 2,140 ms ⟦LTR⟧ |
| Show agents | Show agents / Hide agents | عرض الوكلاء / إخفاء الوكلاء |
| Add-document text | Take a photo of a passport, visa or Emirates ID. SPIDY reads it, you check it, then it's saved. The photo isn't stored. [Built copy] | التقط صورة لجواز سفر أو تأشيرة أو هوية إماراتية. يقرأها SPIDY، وتتحقّق منها أنت، ثم تُحفظ. لا تُخزَّن الصورة. |
| Trust note | SPIDY never pays, submits or sends anything on its own. Rules are SPIDY's planning policy, each with a link to the official source to check. [Built copy] | لا يدفع SPIDY ولا يقدّم ولا يرسل أي شيء من تلقاء نفسه. القواعد هي سياسة التخطيط في SPIDY، ولكل منها رابط إلى المصدر الرسمي للتحقّق. |

- **States:**

| State | English | Arabic (draft) |
|---|---|---|
| Loading | Brief card text: "Checking your family's documents…" [Built copy], with skeletons for the other cards | جارٍ التحقّق من مستندات عائلتك… |
| Empty | "No household is set up yet." + **Load the demo family** + **Set up my household** | لم يتم إعداد أسرة بعد. · حمّل العائلة التجريبية · أعدّ أسرتي |
| Error | Brief card: "Couldn't check documents." + **Retry** | تعذّر التحقّق من المستندات. · إعادة المحاولة |
| Offline | OfflineBanner, the cached brief with "Last checked 08:12", Ask SPIDY disabled with "Chat needs a connection." | أنت غير متصل. نعرض ما حُفظ على هذا الجهاز. · آخر تحقّق 08:12 · تحتاج الدردشة إلى اتصال. |
| Denied | "You don't have access to this." (shown when an adult who is not the owner opens another member's pack link) | ليس لديك صلاحية الوصول إلى هذا. |

- **A11y focus order:** AppBar → banner → greeting (heading) → Read aloud → brief (heading, then text, then Read my brief) → Needs your OK (each card as "Approval needed") → command input → suggestions → family cards → done → add → trust note. New trace steps are polite live regions, at most one announcement per step.

### 6.6 Screen 6: AI chat (§19.9) · RTL core

- **Frames:**
  - Mobile: `M/06 Chat/List`, `M/06 Chat/Thread`, `M/06 Chat/Thread-Running`, `M/06 Chat/Thread-Approval` (inline ApprovalCard), `M/06 Chat/Thread-Confirm` (inline L2 ConfirmCard), `M/06 Chat/Thread-Refusal`, `M/06 Chat/Loading`, `M/06 Chat/Empty`, `M/06 Chat/Error-Model`, `M/06 Chat/Error-Cap`, `M/06 Chat/Offline`, `M/06 Chat/Denied`;
  - Web: `W/06 Chat/Default` (list and thread side by side) and `T/06 Chat/Default`;
  - Arabic: `AR/06 Chat/Thread`, `AR/06 Chat/Thread-Refusal`, `AR/06 Chat/Empty`, `AR/06 Chat/Error-Model`, `AR/06 Chat/Offline`.
- **Layout:** the conversation list (a separate screen on phones), the message thread, and the composer pinned above the keyboard (C06 with attach). Each SPIDY reply has an expandable "How SPIDY worked it out".
- **Components:** bubbles (user: `panel2` with `text`; SPIDY: `panel` with a 1 px `line` border), C07, C08, C09, C11, C17 SourceChip, C06, C22.
- **Actions:**

  | Action | Level |
  |---|---|
  | Send | L0 |
  | Approve or decline inline | L3 |
  | Confirm an L2 change | L2 |
  | Attach a photo | L1 |
  | New conversation; rename or delete own | L1 |
- **Copy (EN / AR):**

| Element | English | Arabic (draft) |
|---|---|---|
| Title / new | Chat · New conversation | المحادثة · محادثة جديدة |
| User message | Prepare Adam's passport renewal pack | جهّز حزمة تجديد جواز سفر Adam |
| SPIDY reply (proposal) | I've prepared Adam's renewal pack: 3 reminders and a calendar file, plus a draft message you can send yourself. His visa follows Omar's, so Omar's visa comes first. Nothing has happened yet. Approve it on this device when you're ready. | جهّزتُ حزمة تجديد Adam: 3 تذكيرات وملف تقويم، ومسودة رسالة ترسلها بنفسك. إقامته تتبع إقامة Omar، لذا تأتي إقامة Omar أولًا. لم يحدث أي شيء بعد. وافق عليها من هذا الجهاز عندما تكون جاهزًا. |
| Source chip | From your documents · Official: ICP | من مستنداتك · رسمي: ICP ⟦as named⟧ |
| Refusal tag | SPIDY won't do this | لن يقوم SPIDY بهذا |
| Refusal text [Built copy] | I can't make payments or move money; that stays with you. I can add the fine to the checklist and remind you to pay it on the official portal. | لا يمكنني إجراء مدفوعات أو تحويل أموال؛ يبقى ذلك بيدك. يمكنني إضافة المخالفة إلى القائمة وتذكيرك بدفعها عبر البوابة الرسمية. |
| Refusal hand-off | Open in DubaiNow · You complete this there | افتح في DubaiNow · تُكمل ذلك هناك |
| Beta chip (AR replies only) | n/a | تجريبي |
| Composer | Message SPIDY · Attach a photo · Speak | راسل SPIDY · أرفق صورة · تحدّث |

- **States:**

| State | English | Arabic (draft) |
|---|---|---|
| Running | Run reads "Working…" and the input is locked; trace steps appear live [Built] | جارٍ العمل… |
| Empty | "Ask SPIDY anything about your family's documents." + the 4 built suggestions | اسأل SPIDY أي شيء عن مستندات عائلتك. |
| Error-Model | "I couldn't reach my reasoning model just now. Nothing was changed; please try again." [Built copy] | تعذّر عليّ الوصول إلى نموذج التفكير الآن. لم يتغيّر شيء؛ حاول مرة أخرى. |
| Error-Cap | "You've reached 60 AI requests this hour. Reading and your documents still work." | لقد وصلت إلى 60 طلبًا في هذه الساعة. القراءة ومستنداتك ما زالت تعمل. |
| Offline | OfflineBanner; history is read-only; composer disabled: "Chat needs a connection." | تحتاج الدردشة إلى اتصال. |
| Loading | Skeleton bubbles | n/a |
| Denied | "You don't have access to this." | ليس لديك صلاحية الوصول إلى هذا. |

- **A11y:** the thread is a list. New replies are announced politely. Enter sends on web. The composer stays visible above the keyboard (2.4.11). The refusal reads as a normal reply with its tag.

### 6.7 Screen 7: Voice assistant (§19.10)

- **Frames:**
  - `M/07 Voice/Idle`, `M/07 Voice/Listening`, `M/07 Voice/Transcript` (editable, doubtful words underlined with a dotted line and text "check this word"), `M/07 Voice/Reply` (spoken reply plus cards waiting for a tap);
  - `M/07 Voice/FirstUseNotice` (web);
  - `M/07 Voice/Loading` (sending), `M/07 Voice/Empty` ("I didn't catch that."), `M/07 Voice/Error-MicDenied`, `M/07 Voice/Error-Unsupported`, `M/07 Voice/Offline`, `M/07 Voice/Denied`;
  - `W/07 Voice/Docked` (480 side panel on Home).
- **Layout:** a full-screen sheet. The transcript sits at the top, a 96 px push-to-talk button in the centre (hit area 96), and the spoken reply text below it. Cards that need a tap are at the bottom. An EN / AR toggle and a "Read aloud" switch sit in the top bar.
- **Actions:**

  | Action | Level |
  |---|---|
  | Hold to talk, release to send | L0; proposals at any level |
  | Edit the transcript | L1 |
  | Hear the reply | L0 |
  | Confirm or approve, **by tap only** | L2 or L3 |

  No frame shows a spoken approval.
- **Copy:**
  - Button: "Hold to talk" / "Listening…".
  - Reply example: "Done: I set a reminder for you. Two items need your OK on screen."
  - Tap cards: a ConfirmCard ("Add 'Swimming kit' reminder for Adam, Sat 08:30") and an ApprovalCard (Renewal pack · Omar).
  - Footnote: "Voice can't approve anything. Tap to confirm."
- **States:**
  - **FirstUseNotice (web):** "Your browser may send audio to its own speech service to turn it into text." with **Continue** and **Type instead**.
  - **MicDenied:** "SPIDY can't use the microphone. Allow it in your browser or phone settings, or type instead." with **Type instead**.
  - **Unsupported:** the mic button is hidden, with the line "Voice isn't available in this browser."
  - **Offline:** "Voice needs a connection."
- **A11y:**
  - The button is labelled "Hold to talk". A single tap toggles listening, as the alternative to holding (2.5.7).
  - The listening state is announced.
  - The red dot carries the text "Listening".

### 6.8 Screen 8: Agent marketplace (§19.11)

- **Frames:**
  - `M/08 Agents/Default`, `M/08 Agents/Detail` (sheet), `M/08 Agents/Confirm` (L2 enable);
  - `M/08 Agents/Loading`, `M/08 Agents/Empty`, `M/08 Agents/Error` (switch reverts, toast), `M/08 Agents/Offline`, `M/08 Agents/Denied`;
  - `W/08 Agents/Default` (3 columns, side sheet).
- **Layout:** sections "Active", "Available on your plan" and "Coming later". The cards sit in 1, 2 or 3 columns by width.
- **Card content:**
  - name ("P0 Family Renewals");
  - one-line purpose;
  - what it can do at most, in words. For example P0: "Prepares packs you approve" (L3);
  - status badge (Built, MVP, Advanced or Future, shown as "Active", "Available" or "Coming later");
  - plan badge;
  - needed integrations with their tier ("Google Calendar · T1");
  - the enable switch.
- **Agents (from §20):**

  | Section | Agents |
  |---|---|
  | Active | P0 Family Renewals |
  | Available on your plan (Phase 2) | P1 Command Center · P2 Memory · P3 Daily Life · P4 Document Intelligence · P5 Personal Finance · P6 Family (Family plan only) |
  | Coming later (no switch) | P7 Dubai Lifestyle · P8 Travel and Mobility · P9 Health and Wellness · P10 Shopping · P11 Proactive |
- **Actions:**

  | Action | Level |
  |---|---|
  | Enable or disable an agent: ConfirmCard "Turn on P5 Personal Finance for the Haddad family?" | L2 |
  | Connect an integration | Goes to Settings > Integrations |
  | Open the agent's activity | L0 |
- **States:**
  - **Not on plan:** the switch is disabled, with "Included in SPIDY Personal Premium".
  - **Error:** the switch reverts, and a toast says "Couldn't change P5. Nothing was changed."
  - **Empty:** "No agents to show." This should not happen, but is designed anyway.
- **A11y:**
  - Each card is a group, and the switch is labelled "Turn on P5 Personal Finance".
  - "Coming later" is text, not greyed-out text alone.

### 6.9 Screen 9: Personal memory (§19.12)

- **Frames:**
  - `M/09 Memory/Default`, `M/09 Memory/Off`, `M/09 Memory/Edit` (sheet);
  - `M/09 Memory/ForgetAll-Pending` (ApprovalCard L3), `M/09 Memory/Export-StepUp` (ApprovalSheet L4);
  - `M/09 Memory/Loading`, `M/09 Memory/Empty`, `M/09 Memory/Error`, `M/09 Memory/Offline`, `M/09 Memory/Denied`;
  - `W/09 Memory/Default`.
- **Layout:** a header with the memory switch and explanation, then search, then tabs (Preferences · Facts · Routines · Summaries) as a segmented control on mobile and a start-side list on web, then the danger zone.
- **Row content:** the text; the source ("You said" or "You confirmed"); the date; visibility ("Only you" or "Household"); "Last used 3 Dec".
- **Actions:**

  | Action | Level |
  |---|---|
  | Memory on or off: records or withdraws the `memory_long_term` consent | L1 |
  | Confirm a proposed memory | L1 |
  | Edit or delete one memory, with UndoToast | L1 |
  | **Forget everything** (UI only) | **L3** |
  | **Export my data** | **L4** |
- **Copy:**
  - Off: "SPIDY only uses your last few messages, and keeps nothing long-term."
  - Empty: "Nothing remembered yet. Say 'remember that…' in chat."
  - Forget-all card: "Forget everything SPIDY remembers about you. This can't be undone."
  - Error: "Couldn't load memories." with **Retry**.
- **A11y:**
  - Another member's private memories never appear, not even as a count.
  - The danger zone has a heading.

### 6.10 Screen 10: Calendar (§19.13)

- **Frames:**
  - `M/10 Calendar/Agenda`, `M/10 Calendar/Week`, `M/10 Calendar/AddEvent` (sheet), `M/10 Calendar/Confirm` (L2, an event for Lina);
  - `M/10 Calendar/Reconnect` (token expired banner);
  - `M/10 Calendar/Loading`, `M/10 Calendar/Empty`, `M/10 Calendar/Error`, `M/10 Calendar/Offline`, `M/10 Calendar/Denied`;
  - `W/10 Calendar/Month` (month grid plus agenda side panel).
- **Layout:**
  - A member filter (avatars with names).
  - Day, Week and Month tabs. Mobile defaults to the agenda.
  - Event chips show the member name in text plus a colour edge.
  - Renewal start-by markers carry a flag icon and the label "Start: Renew passport (Adam)".
  - Connected-calendar badge ("Google").
  - **Plan my day** button.
  - The week starts on Monday.
- **Actions:**

  | Action | Level |
  |---|---|
  | Add own event | L1 |
  | Add an event for another member or to a connected calendar | **L2** |
  | Open a renewal marker: goes to that member in Documents | L0 |
  | Download the renewal .ics | L0 |
  | Connect a calendar | Settings |
- **Copy:**
  - Empty week: "Nothing planned. Ask SPIDY to plan your day."
  - Reconnect: "Reconnect Google Calendar. SPIDY's own events still show."
  - Conflict: "This event changed in Google Calendar. Keep which version?"
- **A11y:**
  - Events are listed in time order for screen readers.
  - Dragging an event always has a **Move** button alternative (2.5.7).

### 6.11 Screen 11: Tasks (§19.14)

- **Frames:**
  - `M/11 Tasks/Default` (My tasks), `M/11 Tasks/Household`, `M/11 Tasks/Shopping`;
  - `M/11 Tasks/Assign-Confirm` (L2), `M/11 Tasks/Bulk-Confirm` (L2, "Add 6 school holidays");
  - `M/11 Tasks/Undo` (toast);
  - `M/11 Tasks/Loading`, `M/11 Tasks/Empty`, `M/11 Tasks/Error` (checkbox reverts), `M/11 Tasks/Offline`, `M/11 Tasks/Denied`;
  - `W/11 Tasks/Default`.
- **Layout:**
  - A quick-add field at the top: "Add a task, e.g. buy milk tomorrow".
  - Filters: Today · Upcoming · Done.
  - List switcher: My tasks · Household · Shopping.
- **Row content:** a checkbox (44 hit area); the title; the due date; the assignee as avatar plus name; and an "Added by SPIDY" badge that links to the run.
- **Actions:**

  | Action | Level |
  |---|---|
  | Add own task | L1 |
  | Complete or snooze, with Undo | L1 |
  | Assign to Lina, or add to a shared list | **L2** |
  | Bulk add more than 5 items | **L2** |

  Swipe actions also have a "More" button.
- **Copy:**
  - Empty: "No tasks. Type one above, or ask SPIDY."
  - Error: a toast, "Couldn't mark it done. Try again."
  - Offline: "You're offline. Tasks are read-only until you reconnect." Offline queueing is [Advanced], so it is not shown.
- **A11y:** each checkbox is labelled with the task title, and its state is announced.

### 6.12 Screen 12: Finance dashboard (§19.15)

- **Frames:**
  - `M/12 Finance/Default`, `M/12 Finance/OverBudget`, `M/12 Finance/AddExpense` (sheet), `M/12 Finance/ReceiptRetake`, `M/12 Finance/SharedBudget-Confirm` (L2);
  - `M/12 Finance/Loading`, `M/12 Finance/Empty`, `M/12 Finance/Error`, `M/12 Finance/Offline`, `M/12 Finance/Denied`;
  - `W/12 Finance/Default`;
  - `AR/12 Finance/Default`. This frame is optional, but it is recommended because the bar charts mirror.
- **Layout:**
  - A month selector ("December 2026").
  - Metric tiles: "Spent AED 3,720.00", "Budget AED 6,000.00" and "vs November +8%". They sit in a 2-column grid on mobile and in one row on web.
  - A category bar chart: horizontal bars, direct labels, values with 2 decimals.
  - Budget progress (C29) with a text percentage.
  - Insight cards with a SourceChip ("From your expenses").
  - Recent expenses.
  - Recurring payments.
- **Actions:**

  | Action | Level |
  |---|---|
  | Add an expense by form, chat or receipt photo | L1 |
  | Set own budget | L1 |
  | Change the shared household budget | **L2** |
  | Mark as recurring | L1 |

  **There is no pay button anywhere.** The DEWA row shows a HandOffButton: "Pay in the DEWA app · You complete this there" (T4).
- **Copy:**
  - Empty: "No expenses recorded for this month."
  - Error: "Couldn't load totals." with **Retry**. Totals are hidden rather than shown wrong.
  - OverBudget: in `urgentText`, "Over budget by AED 420.00".
  - Receipt retake: "The receipt is hard to read. Retake it flat, in good light."
- **A11y:**
  - The chart has a text table alternative ("Show as table").
  - Amounts are read as "3,720 dirhams".
  - Other members' private expenses never appear.

### 6.13 Screen 13: Health dashboard (§19.16) · [Advanced], designed now, built in Phase 4

- **Frames:**
  - `M/13 Health/Default`, `M/13 Health/AddReminder` (sheet), `M/13 Health/Refusal` (dosage question);
  - `M/13 Health/Loading`, `M/13 Health/Empty`, `M/13 Health/Error`, `M/13 Health/Offline`, `M/13 Health/Denied`;
  - `W/13 Health/Default` (members as columns).
- **Layout:**
  - A fixed notice at the top: "SPIDY keeps reminders. It does not give medical advice."
  - Appointment cards with a HandOffButton "Open DHA app".
  - Reminder rows and routine toggles.
  - "Health insurance: Omar · expires in 12 days", taken from the documents.
- **Actions:**

  | Action | Level |
  |---|---|
  | Add own reminder or routine | L1 |
  | Add a reminder for Adam | **L2** |
  | Open the DHA app | T4 |
  | A diagnosis or dosage question | Refused (N4) |

  Refusal copy: "I can't give medical advice. Please ask a doctor or pharmacist." with "Open DHA app".
- **States:**
  - **Empty:** "No health reminders yet."
  - **Error:** **Retry**.
  - Push text is always "You have a reminder".
- **A11y:** the notice is the first item read on the screen.

### 6.14 Screen 14: Travel dashboard (§19.17) · [Advanced], designed now, built in Phase 4

- **Frames:**
  - `M/14 Travel/List`, `M/14 Travel/Detail`, `M/14 Travel/Readiness-Approval` (L3 ApprovalCard), `M/14 Travel/BookingRetake`;
  - `M/14 Travel/Loading`, `M/14 Travel/Empty`, `M/14 Travel/Error`, `M/14 Travel/Offline`, `M/14 Travel/Denied`;
  - `W/14 Travel/Default` (list and detail side by side).
- **Layout:**
  - The trip card shows "London · 3 to 10 Mar 2027" and the badge "2 documents need action".
  - The detail screen has: traveller rows with document status (planner logic); a conflict banner ("Adam's passport expired. Renew before you travel."); the itinerary; **Forward a booking**; **Prepare travel documents** (proposes L3); and hand-offs to the airline and hotel.
- **Actions:**

  | Action | Level |
  |---|---|
  | Create own trip | L1 |
  | Create a household trip | **L2** |
  | Save a booking | L1 |
  | Approve the readiness pack | **L3** |
  | Add to a connected calendar | **L2** |
- **Copy:**
  - Empty: "No trips. Tell SPIDY where you're going."
  - Fixed line on every trip: "Check the destination's official entry requirements." Entry rules are never shown as facts.

### 6.15 Screen 15: Document manager (§19.18) · RTL core

- **Frames:**
  - Checks (§3 rule 7): `M/15 Documents/Text200`;
  - Mobile: `M/15 Documents/Default`, `M/15 Documents/MemberDetail`, `M/15 Documents/DocumentDetail` (masked number), `M/15 Documents/Scan-Pick`, `M/15 Documents/Scan-Reading`, `M/15 Documents/Scan-Retake`, `M/15 Documents/Scan-Review`, `M/15 Documents/ManualEntry`;
  - Mobile, approvals: `M/15 Documents/Delete-Approval` (L3), `M/15 Documents/RemoveMember-StepUp` (L4);
  - Mobile, states: `M/15 Documents/Loading`, `M/15 Documents/Empty`, `M/15 Documents/Error`, `M/15 Documents/Offline`, `M/15 Documents/Denied`;
  - Web: `W/15 Documents/Default` (member detail as a side sheet) and `T/15 Documents/Default`;
  - Arabic: `AR/15 Documents/Default`, `AR/15 Documents/DocumentDetail`, `AR/15 Documents/Scan-Retake`, `AR/15 Documents/Scan-Review`, `AR/15 Documents/Empty`, `AR/15 Documents/Error`, `AR/15 Documents/Offline`, `AR/15 Documents/Loading`.
- **Layout:**
  - SyntheticBanner, then the member cards (C16) in the order self, spouse, child.
  - Each card shows its documents and the next-step box.
  - "+ Add a document" opens the ScanPanel.
  - Each rule has an official link.
  - DocumentDetail shows: the masked number "•••• 4821" with **Show**; issue and expiry dates; source ("Scanned, confirmed by Omar"); history; and "Check the official requirement: ICP" (SourceChip plus HandOffButton).
- **Actions:**

  | Action | Level |
  |---|---|
  | Scan and confirm (device-signed) | L1 |
  | "Why this order?" | L0 |
  | Prepare a member's renewal pack | **L3** |
  | Edit fields | L1 |
  | Delete a document (UI only) | **L3** |
  | Remove a member and their documents | **L4** step-up |
  | Open the official portal | T4 |
- **Copy (EN / AR):**

| Element | English | Arabic (draft) |
|---|---|---|
| Title | Documents | المستندات |
| Relationship lines | You (visa sponsor) · Spouse · visa sponsored by Omar · Son · visa sponsored by Omar | أنت (كفيل الإقامة) · زوج/زوجة · الإقامة بكفالة Omar · ابن · الإقامة بكفالة Omar |
| Document labels | Passport · Residence visa · Emirates ID · Health insurance · Driving licence · Car insurance · Car registration · Tenancy contract | جواز السفر · تأشيرة الإقامة · الهوية الإماراتية · التأمين الصحي · رخصة القيادة · تأمين السيارة · تسجيل السيارة · عقد الإيجار |
| Expiry words | expired 3 days ago · expires in 12 days · expires in 30 days · valid for 2 years | انتهى منذ 3 أيام · ينتهي خلال 12 يومًا · ينتهي خلال 30 يومًا · صالح لمدة سنتين |
| Next step | Next: Renew passport · start by 15 Dec 2026 | التالي: تجديد جواز السفر · ابدأ قبل 15 ديسمبر 2026 |
| Reason (planner) | The passport expired 3 days ago. | انتهت صلاحية جواز السفر منذ 3 أيام. |
| Blocked reason | The residence visa expires in 30 days. Omar sponsors this visa, so Omar's residence visa is renewed first. | تنتهي تأشيرة الإقامة خلال 30 يومًا. يكفل Omar هذه الإقامة، لذا تُجدَّد إقامة Omar أولًا. |
| More steps | + 2 more steps in order | + خطوتان أخريان بالترتيب |
| Buttons | Why this order? · Prepare Adam's renewals | لماذا هذا الترتيب؟ · جهّز تجديدات Adam |
| All good | All good. Nothing to renew. | كل شيء على ما يرام. لا شيء للتجديد. |
| Rule note | SPIDY's planning policy. Check the official requirement. | هذه سياسة التخطيط في SPIDY. تحقّق من المتطلب الرسمي. |
| Masked number | •••• 4821 · Show | ‎•••• 4821‎ ⟦LTR⟧ · إظهار |
| Scan | Take photo · Upload a document photo · The Reader is reading the document… | التقط صورة · ارفع صورة مستند · القارئ يقرأ المستند… |
| Retake | Retake needed · Tilt the card slightly away from the light. · Please take the photo again. | يلزم إعادة التصوير · أمِل البطاقة قليلًا بعيدًا عن الضوء. · يُرجى التقاط الصورة مرة أخرى. |
| Review fields [Built copy] | Name on document · Document number · Issue date · Expiry date · Family member · Confirm and save | الاسم في المستند · رقم المستند · تاريخ الإصدار · تاريخ الانتهاء · فرد العائلة · تأكيد وحفظ |
| Save blocked | Enter a valid expiry date to save. | أدخل تاريخ انتهاء صالحًا للحفظ. |
| Vault switch | Keep a copy of the scan (optional) | الاحتفاظ بنسخة من المسح (اختياري) |

- **States:**

| State | English | Arabic (draft) |
|---|---|---|
| Loading | Member-card skeletons | n/a |
| Empty | No family members yet. Load the demo family to try SPIDY. [Built copy] + **Load the demo family** | لا يوجد أفراد في العائلة بعد. حمّل العائلة التجريبية لتجربة SPIDY. · حمّل العائلة التجريبية |
| Error | Couldn't load your documents. + **Retry** · Reader failure: "The Reader couldn't read this. Nothing was saved." | تعذّر تحميل مستنداتك. · إعادة المحاولة · تعذّر على القارئ قراءة هذا. لم يُحفظ شيء. |
| Offline | Banner; cached wallet read-only; scan disabled: "Scanning needs a connection." | يحتاج المسح إلى اتصال. |
| Denied | You don't have access to this. | ليس لديك صلاحية الوصول إلى هذا. |

- **A11y:**
  - Each document row reads as one item, for example "Passport, expired 3 days ago".
  - The avatar reads "Adam Haddad, expired document".
  - The number is announced only after **Show**.
  - The document number is `mono` and LTR inside RTL.

### 6.16 Screen 16: Notifications and the ApprovalSheet (§19.19) · ApprovalSheet is RTL core

- **Frames:**
  - Checks (§3 rule 7): `M/16 Approval/Text200`, `M/16 Approval/Reflow320`;
  - Notifications: `M/16 Notifications/Default`, `M/16 Notifications/Filtered` (Documents), `M/16 Notifications/Expired`;
  - ApprovalSheet: `M/16 Approval/L3-Review`, `M/16 Approval/L3-Busy`, `M/16 Approval/L4-StepUp`, `M/16 Approval/Done`, `M/16 Approval/Failed`, `M/16 Approval/Expired`;
  - Confirm: `M/16 Confirm/L2`;
  - States: `M/16 Notifications/Loading`, `M/16 Notifications/Empty`, `M/16 Notifications/Error`, `M/16 Notifications/Offline`, `M/16 Notifications/Denied`;
  - Web: `W/16 Notifications/Panel` (a panel sliding in from the end side) and `W/16 Approval/L3-Review` (centred dialog);
  - Arabic: `AR/16 Approval/L3-Review`, `AR/16 Approval/L4-StepUp`, `AR/16 Approval/Expired`, `AR/16 Approval/Failed`, `AR/16 Notifications/Default`.
- **Layout:**
  - "Needs your OK" (with time left on each) above "Activity" (newest first).
  - Filters: All · Documents · Family · Finance · System.
  - **Mark all as read**.
  - The link "How SPIDY worked it out" opens the activity log.
- **Actions:**

  | Action | Level |
  |---|---|
  | Open and approve or decline | L2 confirm · L3 signed · L4 step-up |
  | Mark read | L1 |
  | Undo a recent L1 action | L1 |
- **ApprovalSheet copy (EN / AR):**

| Element | English | Arabic (draft) |
|---|---|---|
| Sheet title | Approval needed | مطلوب موافقتك |
| Pack title | Renewal pack · Adam Haddad | حزمة تجديد · Adam Haddad |
| Who | Who this affects: Adam Haddad | من يتأثر: Adam Haddad |
| Items [Built copy pattern] | • Reminder: Renew passport · 15 Dec 2026 · • Reminder: Renew residence visa · after Omar's · • Calendar file with 3 event(s) | • تذكير: تجديد جواز السفر · 15 ديسمبر 2026 · • تذكير: تجديد تأشيرة الإقامة · بعد إقامة Omar · • ملف تقويم يضم 3 أحداث |
| Draft | Draft message (not sent) | مسودة رسالة (لم تُرسل) |
| Fingerprint | Fingerprint (SHA-256) · Copy | البصمة (SHA-256) · نسخ |
| Expiry and signing [Built copy] | Expires 10:52. Approving signs this exact content with this device's key. | تنتهي الصلاحية 10:52. الموافقة توقّع هذا المحتوى بعينه بمفتاح هذا الجهاز. |
| Interim key note [Built copy] | (Interim software key on this phone.) | (مفتاح برمجي مؤقت على هذا الهاتف.) |
| Buttons | Approve with this device · Decline | وافق من هذا الجهاز · رفض |
| L4 step-up | Confirm it's you · Use fingerprint or device PIN | تأكيد هويتك · استخدم بصمة الإصبع أو رمز الجهاز |
| Done | Approved. SPIDY prepared the pack. | تمت الموافقة. جهّز SPIDY الحزمة. |
| Failed | Not approved. Nothing was changed. | لم تتم الموافقة. لم يتغيّر شيء. |
| Expired | Expired. Ask SPIDY again to prepare a new one. | انتهت الصلاحية. اطلب من SPIDY تجهيز واحدة جديدة. |
| Changed payload (409) | This request changed after it was shown. Nothing was approved. | تغيّر هذا الطلب بعد عرضه. لم تتم الموافقة على أي شيء. |

- **Notification states:**

| State | English | Arabic (draft) |
|---|---|---|
| Empty | You're all caught up. | لا يوجد جديد. |
| Expired row | Greyed out, with "Expired. Ask SPIDY again to prepare a new one." | انتهت الصلاحية. اطلب من SPIDY تجهيز واحدة جديدة. |
| Error | Couldn't load notifications. + **Retry** | تعذّر تحميل الإشعارات. · إعادة المحاولة |
| Offline | Banner; cached list; approve disabled: "Approving needs a connection." | تحتاج الموافقة إلى اتصال. |
| Denied | You don't have access to this. | ليس لديك صلاحية الوصول إلى هذا. |

- **A11y:**
  - When the sheet opens, focus moves to "Approval needed".
  - The payload is read in order.
  - The fingerprint is read as "fingerprint", with a Copy action.
  - Escape closes the sheet on web.
  - Push text never contains personal data ("You have 1 item to review").

### 6.17 Screen 17: Settings (§19.20) · RTL core

- **Frames:**
  - Mobile: `M/17 Settings/Default`, `M/17 Settings/Devices`, `M/17 Settings/Integrations`, `M/17 Settings/Privacy`, `M/17 Settings/Language-Restart`, `M/17 Settings/Invite-StepUp` (L4), `M/17 Settings/DeleteAccount-StepUp` (L4), `M/17 Settings/RowSaved`, `M/17 Settings/RowError`;
  - States: `M/17 Settings/Loading`, `M/17 Settings/Empty` (no devices other than this one), `M/17 Settings/Error`, `M/17 Settings/Offline`, `M/17 Settings/Denied` (an adult opens Household roles);
  - Web: `W/17 Settings/Default` (list on the start side, detail on the end side);
  - Arabic: `AR/17 Settings/Default`, `AR/17 Settings/Devices`, `AR/17 Settings/Language-Restart`, `AR/17 Settings/Error`, `AR/17 Settings/Offline`, `AR/17 Settings/Loading`.
- **Groups:** Account · Household and members · Devices · Integrations · Notifications · Language and accessibility · Privacy and data · Help · About.
- **Actions:**

  | Action | Level |
  |---|---|
  | Change language | L1 |
  | Manage members and roles; invite an adult | **L4** |
  | Remove a device | L1 own device, signed |
  | Sign out; sign out everywhere | L1 |
  | Connect a calendar, read scope | **L2** |
  | Connect a calendar, write scope | **L4** |
  | Set quiet hours and channels | L1 |
  | Withdraw a consent | L1 |
  | Export household data | **L4** |
  | Delete account (7-day grace, Target) | **L4** |
  | Standing rules | [Advanced], shown as "Coming later" |
- **Copy (EN / AR):**

| Element | English | Arabic (draft) |
|---|---|---|
| Title | Settings | الإعدادات |
| Groups | Account · Household and members · Devices · Integrations · Notifications · Language and accessibility · Privacy and data · Help · About | الحساب · الأسرة والأفراد · الأجهزة · التكاملات · الإشعارات · اللغة وإمكانية الوصول · الخصوصية والبيانات · المساعدة · حول |
| Device row | Omar's phone · Android · Software key · Last seen today 08:12 | Omar's phone ⟦as entered⟧ · Android · مفتاح برمجي · آخر ظهور اليوم 08:12 |
| Key types | Hardware key · Software key | مفتاح عتادي · مفتاح برمجي |
| Integration row | Google Calendar · T1 · Read only | Google Calendar · T1 · قراءة فقط |
| Consents | AI replies (model providers outside the UAE) · Long-term memory · Keep scan copies · Version 1 · given 15 Dec 2026 | ردود الذكاء الاصطناعي (مزوّدو نماذج خارج الإمارات) · الذاكرة طويلة الأمد · الاحتفاظ بنسخ المسح · الإصدار 1 · مُنحت 15 ديسمبر 2026 |
| Quiet hours | Quiet hours · 22:00 to 07:00 | ساعات الهدوء · 22:00 إلى 07:00 |
| Language | Language · English · العربية | اللغة · English · العربية |
| Restart warning | SPIDY will restart to switch to Arabic. · Restart now · Cancel | سيُعاد تشغيل SPIDY للتبديل إلى العربية. · إعادة التشغيل الآن · إلغاء |
| Danger zone | Export household data · Delete account | تصدير بيانات الأسرة · حذف الحساب |
| Sign out | Sign out · Sign out everywhere | تسجيل الخروج · تسجيل الخروج من كل الأجهزة |
| Row saved / error | Saved · Couldn't save. Try again. | تم الحفظ · تعذّر الحفظ. حاول مرة أخرى. |

- **States:**

| State | English | Arabic (draft) |
|---|---|---|
| Loading | Row skeletons | n/a |
| Empty (devices) | Only this device is registered. | هذا الجهاز هو الوحيد المسجَّل. |
| Error | Couldn't load settings. + **Retry** | تعذّر تحميل الإعدادات. · إعادة المحاولة |
| Offline | Banner; rows read-only: "Changes need a connection." | تحتاج التغييرات إلى اتصال. |
| Denied | You don't have access to this. | ليس لديك صلاحية الوصول إلى هذا. |

- **A11y:**
  - "Help" sits in the same place on every page (3.2.6).
  - Removing the current device shows a warning first, "This signs you out on this phone".
  - Each switch is labelled with its row title.

### 6.18 Screen 18: Subscription (§19.21) · Phase 3

- **Frames:**
  - `M/18 Subscription/Default`, `M/18 Subscription/Compare`, `M/18 Subscription/QuotaReached` (banner), `M/18 Subscription/PastDue`, `M/18 Subscription/CheckoutCancelled`, `M/18 Subscription/ChangePlan-StepUp` (L4);
  - `M/18 Subscription/Loading`, `M/18 Subscription/Empty` (no invoices yet), `M/18 Subscription/Error`, `M/18 Subscription/Offline`, `M/18 Subscription/Denied` (an adult who is not the owner);
  - `W/18 Subscription/Default` (comparison table with plans as columns).
- **Layout:** the current plan card; a usage meter ("312 of 600 AI actions", illustrative; storage); the plan comparison; billing history.
- **Plans** (prices are **Assumptions** from §21.3, and the frames label them so):

  | Plan | Price |
  |---|---|
  | SPIDY Personal Free | AED 0 |
  | SPIDY Personal Premium | AED 29 a month or AED 290 a year |
  | SPIDY Family | AED 49 a month or AED 490 a year |
- **Actions:**

  | Action | Level |
  |---|---|
  | Upgrade or change plan: opens the processor's hosted checkout, so SPIDY never sees card data | **L4** for a plan change (§14.10) |
  | Cancel at period end | **L4** |
  | Download invoices | L0 |
- **Copy:**
  - Quota: "You've used this month's AI actions. Reading, viewing and deleting your own data still work."
  - Past due: "Payment failed. Update your payment details at the payment provider."
  - Checkout cancelled: "Checkout cancelled. Nothing changed."
  - Empty: "No invoices yet."
- **A11y:** the meter has text. The comparison table becomes stacked rows at 320 px (1.4.10).

---
## 7. Flows page (prototypes)

Build each flow as a Figma prototype starting point named `Flow <N>: <name>`.
- **Frames:** use instances of the screen frames, copied onto the Flows page.
- **Interactions:** "On tap" navigates. Sheets use "Open overlay". Use "Smart animate" at 250 ms.
- **Steps:** each step below gives the frame and the hotspot that leads to the next frame.
- **Tags:** steps that are not built are tagged on the canvas with their status: [MVP], [Advanced] or [Future].

### 7.0 Core demo (the pitch path, §29.3)

`Flow 0: Core demo`. These frames are mobile `M`. Duplicate them as `W` for the web fallback.

| # | Frame | Hotspot to next | Notes |
|---|---|---|---|
| 1 | `M/05 Home/Default` | Brief card · **Read my brief** | Speaker icon animates; caption shows the sentence being read |
| 2 | `M/05 Home/Default` (scrolled to Ask SPIDY) | Command input, typed "Prepare Adam's passport renewal pack", then **Run** | |
| 3 | `M/05 Home/Default-Running` | (auto after 1.5 s) | Trace steps appear: Listener → Guardian → Planner → SPIDY → Approval gate |
| 4 | `M/06 Chat/Thread-Approval` | Card · **Review and approve** | The reply from §6.6 with the inline ApprovalCard |
| 5 | `M/16 Approval/L3-Review` | **Approve with this device** | Fingerprint, expiry, "Who this affects: Adam Haddad" |
| 6 | `M/16 Approval/Done` | (auto) | "Approved. SPIDY prepared the pack." |
| 7 | `M/05 Home/Default` (Done card visible) | **Calendar (.ics)** | ResultCard: "Done · Adam Haddad", 3 reminders, calendar file, draft (you send it) |

Branch: from frame 2, tap the suggestion "Pay my car fine" to reach `M/06 Chat/Thread-Refusal`. It shows the Guardian refusal and the DubaiNow hand-off.

### 7.1 Workflow 1: "Organize my whole day" (§16.3) · Phase 2

1. `M/05 Home/Default`: type "Organize my whole day", then **Run**.
2. `M/06 Chat/Thread`: reply with a timeline card (today's events, tasks, and "Omar's health insurance expires in 12 days") and **Add to my calendar**.
3. `M/16 Confirm/L2`: "Add 'Renew health insurance' block, 10:00 to 10:30, to Google Calendar". Then **Confirm**.
4. Toast "Added to Google Calendar. Undo" (C12).
5. Alternative: `M/10 Calendar/Reconnect` when the calendar token has expired.

### 7.2 Workflow 2: "Find a local service in Dubai" (§16.4) · [Advanced]

1. `M/06 Chat/Thread`: "Find an AC repair company near JLT that works on Saturday".
2. A reply with 3 place results, each with a SourceChip "Google Places · 10:42" and **Call**. The user calls; SPIDY never contacts anyone.
3. "Remind me to call them tomorrow" leads to an L1 toast "Reminder added. Undo".

### 7.3 Workflow 3: "Plan our family trip" (§16.5) · [Advanced]

1. `M/06 Chat/Thread`: "Plan our family trip to London from 3 to 10 March".
2. `M/16 Confirm/L2`: "Create household trip: London, 3 to 10 Mar 2027, Omar, Lina, Adam". Then **Confirm**.
3. `M/14 Travel/Detail`: the readiness badge "2 documents need action". Then **Prepare travel documents**.
4. `M/14 Travel/Readiness-Approval`, then `M/16 Approval/L3-Review`, then **Approve with this device**, then `M/16 Approval/Done`.

### 7.4 Workflow 4: "Upload a document and track its expiry" (§16.6) · Built core

1. `M/15 Documents/Default`: tap **+ Add a document**.
2. `M/15 Documents/Scan-Pick`: choose the Passport chip, then **Take photo**.
3. `M/15 Documents/Scan-Reading`: "The Reader is reading the document…".
4. Two branches:
   - **(a) Retake:** `M/15 Documents/Scan-Retake` → **Take photo again** → step 3.
   - **(b) Review:** `M/15 Documents/Scan-Review` → pick "Adam Haddad" → **Confirm and save**.
5. `M/15 Documents/Default`: Adam's passport row is updated, and the brief re-plans.
6. Delete branch: from `M/15 Documents/DocumentDetail`, **Delete document** leads to `M/15 Documents/Delete-Approval` (L3).

### 7.5 Workflow 5: "Give me my monthly expense summary" (§16.7) · Phase 2

1. A push notification mock-up: "Your monthly summary is ready" (generic).
2. `M/12 Finance/Default`.
3. **Add expense** leads to `M/12 Finance/AddExpense`, then to the L1 toast.
4. **Change household budget** leads to `M/12 Finance/SharedBudget-Confirm` (L2).
5. The DEWA row shows **Pay in the DEWA app**, which opens an external hand-off overlay: "You complete this there".

### 7.6 Workflow 6: Voice multi-step task (§16.8) · Phase 2 (Android, Arabic), web built

1. `M/05 Home/Default`: tap the mic, which leads to `M/07 Voice/Listening`.
2. `M/07 Voice/Transcript`: "Remind me to pack Adam's swimming kit, add it for Adam too, and sort out my renewals". Then **Send**.
3. `M/07 Voice/Reply`. It is spoken, and shows two tap cards: a ConfirmCard (L2, Adam's reminder) and an ApprovalCard (L3, Omar's pack).
4. Tap **Confirm**, then **Approve with this device**, which leads to `M/16 Approval/L3-Review`.

There is no voice approval anywhere. The footnote reads "Voice can't approve anything."

### 7.7 Workflow 7: Proactive upcoming reminder (§16.9) · Phase 2 (scan, push)

1. A lock-screen push: "You have 1 item to review" (no personal data).
2. `M/16 Notifications/Default`: tap the approval row.
3. `M/16 Approval/L3-Review` (Omar's pack), then **Approve with this device**, then Done.
4. Expired branch: `M/16 Approval/Expired`.

### 7.8 Workflow 8: "Arrange an appointment" (§16.10) · Phase 2 reminders, [Advanced] health

1. `M/06 Chat/Thread`: "Arrange a dentist appointment for Adam next week".
2. A reply with suggested free slots and the hand-off **Open DHA app · You complete this there**.
3. The user types "Booked Wednesday 5.30 pm at the clinic".
4. `M/16 Confirm/L2`: "Add 'Dentist' reminder for Adam, Wed 17 Dec, 17:30". Then **Confirm**.
5. `M/10 Calendar/Agenda` shows the new event.

---

## 8. Build checklist and frame count

| Set | Frames (minimum) |
|---|---|
| `M` (mobile) | 186 frames named in §6 (including 5 text-scaling and reflow checks) |
| `W` (web 1440) | 19 named frames (one per screen, plus `W/16 Approval/L3-Review`) |
| `T` (768) | 3: Home, Chat, Documents |
| `AR` and `ARW` | 32: Home (6), Chat (5), Documents (8), Approval and Notifications (5), Settings (6), Onboarding language (1), optional Finance (1) |
| Flows | 9 prototypes (core demo + 8 workflows) |
| **Total** | **240 named frames + 9 flows** |

**Before asking for approval, check:**
1. `python design/scripts/check_contrast.py` passes, and no frame uses a pair outside `contrast-pairs.json`. The Figma plugin "Stark" or "Contrast" can spot-check this.
2. Every interactive element has the 44 × 44 `_target` overlay.
3. Every screen frame has the `_a11y` layer (focus order and labels).
4. Every frame that shows household data has the SyntheticBanner.
5. No frame has a pay, submit or send button, and no frame shows a voice approval.
6. Every frame named in `TRACEABILITY.md` exists. Then paste each frame's link into the Evidence column.
7. A native Arabic speaker has reviewed the Arabic copy.
