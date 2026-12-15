# 0008. Reminders are tasks with an alarm

- **Status:** Accepted (Phase 2, 10 Dec 2026). The user decided this on 10 Dec 2026: "merge reminders into tasks".
- **Phase:** 2

## Context

Phase 0 built `reminders` (`reminder_create` L1, `reminder_delete` L3, and one reminder per step of an approved renewal pack). Phase 2 added `tasks`, which Plan shows. The two overlapped. In the live eval (run 3, 10 Dec 2026), "Remind me to book a dentist appointment" went to `reminder_create` 3 times out of 3. The reminder was saved, but outside Plan, so the user would not see it with their tasks.

## Decision

1. **The item is a task.** A reminder the user asks for (`reminder_create`, or an approved renewal pack) is saved as a private `Task` in the user's household, so it shows in Plan.
2. **The `reminders` row is that task's alarm**, linked by `reminders.task_id` (migration 0003). It holds only when to tell the user. Push delivery is still not built.
3. **They stay in step** through `app/household/alarms.py`:
   - task done, deleted, cancelled, renamed or re-dated → its alarm follows (task routes, undo, `task_complete`);
   - alarm marked done or deleted (`reminder_delete`, `PATCH /me/reminders/{id}`) → the task follows.
4. **Plain tasks get no alarm.** Only an explicit "remind me" or a renewal pack makes one.
5. **The tools keep their names and levels.** `reminder_create` stays L1 for the user's own items; anything for another member goes through `task_create` (L2). The 60 original tests run unchanged.
6. **A user without a household** (possible before setup) still gets a bare reminder row, as before.
7. **Migration 0003** backfills a task for every active reminder whose owner has a household. Its downgrade removes the tasks linked to reminders (the reminder rows keep their title and date), so upgrading again does not duplicate them.

## Consequences

- "Remind me…" now lands in Plan whichever tool the model picks.
- An approved renewal pack adds its steps to Plan as tasks.
- Phase 1 has one fewer table to reason about for content: the alarm row holds a copy of the title, which Phase 1 encrypts along with the task title.
- Tests: `test_reminder_is_a_task_in_plan_and_its_alarm_follows`, `test_approved_renewal_pack_lands_in_plan`.
