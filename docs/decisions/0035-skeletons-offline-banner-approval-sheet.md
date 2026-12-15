# 0035. Skeletons, the offline banner and the ApprovalSheet

- **Status:** Accepted (Phase 2, 11 Dec 2026). This completes tracker item W35, the fourth of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`.
- **Phase:** 2. Blueprint references:
  - §19.3: the components `ApprovalSheet`, `Skeleton` and `OfflineBanner`, and the standard states (Loading, Offline);
  - §19.19: Notifications, whose approval rows open the `ApprovalSheet`;
  - `design/FIGMA_SPEC.md` §4 C10, C20 and C23, §3.1 (state copy) and §6.16 (the sheet's copy in English and Arabic).

## Context

The app had three gaps against the standard states:
- **Loading** showed nothing until data arrived, then the empty state was held back. On a slow connection a screen sat blank.
- **Offline** was not shown at all. A request that could not reach SPIDY failed with a raw error, and Chat and approvals still looked usable.
- **Approvals** were full cards stacked in Notifications. §19.19 asks for rows that open a full-screen `ApprovalSheet`.

## Decision

### 1. Skeleton (C20)

- `Skeleton` in `app/src/ui/states.tsx` draws `panel2` blocks in one of five shapes: rows, cards, lines, chat bubbles and tiles.
- **It appears after 300 ms.** A quick load changes nothing on screen.
- **It shows only on a first load.** A screen that reloads after a change keeps its rows, so nothing flickers.
- **Screen readers:** the blocks are `aria-hidden`, and the container is one `progressbar` labelled "Loading".
- **Motion:** the blocks pulse gently, and stop when the system asks for reduced motion.
- **Where it is used:**
  - Home: the family wallet and Up next;
  - Documents;
  - Plan: tasks, bills, the shopping list and the calendar;
  - Money: expenses;
  - Notifications;
  - Chat: the chat list, and the thread while a stored chat opens;
  - More: while the household is looked up.

### 2. Offline banner (C23)

- **How the app knows:** `app/src/lib/network.ts` keeps one "online" flag, fed by two signals.
  - The browser's `online` and `offline` events (web).
  - The client's own requests. A request that gets no response marks the app offline; any response marks it online again. A cancelled request counts for neither.
  - Android has no event here, so there the requests alone decide. The desk polls every 5 seconds, so the banner clears soon after the connection returns.
- **The banner:**
  - a full-width bar under the app bar, on every tab: "You're offline. You're seeing what was already loaded; changes need a connection.";
  - "Back online" for 3 seconds when the connection returns;
  - a polite live region.
- **While offline:**
  - Chat and the Home command bar do not send, and say "Chat needs a connection.";
  - every approval card disables Approve and Decline, and says "Approving needs a connection."

### 3. The ApprovalSheet (C10)

- **In Notifications,** "Needs your OK" lists each L3 and L4 approval as a row: level, title, expiry and summary. A row opens the sheet. L2 stays an inline one-tap card, as §19.3 says.
- **Layout:** full screen on phones; a centred dialog 560 wide, over a dimmed page, when wide.
- **Content:** the same as the `ApprovalCard`, plus:
  - "Who this affects": the person, the people, "you" (export, account deletion), "everyone in your household" (forget all memories) or "the account you invite";
  - a live countdown ("Expires in 9:51"), turning red in the last minute.
- **Steps:**
  - **Review.**
  - **StepUp:** for L4, "Confirm it's you" while the passkey prompt is up.
  - **Done:** "Approved. SPIDY prepared the pack." or "Approved. SPIDY carried it out."
  - **Declined:** "Declined. Nothing was changed."
  - **Failed:** "Not approved. Nothing was changed.", with the reason and **Try again**.
  - **Expired:** "Expired. Ask SPIDY again to prepare a new one." Approving is no longer offered.

  A cancelled passkey prompt returns to Review and says so.
- **Accessibility:**
  - a dialog marked modal;
  - focus moves to the title "Approval needed" when it opens;
  - Escape closes it on the web, except while an approval is running.
- **How it approves:** it uses the same approval path as the cards. `desk.decide` now reports how an approval ended and when the passkey prompt is up. The server is unchanged: device-signed, hash-bound, passkey step-up for L4.
- **Arabic:** the sheet's copy is in `ar.json` and the layout mirrors, including the row chevron.

## Deviations and limits

- **The offline copy is not the spec's.** C23 says "Showing what was saved on this device." The app keeps no data on the device between sessions: it shows only what the open screens had already loaded. The banner says that instead. A device cache (§18.8) is not built.
- **Inline cards stay above each screen.** The `Approvals` block on Home, Chat and the other tabs still shows full cards. Only Notifications uses rows and the sheet. §19.3 allows "inline, or `ApprovalSheet`".
- **No interim biometric mock-up.** For L4 the sheet shows "Confirm it's you" while the browser's own passkey prompt is up; it does not draw a fingerprint dialog of its own.
- **Resizing closes the sheet.** If the window crosses 900 px while the sheet is open (resizing a window, rotating a tablet), the notifications panel changes place, and the sheet closes without approving. Opening it again is one tap.
- **No error "Details" with the trace id yet.** The standard Error state's Retry and Details are not part of this slice; screens still show errors as a line.

## Consequences

- **App only.** No backend or migration change. `npx tsc --noEmit` passes. The backend suites are as after slice 25.
- **Web check, 11 Dec 2026** (Chrome, synthetic data, a MOCK model that proposes the renewal pack, Chrome's virtual authenticator): 20/20. It covered:
  - Notifications lists the L3 pack as a row, which opens the sheet: who it affects, a countdown that moves, focus on the title, a 560-wide centred dialog, and Escape closing it;
  - approving in the sheet shows Done, and the pack ran once;
  - going offline: the banner shows, and Chat will not send; back online for 3 seconds, then gone;
  - a slow first load of Plan shows the skeleton labelled Loading, with its blocks hidden from screen readers;
  - on a phone, an L4 export: a full-screen sheet saying it affects you, approved with the passkey, then Done;
  - in Arabic, an L3 sheet, declined: "Nothing was changed";
  - no page errors.
