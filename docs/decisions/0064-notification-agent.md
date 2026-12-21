# 0064. Notification agent: today's summary in the feed, and reading your own alerts

- **Status:** Accepted (22 Dec 2026). The fourth of five agents in `docs/programme/AGENTS_PLAN.md`, on the
  user's "yes start the notification agent".
- **Relates to:** ADR 0012 (worker and expiry scan), ADR 0015 and 0018 (the in-app feed), ADR 0027
  (preferences and quiet hours), ADR 0062 (today's weather).

## Context

- The in-app feed already had document reminders, delivery notices and accepted invitations. They come from
  the daily 07:00 Asia/Dubai check and from events.
- Nothing summed up the day, and SPIDY could not answer "what are my notifications?".
- The plan also listed "tell a family member" (an in-app message to another member). The `notifications`
  table's policy lets a session write only the signed-in person's own rows (`user_id = app_current_user()`),
  and the worker runs each household job as the owner. A message for another member would need the worker to
  write as that person, or a new grant to read the sender's approved action. That changes who may write to
  whom, so it is not decided here.

## Decision

1. **Today's summary.** The daily check (`expiry_scan`) adds one notification a day for the household owner:
   - kind `daily_summary`, title "Today's summary";
   - the body is the brief's own sentence (`service.brief_sentence`, now shared with `GET
     /compliance/briefing`) and today's weather for the emirate, when Open-Meteo can be reached;
   - the key is `summary:{UAE date}`, so later scans the same day add nothing;
   - it is made by the first scan of the day, including the one that follows loading the demo family, so it
     is there at once;
   - severity is "high" when something needs attention, otherwise "info";
   - it is in-app only. The feed is never held for quiet hours (ADR 0027): the person opened the app.
2. **`notifications_list`** (`app/tools/notices.py`, risk level 0, specialist "notifier", named
   "Notifications", Arabic الإشعارات).
   - It reads the person's own feed in their household, newest first, at most 10, unread only by default.
   - It marks nothing read and sends nothing. It is not offered to MCP.
3. **The agent's prompt.** It calls `notifications_list` for "what are my notifications", "any alerts" or
   "what did I miss". It cannot notify someone else; for a message to another member it offers a task for
   them (`task_create`, a one-tap approval).
4. **The app.**
   - The summary shows with a calendar icon, titled in the UI language. The body stays in the server's
     English, as other server-worded notifications do.
   - "What are my notifications?" is added to the Chat suggestions.
5. **No database change.** The summary is written in the owner's own scope, as the reminders already are.

## Not done: a message to another member

To do it safely later, the worker job would:

1. read the sender's approved action in the sender's scope;
2. check that the recipient is still an adult in the household;
3. write the notification in the recipient's scope.

With the separate worker role (ADR 0021), that also needs read grants on `pending_actions` and `memberships`.
That needs its own decision. Until then, a one-tap task for the member does the job.

## Consequences

- One more notification a day for each household owner. It can't be turned off yet; a preference for it
  would need a new channel value (a migration).
- The weather call is made inside the worker's job transaction, once a day per household (cached for ten
  minutes per emirate). If Open-Meteo is slow, the job waits up to its timeout; it never fails because of
  the weather.
- Arabic readers see the summary's body in English until the app words it from structured data.
- The summary is not pinned to the top of the feed. One scan writes all its rows in one transaction, so
  they share a time, and the feed breaks that tie on the row id (ADR 0015). The summary can land among
  that scan's reminders. Seen on screen on 22 Dec; left for a later change.
- Tests never reach Open-Meteo (`tests/test_notification_agent.py`, 7 tests). The PostgreSQL isolation
  test now expects exactly one summary per household, written under RLS by the same scan.
