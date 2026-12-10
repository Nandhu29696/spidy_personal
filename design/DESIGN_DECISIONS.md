# Design decisions: changes from the built app

These are the places where the Figma design (`design/FIGMA_SPEC.md`, `design/tokens.json`) differs from what is built today. The built app lives in `app/src/ui/theme.tsx`, `app/src/ui/*`, `app/src/home/Family.tsx` and `app/src/app/index.tsx`.

**Status:** each decision is proposed and waits for the user's approval of the Figma file. Decisions marked *(blueprint)* apply a §19 [MVP] fix exactly as the blueprint states it. Decisions marked *(design)* are choices this spec makes where the blueprint is silent; they need explicit approval.

## Colour and contrast

| ID | Built | Design | Why | Type |
|---|---|---|---|---|
| DD-01 | `due` `#C58A00` for dots, text and avatar | `status.due` `#B07B00` (3.70:1 on panel) for dots; `status.dueText` `#8A6100` for text | The built value is 2.996:1, under 3:1 even for non-text (§19.2, WCAG 1.4.11) | blueprint |
| DD-02 | Status text uses the status colour (`Family.tsx`: `color: statusColor(...)`) | Status text uses `okText`, `dueText`, `urgentText` and `expiredText` | `ok`, `due` and `urgent` fail 4.5:1 as text | blueprint |
| DD-03 | `muted` used on `panel2`, in the next-step reason and the input placeholder | `mutedStrong` `#5A635E` on `panel2` | `muted` on `panel2` is 4.37:1 | blueprint |
| DD-04 | "SPIDY" label in the reply bubble: `accent` on `panel2`, 12 px, weight 900 | `text` colour | 4.44:1 fails. Note: §19.2 allows "bold 14 px or larger", but WCAG's large-text exception needs 14 **pt** bold (about 18.7 px). So 14 px bold would still fail. The blueprint wording should be corrected | design (corrects blueprint) |
| DD-05 | Brief eyebrow "TODAY" in `#FFFFFFCC` (80% white) on `accent` | Solid `onAccent` | Composited, 80% white on accent is below 4.5:1. The checker asserts this pair fails | design |
| DD-06 | Input and command-bar borders use `line` (1.36:1) | `lineStrong` `#8C8475` for every control boundary. Card borders keep `line` | WCAG 1.4.11 | blueprint |
| DD-07 | Member avatar: white initial on the status colour | Neutral `panel2` fill, `text` initial, 3 px status ring. The avatar label includes the status in words | White on `due` is under 3:1. The ring keeps the at-a-glance signal | blueprint |
| DD-08 | Trace role colours: planner `accent2` (2.93), reader `#22B8CF`, watcher old `due` | Planner `accent2Text`, reader `#0F7C8C`, watcher new `status.due`. All are 3:1 or better | Every role dot now passes 3:1, and each step also names its role in text | design |
| DD-09 | Danger button label in `expired` | `status.expiredText` | `expired` is 4.42:1 on `panel2`, where danger buttons can sit | design |
| DD-10 | No focus style | 2 px `focus` `#0B5FA5` ring with a 2 px offset | §19.2 [MVP]; WCAG 2.4.7 | blueprint |

## Size, type and layout

| ID | Built | Design | Why | Type |
|---|---|---|---|---|
| DD-11 | Small buttons about 30 px tall; chips about 30 px; mic button 40 px | Default buttons 44 tall. Small buttons are visibly 36 with a 44 hit area. Chips and the mic have a 44 minimum | SPIDY Target of 44 × 44 (§19.2) | blueprint |
| DD-12 | Greeting 28/900; brief 22/800; member name 19/800; reply 17/25 | Target scale: display 28/36/800, title 22/30/700, heading 18/26/700, body 16/24 | §19.2 target scale | blueprint |
| DD-13 | Platform system font | Same in the app. Figma uses **Roboto** and **Roboto Mono** as stand-ins, because Android is the primary test device | Figma needs a named font | design |
| DD-14 | One breakpoint (two columns from 1000 px) | Compact below 600, medium 600 to 999, expanded from 1000 | Android window size classes. 1000 is kept for the built two-column Home | design |
| DD-15 | Status dot 9 px | 10 px | Keeps the dot on the 2 px grid | design |
| DD-16 | Start-by dates shown as ISO "2026-12-15" | "15 Dec 2026" via `Intl` `en-AE`, or "15 ديسمبر 2026" for `ar-AE` | §19.24 dates rule | blueprint |
| DD-17 | Command bar uses `paddingLeft` and `paddingRight` | Start and end padding | §19.24 RTL | blueprint |

