# 0015. The notification feed in the app (Screen 16), polled, worded on the device

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice", after the suggestion to build the notifications screen next.
- **Phase:** 1 (server feed, ADR 0012) and 2 (Screen 16, §19.19)

## Context

ADR 0012 built the server side: the daily expiry scan writes one notification per due item and stage, and `GET /households/{hid}/notifications` lists them. Before this change, the app never showed them. The only notification surface was the approval queue on each screen.

Screen 16 (§19.19) asks for:

- two sections: **Needs your OK** (approvals waiting, with time left) and **Activity** (newest first);
- filters for All, Documents, Family, Finance and System;
- "Mark all as read", "Open the item", and a link to the activity log;
- expired approvals greyed, with "Expired. Ask SPIDY again to prepare a new one";
- "You're all caught up." when there is nothing;
- full screen on phones, and a panel from the end side on wide screens.

§14.10 lists `GET /households/{hid}/notifications?cursor`, `POST /notifications/{id}/read` and an SSE stream, `GET /notifications/stream`.

The server stored each notification's title and body in English, with the day count from the day of the scan. A reminder written as "expires in 30 days" would still say 30 days a week later, and could not be shown in Arabic.

## Decision

1. **Cursor paging.** `GET /households/{hid}/notifications` takes `cursor` and returns `next_cursor`.
   - Rows are ordered by (`created_at`, `id`), both descending. The cursor is the last row's id, base64url-encoded.
   - The reference time is read in SQL from that row, so it is compared in the database's own storage format. This matters because PostgreSQL gives every row from one scan the same `now()`, and SQLite stores a server default without microseconds.
   - A cursor that does not name one of this user's notifications in this household gets 422 `validation_failed`.
2. **`unread` counts the whole feed**, with its own count query. Before this change it counted only the page.
3. **Mark all as read:** `POST /households/{hid}/notifications/read-all`.
   - It is device-signed (L1), like `POST /notifications/{id}/read`, and marks only this user's rows in this household.
   - The path is not in §14.10. Screen 16's "Mark all as read" needs it.
4. **A structured subject.** Each item now carries:
   - `category`, the Screen 16 filter: document reminders are `documents`, and other kinds fall under `system`;
   - `subject` = {`member_id`, `doc_type`, `expiry_date`, `status`} for document reminders.

   `subject` is read from the dedupe key ADR 0012 already defined (`doc:{member}:{doc_type}:{expiry}:{status}`), so it needs no migration. It never carries a document number (DC2).
5. **The app words reminders itself.** The app builds the title and body from `subject` in the UI language: the member's name, the document's label and the days counted from today (the server's Asia/Dubai date). It falls back to the server's English `title` and `body` when there is no subject, or the member has been removed.
6. **Polling, not SSE yet.**
   - The app reads the first page every 30 seconds while open, again when SPIDY or an approval changes records, and once more 8 seconds later, because a saved document queues a scan through the outbox.
   - Screen 16 names polling as the fallback when the stream drops, with no message to the user.
   - The SSE stream and push are left for later.
7. **Where it shows.**
   - A bell sits in every screen's header (`Bell` in `app/src/screens/kit.tsx`, the Home and Chat headers). Its badge counts unread notifications plus approvals waiting, since both live on Screen 16.
   - On phones the screen fills the space above the bottom bar. The tab underneath stays mounted, so nothing typed is lost.
   - On wide screens it is a 480 px panel on the end side, over a dimmed backdrop.
   - Opening a reminder marks it read and goes to the tab its `link` names (`/plan` goes to Plan).
   - "How SPIDY worked it out" goes to Chat, where the step trace is.

## Consequences

- The scan's day count no longer goes stale in the app. The stored English `body` still does, but it is only a fallback.
- Arabic reminders read naturally, but the Arabic strings are part of the Arabic review that is still open.
- `subject` depends on the dedupe-key format. A new notification kind must either use a `doc:` key or return `subject: null`; `subject_of` ignores any other shape.
- Polling costs one small request per open app every 30 seconds.
- **Not built:**
  - the SSE stream (`GET /notifications/stream`);
  - push, which needs a push service and the phone;
  - notification preferences and quiet hours;
  - the `OfflineBanner`;
  - the Family, Finance and System categories have no producers yet, so those filters show "Nothing here yet."
