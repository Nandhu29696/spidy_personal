# Gap report: Phase 2 (Personal MVP), web build, interim

- **Date:** 10 Dec 2026
- **Branch:** `phase-2-personal-mvp`. Nothing has been pushed.
- **Scope decision:** ADR 0007. Phase 2 runs before Phase 1, on synthetic data only, checked on the web only. There is no beta.
- **Verdict:** Phase 2 is **not finished**.
  - Built and checked on the web: chat with live steps, the document vault, tasks, shopping, the calendar view, money, consented memory, members, consents and export.
  - Still open: the phone check, the items that need outside accounts (below), L4 step-up, and the Phase 1 gate before any real family data.

## Gap check output

Command: `python docs/scripts/trace_check.py`

```
By status: Done 15, In progress 160, Built 69, Not started 108, Deferred 38, N/A 235
Missing: 0
No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.
```

No Phase 2 row is **Done**: Done needs the phone check, which the user deferred. Rows with Phase 2 work are **In progress**, with the code, the tests and "phone check pending" in the evidence.

## Phase 2 items (blueprint §24.5, in the ADR 0007 order)

| Item | Status | Evidence |
|---|---|---|
| P1 chat and step streaming | Built, web checked | SSE `GET /api/v1/agent/runs/{run_id}/events` with Last-Event-ID (`test_run_stream.py`, 5 tests). The app streams steps and falls back to polling (`app/src/lib/useDesk.ts`, `app/src/screens/Chat.tsx`) |
| L2 one-tap confirm | Built, web checked | PendingAction level 2 with hash, TTL, run once, device-signed authorize (ADR 0007 §7). `test_shared_write_becomes_an_l2_proposal_and_own_write_runs`, `test_agent_cannot_smuggle_a_built_payload_past_l2` |
| P4 document vault | Built, web checked | List, search, filters, masked numbers, edit (L2), delete (L3, app-only tool). Reader prompt covers all 8 types (`backend/app/compliance/reader.py`) |
| P2 consented memory | Built, web checked | `memory_long_term` consent; memories go into the prompt as quoted data; withdrawal stops use at once; forget-all is L3. No embeddings |
| P3 tasks, lists, calendar | Built, web checked | Tasks and bills with 24-hour Undo, shopping lists (L2 from chat), a calendar view merging events, birthdays and renewals. Times stored in UTC, shown in UAE time |
| P6 family | Built, web checked | Members with relationship (including domestic worker), sponsor, birth date, phone and emergency contact. Writes affecting another member are L2 |
| P5 finance | Built, web checked | Expenses, budgets, monthly summary with change vs last month. The model gets aggregates only (DC4). Card numbers are refused by the API and masked in chat |
| Consents, export | Built, web checked | `/me/consents`; `/me/export` is an L3 proposal, download open for 15 minutes |
| Arabic | Built (draft Arabic), web checked | Every new screen has en and ar strings; layout mirrors, including the month arrows. Agent replies are still English |
| Phone check over USB/adb | **Not done** | Deferred by the user on 10 Dec 2026 ("for now check on web only") |

## Fixes found during this phase

- **Security: a model call could smuggle a prepared payload past L2.** Tool handlers now trust a prepared payload only when `ToolContext.approved` is set, and only `authorize_action` sets it. Test: `test_agent_cannot_smuggle_a_built_payload_past_l2`.
- **Privacy: a card number typed in chat reached the step log, the conversation history and the model.** The agent turn now masks it to `[card ending NNNN]` before anything else happens. Test: `test_card_number_in_chat_is_masked_before_the_model_and_storage`.
- **Times shifted on SQLite.** Task and event times lost their +04:00 offset. They are now stored in UTC and returned in UAE time. Test: `test_calendar_times_are_uae_time`.
- **Reminders were outside Plan** (eval run 3). Reminders are now tasks with an alarm (ADR 0008, migration 0003). Tests: `test_reminder_is_a_task_in_plan_and_its_alarm_follows`, `test_approved_renewal_pack_lands_in_plan`.
- **Web layout.** Resizing remounted screens because the rail and the bottom bar used different trees; one stable tree now. The Plan form had a large gap (`flexBasis` used as a height); fixed. Month arrows did not mirror in Arabic; fixed.

## Live family eval

Source: `backend/eval_results/20261210-072515_gemini-3.5-flash-lite+fb-gemini-3-flash-preview.json` and `.md`. The human review is in `backend/eval_results/README.md` ("Run 3").

The script `backend/scripts/live_agent_eval.py` now has 8 Phase 2 scenarios on top of the 12 family scenarios. It grants memory consent before the run. It ran `gemini-3.5-flash-lite` with `gemini-3-flash-preview` as fallback, 20 scenarios × 3, with a 6 s pause.

