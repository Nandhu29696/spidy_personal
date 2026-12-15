# 0027. Notification preferences and quiet hours

- **Status:** Accepted (Phase 1, 10 Dec 2026). This is tracker item W30, second in the Priority 1 order of `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "continue with W30".
- **Phase:** 1 (§12.3 `core.notification_preferences`; §14.10 `GET/PATCH /me/notification-preferences`; §18.5 quiet hours; §5.13 guardrails; §19.20 Screen 17 "Set quiet hours and channels")

## Context

The blueprint keeps one row per user and channel (`in_app`, `push`, `digest`), each with `enabled`, `quiet_from` and `quiet_to`. It sets three rules:
- **Quiet hours** default to 22:00 to 07:00 Asia/Dubai (Target, editable) and are "applied on the server before sending".
- **Approvals** that would expire during quiet hours are sent anyway, with generic text.
- **Proactive notifications** respect quiet hours.

Today the in-app feed (ADR 0015, ADR 0018) is the only channel. Nothing in the app interrupts the user: the bell and the feed update quietly. Push is not built (W51), and there is no digest.

## Decision

1. **Migration `0016`: the `notification_preferences` table**, as the blueprint has it.
   - **Key:** (`user_id`, `channel`); the channel is checked against the three names.
   - **Quiet hours:** stored as local Asia/Dubai times, both or neither (a check constraint).
   - **RLS:** forced, own rows only (`user_id = app_current_user()`).
   - **Defaults:** a missing row means the default, so nothing is written until the user changes something.
2. **The channels:**
   - **`in_app`** is always on. The feed is where approvals and reminders arrive, so the API refuses to turn it off (422 `channel_required`).
   - **`push`** is on by default, with quiet hours 22:00 to 07:00. Quiet hours belong to this channel, as the interruptive one; they can be changed or turned off. Because push is not built, the response says `available: false`.
   - **`digest`** is off by default. It also waits for push.
3. **The API:**
   - `GET /me/notification-preferences` returns the three channels, the time zone, and whether it is quiet now and until when.
   - `PATCH` is a device-signed L1 write.
     - It changes only what is sent. `quiet_hours: null` turns quiet hours off.
     - Times are `HH:MM`, 24-hour. A window that starts and ends at the same time is refused (`quiet_hours_empty`). Unknown fields are refused.
   - §19.20 names `PUT`; §14.10, the API contract, names `PATCH`. PATCH is built.
4. **The delivery rule** (`app/notifications/preferences.py`) is the contract the push sender (W51) must call before every alert. `push_send_at(prefs, at, approval, expires_at)` returns one of three answers:
   - **now**;
   - **when quiet hours end**, for an alert raised during quiet hours;
   - **not at all**, when push is off, or when the digest is on and the alert is not an approval.

   An approval that would expire before quiet hours end is sent at once (§18.5).

   The in-app feed is never held: the user opened the app.
5. **App:** a Notifications card in More, in English and Arabic, with four rows:
   - the feed, marked always on;
   - phone alerts, with a switch;
   - quiet hours, with a switch and two 24-hour time fields that are checked before saving;
   - the daily summary, with a switch.

   The phone-alert and summary rows say plainly that they start once push notifications are set up, and that the choice is kept until then.

## Consequences

- **The choices take effect for interruptions only when push lands (W51).** Until then the stored choices and the tested rule are ready, and the card does not pretend otherwise.
- **The user's time zone is fixed to Asia/Dubai.** It is not yet read from a profile: `core.user_profiles` with a time zone is not built.
- **The worker role cannot read this table yet.** The push sender will need a column grant for it (ADR 0021) when W51 is built.
- **Per-category opt-ins are not here.** The opt-ins for proactive categories (documents, bills, family, travel, health) live in `personal.personal_preferences` (`/me/preferences`), a separate item.
- **Tests:**
  - `backend/tests/test_notification_preferences.py`: the quiet-hours window across midnight and within a day; the push rule, including the approval exception and the digest; the defaults; changes and read-back; the refusals; signing.
  - `test_notification_preferences_under_rls` in the PostgreSQL suite, with the table added to the forced-RLS list.
