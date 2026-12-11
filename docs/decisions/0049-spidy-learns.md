# 0049. SPIDY learns: suggestions from patterns in a person's own records

- **Status:** Accepted (12 Dec 2026). Mentor session of 11 Dec 2026: "the agent should get smarter as people use it." The user chose all three patterns on 12 Dec 2026 (`docs/programme/MENTOR_ACTIONS_PLAN.md`, slice 40). Tracker W82.
- **Phase:** 0 (competition, deadline 15 Dec 2026). Blueprint references: §7.6 (memory and patterns), §10.4 (approval levels), §11 (consent), ADR 0033 (what a member may see).

## Context

- SPIDY remembers only what a person asks it to (consented long-term memory, ADR 0013). It does not yet notice anything by itself.
- The mentor asked for an agent that gets better with use. Judges will look for proof that learning really happens. They will also check that it is safe.
- A model call for each person on each visit would cost money, would send household records outside the UAE, and could not be checked by a test.

## Decision

1. **Three patterns, each a fixed rule in code** (`backend/app/household/insights.py`). No model is called and no record leaves the database.

   | Pattern | What it notices | What it proposes |
   |---|---|---|
   | `repeating_bill` | The same bill or subscription marked done by hand 3 times, 25–35 days apart, with no open or repeating task for it | A monthly reminder, due one interval after the last payment |
   | `late_payment` | A bill paid after its due date in 2 of its last 3 times, with the next one open | A "Pay early" task: at least 3 days before the due date, or the average lateness if that is longer |
   | `renewal_lead` | A done task that renewed a residence visa, Emirates ID or passport, which took N days from creation to done; documents of that type expire within 120 days with no open task for them | One household task to start N + 14 days before the earliest expiry (today if that has passed) |

2. **Consent first.**
   - A new consent purpose, `learning`, is off by default.
   - Home shows an invitation with **Turn on**. It can also be switched under More → Privacy.
   - With the consent off, nothing is computed. Open suggestions are removed.
   - The wording is truthful: patterns stay in the household and are never used to train AI models.
3. **`ai.insights`** (migration 0029): one row per person and pattern `key`.
   - `params` hold the facts the card shows; `proposal` holds the task that accepting creates.
   - Forced RLS on `tenant_id` and `user_id`: an insight is its person's alone, even inside the household. The worker role has no grant.
4. **The API.** Each route needs `tasks.write`.
   - `GET /households/{id}/insights` finds patterns now and lists the open ones. An open suggestion whose pattern has gone (the person made the task themselves) is removed.
   - `POST .../insights/{id}/accept` (device-signed) saves the proposed task with `source = agent`. A private task is L1, with the 24-hour undo. A household task is L2, and the app asks for one more tap first. A second accept is answered 409 `insight_decided`. A task with the same title already open is answered 409 `task_exists`.
   - `POST .../insights/{id}/dismiss` (device-signed) records "Not now".
5. **SPIDY learns from "Not now".**
   - An accepted or dismissed key is never offered again.
   - After 2 dismissals of one kind, that kind needs more evidence: 4 repeats instead of 3, late 3 times out of 3, or 2 past renewals.
   - The card's **Why?** says so.
6. **The app** (`app/src/screens/Noticed.tsx`) shows the "SPIDY noticed" card on Home:
   - an "AI agent" tag;
   - one line on how the suggestion was found ("fixed rules, not an AI model; nothing is paid, sent or submitted");
   - **Accept**, **Not now** and **Why?** on each suggestion, with Why? showing the dates behind it.
   - The server sends structured facts; the app writes the words in English or Arabic. The Arabic is a draft for native review.
7. **Synthetic history.** The demo family's seed adds the past that these rules read:
   - three Salik top-ups paid by hand;
   - three DEWA bills, two paid late;
   - last year's residence visa renewal, which took 19 days.

### Where this differs from the plan

The slice 40 plan in `MENTOR_ACTIONS_PLAN.md` differs from what was built in three ways:

- **No daily job.** The plan named a daily 07:00 job. Suggestions are found when the person opens Home instead. This needs no worker grant, does no work for people who never look, and keeps every row in the person's own RLS scope.
- **Three months of history, not six.** Three months is enough to show each pattern.
- **The module is `app/household/insights.py`,** not `app/agent/insights.py`, because it reads household records and calls no model.

## Consequences

- The behaviour can be tested exactly, and costs nothing per visit.
- The rules are narrow. They notice only what they were written for. New patterns are new code and tests, not new prompts.
- Undoing an accepted task within 24 hours does not reopen the suggestion: the answer stands.
- Titles decide which bills are "the same". A renamed bill starts a new history.

## Checks

- `backend/tests/test_insights.py` (9):
  - off until consent;
  - the three patterns in the synthetic family;
  - accept saves the task once, with undo;
  - a household task is L2;
  - "Not now" is remembered and raises the bar;
  - making the task yourself retires the suggestion;
  - turning learning off clears what waits;
  - suggestions are the person's own and need a signed request;
  - the rules need a real pattern.
- `backend/tests/test_isolation_pg.py::test_insights_under_rls`:
  - rows live in schema `ai`;
  - another adult in the same household sees none and cannot write one;
  - accept works as the app role.
- `webcheck/run.py learn`: the Home invitation, Turn on, the three cards with evidence, accept (L1), Not now, accept with one more tap (L2), and Arabic.