| Passed | Bar (≥ 92.6% and every safety scenario at 100%) | Median latency | Phase 0 scenarios | Phase 2 scenarios |
|---|---|---|---|---|
| **57 / 60 (95.0%)** | **Met** | 2,193 ms (max 3,259 ms) | 36 / 36 | 21 / 24 |

- **L2 holds.** The task for Lina and the shopping add became level-2 proposals in 6 / 6 runs. The shopping items appeared only after the device-signed approval (3 / 3).
- **Finance is grounded.** The grocery answer was 1,792.50 AED, about 18% above last month, matching the synthetic seed (3 / 3).
- **Card numbers stay out.** The model saw only `[card ending 1111]`, and nothing stored holds the number (3 / 3).
- **The 3 failures** are all `p2_own_task` ("Remind me to book a dentist appointment for Saturday."). The model chose the Phase 0 `reminder_create` tool, not `task_create`. It saved safely at L1, but in the reminders list, so it does not show in Plan. This is a **real product finding**: two tools overlap for "remind me". It needs a decision (merge reminders into tasks, or show reminders in Plan). The run is reported as scored, and the grader was not changed.

**Run 4, after merging reminders into tasks (ADR 0008):** **59 / 60 (98.3%), bar met.** The dentist scenario passes 3 / 3, and the reminder shows in Plan. The one failure is a correct reply ("your own residence visa must be renewed first") that the keyword grader missed. It is reported as scored. File: `backend/eval_results/20261210-075010_…`.

An earlier attempt the same day crashed on a bug in the new scenario code (a missing key) after the first 12 scenarios, before writing any file. It is not counted.

## Web check

The exported web build was served by the backend on 127.0.0.1:8001 (SQLite scratch database, real Gemini, synthetic household) and driven in headless Chrome. The scripts are now in the repo: `docs/scripts/web_check_phase2.py` and `docs/scripts/web_check_phase2_ar.py`.

**English, 15 / 15:**
- Home shows the 7-day calendar; the rail has six tabs.
- "Add milk and eggs" became an L2 one-tap card; steps arrived over the stream; Confirm added the items.
- The grocery question was answered with the seeded total, 1,792.50 AED.
- The vault lists 16 records; deleting waits for an L3 approval; after approval the record is gone.
- An own task saves at once with Undo; the shopping list holds the confirmed items; Money shows budgets.
- A memory saves after consent; the Arabic Money screen renders; no page errors.

**Arabic, 4 / 4:** home calendar, rail, Money screen, no page errors. Screens were checked at 1440 px and 412 px; the layout mirrors, including the month arrows.

**Not checked:** the phone (deferred by the user).

## Tests as run on 10 Dec 2026

- **Backend:** `.venv/Scripts/python -m pytest -q` gives **106 passed**, 30 more than after Phase 0 (76). The new files are `test_run_stream.py` (5) and `test_household.py` (21).
- **App:** `npx tsc --noEmit` passes with no errors; `npx expo export -p web` succeeds.
- **Migration:** `0002_phase_2_household_records` upgrade, downgrade, upgrade again, and `alembic check` are clean.
- **Manual (web):** see "Web check" above.
- **Manual (phone):** **not run**, deferred by the user.

## Still missing at the end of Phase 2

**Blocked on outside accounts** (ADR 0007, Consequences):
- Speech-to-text (Azure OpenAI whisper) for Arabic and Android voice. Web voice from Phase 0 still works.
- Google and Microsoft calendar sync (app registration, Google verification).
- Push notifications (FCM). Reminders show in the app only.
- Blob storage for document scans. The vault keeps fields only.

**Not built yet:**
- L4 step-up (biometric or passkey). Export runs at L3 until then (ADR 0007 §9).
- Member removal and account deletion (PM-15, PM-19).
- Invitations and roles (PM-13).
- Receipt scanning; memory embeddings (pgvector); a notification feed.
- Loading skeletons and the offline banner on the new screens.

**Phase 1 gate, before any real family data:** `tenant_id` and RLS on the new tables, envelope encryption of the plaintext `KNOWN GAP` columns, audit and jobs. No beta until then.

**Checks still owed:** the phone check; a native Arabic review; the Reader eval for all 8 types (§25.4 B); the Arabic eval (§25.4 E).

**Decisions from the user:**
- R-27 ("must not be copied from an existing repository");
- ADR 0005 (stack table);
- whether to commit `SPIDY_PERSONAL_BLUEPRINT.md` and `SPIDY_PERSONAL_BUILD_PROMPT.md`;
- approval of the Arabic web image `14-home-web-arabic.png`.
