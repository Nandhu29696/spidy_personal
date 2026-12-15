# 0030. Model Gateway: metering every model call and a monthly AI allowance

- **Status:** Accepted (Phase 1, 11 Dec 2026). This is tracker item W26, fifth in the Priority 1 order of `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "continue with W27. No need to ask further. continue until everything completed".
- **Phase:** 1. Blueprint references:
  - §7.5: the SPIDY Model Gateway owns "per-tenant budget caps and plan quotas from `core.usage_records`" and "token, latency and cost logging".
  - §12.3: `core.usage_records`.
  - §14.4 / §11 (entitlement): 429 `quota_exceeded` with an upgrade hint.
  - §14.10: `GET /households/{hid}/usage`.
  - §19.21 / §21.3: the AI-actions meter ("312 of 600").

## Context

Every model call cost money and nothing recorded it. The only limit was the hourly AI cap (60 requests per hour, ADR 0028/0029), which protects against bursts, not against a month of spend. §7.5 asks the gateway for budget caps and cost logging before any plan or billing exists (plans are Phase 3).

The model calls happen in two places:
- an agent turn (`POST /agent/messages`), which can make several model calls in one run (tool rounds);
- a document read (`POST /…/documents/extract`), one vision call.

## Decision

### 1. One row per model call: `usage_records` (migration 0017)

| Column | Meaning |
|---|---|
| `tenant_id` | The household in the request's RLS context; NULL for an account with no household |
| `user_id` | Who asked |
| `execution_id` | The run id: one AI action can hold several calls |
| `kind` | `agent_turn`, `document_read` (`embedding`, `stt` reserved, CHECK constraint) |
| `model_id`, `tokens_in`, `tokens_out` | As the provider reported them |
| `cost_usd` (numeric 12,6), `price_known` | Cost at the list price on the UAE date of the call |
| `latency_ms`, `occurred_at` | |

- **Append-only under forced RLS** on PostgreSQL. Read: the tenant's rows, or the user's own rows when no tenant. Insert: only as the user, in scope. There is no update or delete policy, so the app role cannot change the ledger.
- Rows are added to the request's session and commit with the action's trace steps. A call that fails is not metered: providers do not bill failed calls.
- The table is in the `public` schema like every other table; W24 moves it to `core`.

### 2. `Metered`: a wrapper, not a new provider

`app/providers/gateway.py` wraps the existing provider for one action (`Metered(llm, db, user_id=, kind=, execution_id=)`). It records `complete` and `extract_json`. The Gemini provider gains `extract_json_with_usage`, which returns the usage the vision call already received; `extract_json` is unchanged for other callers.

### 3. Prices

From the §7.5 table, as listed on 9 Dec 2026, in USD per 1M tokens (input / output):

| Model | Price |
|---|---|
| `gemini-3.5-flash-lite` | 0.30 / 2.50 |
| `gemini-3-flash-preview` | 0.50 / 3.00 |
| `gemini-3.8-flash` | 0.75 / 3.75 until 31 Dec 2026; 1.50 / 7.50 from 1 Jan 2027 |
| `claude-haiku-5-5` | 0.10 / 0.50 |
| `claude-sonnet-5-5` | 2.00 / 10.00 |

These are **Assumptions** copied from the blueprint, not prices read from an invoice. A model with no listed price is charged at the highest listed input and output price, marked `price_known=false`, and logged. So an unknown model can only overstate cost, never hide it.

### 4. The monthly allowance

- **Counted per household** (every member's actions together), or per account when there is no household.
- **The month is the Asia/Dubai calendar month.** It renews at 00:00 Dubai time on the 1st.
- **An AI action is one run** (distinct `execution_id`): an agent turn with three tool rounds is one action, as the user sees it.
- **Two limits, both settings:** `SPIDY_AI_MONTHLY_ACTIONS` (default 600, the §21.3 Premium figure, matching DIS-06) and `SPIDY_AI_MONTHLY_BUDGET_USD` (default 5.0, an Assumption, a cost ceiling until plans exist). Either can be set to 0 to switch it off.
- **Checked before each action.** When either is reached the request is refused before any model call:
  - 429 `quota_exceeded`, Problem Details, `Retry-After` (seconds to renewal);
  - extra fields `renews_on` (date) and `limit` (`actions` or `budget`);
  - message: "This household has used this month's AI allowance (600 AI actions). It renews on 1 January."
- `ProblemException` gains `extra`, merged into the body.

### 5. Showing it

- `GET /households/{hid}/usage` (owner only, `household.all_records`): actions used and limit, split by kind, tokens, cost and budget, `renews_on`. A member gets 403, another account 404.
- The app's More page has an **"AI use this month"** card: a progress bar (`role="progressbar"` with its values), the split, the cost, the renewal date, and a note once the allowance is used. English and Arabic.
- Chat and the document reader show the refusal in plain words with the renewal date (`lib/limits.ts`), not a raw error.

## Deviations and limits

- **The cap can be passed by one action.** The check runs before an action; the action's own cost is known only afterwards. One action is small (cents), so this is accepted rather than adding a reservation step.
- **Calls with no household are metered to the account, not refused.** §7.5 says the gateway refuses any call without `tenant_id` context. Accounts with no household exist today (a new account before it creates one) and can use chat; refusing them would break sign-up. Their rows carry `tenant_id` NULL and RLS limits them to the user. Recorded as DIS-12.
- **Cost goes to `usage_records`, not `ai.agent_execution_steps`.** §7.5 names the steps table. The trace steps are unchanged; the ledger is the one place budgets are read from, and steps keep no money values. Part of DIS-12.
- **No product-wide budget.** Only per household. A global ceiling needs the Render alerting work (W36).
- **No plans or tiers.** The limit is the same for everyone until Phase 3 (subscription, `users.tier` still unenforced). The §21.3 upgrade hint is not shown, because there is nothing to upgrade to.
- **Not built here:** the §7.7 redaction pre-processor, the Haiku fallback (W45, needs an Anthropic key), routing by complexity, the read-only mode at the cap ("read-only answers", §7.5 rule 2: today the action is refused instead).

## Consequences

- Every model call is now on a ledger the owner can see, and spend has a ceiling per household per month.
- A deployment must run `alembic upgrade head` (0017) before this code serves requests; the user's dev DB is at 0014.

**Tests:**
- `backend/tests/test_model_gateway.py`, 11 tests: prices (including the 1 Jan 2027 change), the Dubai month, an agent turn with tool rounds metered as one action, a document read, refusal at the action limit, refusal at the budget, last month not counted, an account with no household, owner-only usage (member 403, other account 404), an unpriced model marked and charged high.
- `backend/tests/test_isolation_pg.py`: `test_usage_records_under_rls` (no cross-household read, no insert as another user, no update or delete).
- Migration 0017 up, down and up on SQLite (scratch copy) and PostgreSQL (`spidy_mig`), `alembic check` clean.
- Web check, 11 Dec 2026, synthetic data and a mock model that reports synthetic usage, with the limit set to 3: 18/18 (card at 0 of 3, three metered actions, the fourth refused in chat and in the reader, card at 3 of 3 with the note, Arabic card and message).
