# 0018. The live notification feed over Server-Sent Events

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice", after the suggestion to build the live feed next.
- **Phase:** 1 (§14.10, §17) and 2 (Screen 16, §19.19)

## Context

ADR 0015 put the notification feed in the app. It was polled every 30 seconds, so a reminder written by the worker took up to 30 seconds to show, and every open app made a list call twice a minute.

The blueprint names a second stream next to the run stream, `GET /api/v1/notifications/stream` (§14.10, §17.6). It also says polling stays as the fallback when a stream drops. Fan-out across API replicas is meant to use Redis pub/sub (§14.8). There is no Redis server yet, and Render runs one API instance.

The path has no household in it. TRACEABILITY flags the household path naming as an open discrepancy (DIS-05).

## Decision

1. **Endpoint.** `GET /api/v1/notifications/stream` returns Server-Sent Events.
   - **Auth:** bearer token, level L0.
   - **Household:** an optional `household_id` query parameter picks the household, and the caller must own it. Without it, the stream uses the account's first household, which is the scope `get_current_user` already sets. Another account's household id gets the same 404 (`tenant_forbidden`) as the list.
   - **Events:**

     | Event | Data | When |
     |---|---|---|
     | `unread` | `{household_id, unread}` | When the stream opens, and each time the count changes, including reads on another device |
     | `notification` | One item, as in the list, plus `household_id`; the event id is the notification id | For each new notification, oldest first |
     | `reset` | `{household_id}` | When the `Last-Event-ID` sent cannot be resumed from |
     | `end` | `{reason: "timeout"}` | When the stream reaches its time limit |

     The first line is `retry: 5000`, followed by keep-alive comments every 15 seconds.
2. **How new rows are found.**
   - Every 2 seconds the stream opens a short-lived session with the request's RLS scope (`copy_context`).
   - It reads the newest 50 rows and the unread count, and sends the rows it has not seen yet.
   - It does not use a timestamp cursor. A transaction that started earlier but committed later writes an earlier `created_at`, which a cursor would skip. The set of seen ids catches the row as long as it is in the newest 50.
   - Without a `Last-Event-ID`, the stream starts from now and does not replay history; the app has just loaded the list.
3. **Time limit.** A stream ends after 5 minutes, and the app opens a new one straight away. The bearer token is checked at each open, so an expired token stops the feed within 5 minutes, and the client's normal refresh applies.
4. **App** (`useInbox` in `app/src/screens/Notifications.tsx`):
   - **Where:** the app streams where `fetch` exposes a body stream, which today is the web. On Android the feed keeps polling, because React Native's `fetch` waits for the whole body. A native SSE module needs the phone build.
   - **While the stream is open:**
     - the 30-second poll pauses;
     - new items go to the top;
     - the unread count comes from `unread` events;
     - `reset` reloads the first page;
     - a stream opened without a `Last-Event-ID` also reloads the first page once, so nothing that arrived between the list call and the stream is lost.
   - **When the stream drops:**
     - the poll takes over, with no message to the user;
     - the stream is retried after 2, 5, 15, 30 and then 60 seconds, sending the last event id;
     - a 401, 403 or 404, or a platform that cannot stream, stops the retries.
   - The panel says "Live: new notifications appear here as they arrive" or, while polling, "Checked every 30 seconds", in English and Arabic.
5. **Client.** `SpidyClient.readEvents` reads both streams:
   - it goes through `raw`, so a 401 refreshes the token once;
   - it reads `id:` and multi-line `data:` fields.

   `streamRun` now uses it too. CORS allows `Last-Event-ID`.

## Consequences

- A reminder from the worker shows in about 3 seconds, not up to 30.
- Each open web app holds one connection and runs two small queries every 2 seconds, which is the same cost as the run stream while it is live. With one API instance this needs no Redis. Before more than one replica, or before many users, the poll should become Redis pub/sub fan-out (§14.8), keeping the same events.
- Browsers allow about 6 connections per origin over HTTP/1.1. The app holds one stream, plus one more while a run is live. Render serves HTTP/2 at its edge.
- **Not done:**
  - push (needs a push service and the phone);
  - preferences and quiet hours;
  - the SSE stream on Android;
  - the household path naming (DIS-05).

## Verification (10 Dec 2026, synthetic data)

- **Tests:** `backend/tests/test_notification_stream.py` has 4 tests:
  - the stream opens with the count and ends;
  - new rows arrive once, oldest first, with live counts;
  - `Last-Event-ID` replays the newer rows, and an unknown id gets `reset`;
  - another household gets 404, and another account's stream never carries this household's rows or ids.
- **PostgreSQL:** the worker test resumes a stream as the NOBYPASSRLS app role.
- **Web check:** headless Chrome against the web export, with the backend and its inline worker. 11 of 11 checks passed:
  - the scan's reminders appeared in 3.7 seconds with the panel open;
  - a new row appeared in 0.3 seconds, at the top;
  - with the stream blocked and the server restarted, the panel said it was polling, showed no error, and still showed a new row by polling;
  - unblocked, the stream came back and was live again;
  - no page errors.
- **Phone check:** not run.