## Components and navigation

| ID | Built | Design | Why | Type |
|---|---|---|---|---|
| DD-18 | Emoji for document types and sound | Material Symbols Rounded outline icons, each with a text label (mapping in FIGMA_SPEC §2). Licence: Apache 2.0, to verify before shipping (see the gap report) | §19.2 [MVP]: emoji render differently on every platform and are read aloud by name | blueprint (icon set is a design choice) |
| DD-19 | One signed-in screen combining Home, chat, approvals, wallet and scan | 18 screens. **Navigation:** a bottom NavBar on mobile (Home, Chat, Documents, Tasks, More) and a start-side rail on web (adds Calendar, Finance, Settings). Notifications are reached from the AppBar bell | The blueprint specifies the screens but not the navigation model | **design, needs approval** |
| DD-20 | — | Six kit components not named in §19.3: AppBar, NavBar, Row, form controls, Sheet, ProgressMeter (C24 to C29) | Needed to build the 18 screens consistently | design |
| DD-21 | Synthetic label as a footnote ("Synthetic demo family.") | A `SyntheticBanner` at the top of every screen with household data | §19.3 [MVP] | blueprint |
| DD-22 | Approval only inline on Home | Inline `ApprovalCard` plus a full-screen `ApprovalSheet` (L3 and L4) opened from notifications | §19.3 [MVP] | blueprint |

## Content

| ID | Decision | Type |
|---|---|---|
| DD-23 | Demo copy uses the real planner output for the Haddad seed. So the brief reads "Most urgent: Adam Haddad's passport expired 3 days ago", not the blueprint's "Omar's health insurance" (TRACEABILITY DIS-04) | design |
| DD-24 | Arabic copy in FIGMA_SPEC is drafted by the assistant and must be reviewed by a native Arabic speaker before approval (§19.24 Arabic QA). Arabic AI replies carry a "تجريبي" (beta) chip | blueprint |
| DD-25 | Usage example "312 of 600 AI actions", matching §21.3, instead of §19.21's "312 of 500" (DIS-06) | design |
| DD-26 | Subscription plan change and cancel are L4 with step-up, following §14.10 rather than §19.22's "n/a" (DIS-07) | design, confirm in Phase 3 |

## Process

| ID | Decision | Type |
|---|---|---|
| DD-27 | No Figma file. On 10 Dec 2026 the user said "No need figma, just create some sample screens img". The 8 images in `design/screens/` stand in for the Figma file, and `FIGMA_SPEC.md` stays the full spec that the app is built from (ADR 0003) | user decision |
| DD-28 | Three tints added as tokens for the sample screens: `surface.accentTint` #EAF5F3 (permission tags, "Added by SPIDY"), `surface.okTint` #E2F3EB and `surface.navActive` #D6ECE8. All three are in `contrast-pairs.json` and pass | design |
| DD-29 | New theme **SPIDY Night**: a dark ink-teal base, mint for SPIDY and primary actions, Dubai gold for highlights, violet for AI reasoning, an 8-point-star (mashrabiya) pattern on hero cards, and the fonts Plus Jakarta Sans, IBM Plex Sans Arabic and JetBrains Mono. Stored as token set `brand`; every pair is in `contrast-pairs-brand.json` (ADR 0004). Replaces the blueprint §19.2 light palette as the app's look; the `core` palette is kept for reference and the blueprint cross-check | user direction ("we should win the competition") |
| DD-30 | Three new visual elements, all built from real planner data: a document readiness ring (16 documents: 1 expired, 10 due, 5 valid), a 90-day renewal timeline, and a colour strip beside the SHA-256 fingerprint so it can be compared at a glance. The approval sheet also lists its four guarantees in words: bound to this exact content, expires, runs once, signed with this device's key | design |
| DD-31 | Documents sample shows `M/15 Documents/MemberDetail` (one member's documents as wallet passes, with the planner steps as a stepper) instead of `Default` | design |
