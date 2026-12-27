# 0069. Judge demo: higher limits per demo, and one daily cap for the whole server

- **Status:** Accepted (27 Dec 2026). The owner approved the numbers below. Not deployed yet.
- **Relates to:** ADR 0030 (allowance), ADR 0048 (judge demo), ADR 0055 (natural voice).

## Context

- Each demo has its own household and allowance, so one judge can't use up another's. **Start over**, or the
  24-hour end, gives a new demo with a full allowance.
- With the natural voice on, reading a reply aloud counted as a second AI action, so 25 actions were about 12
  questions.
- Nothing capped the total: up to 200 open demos at US$0.25 each is about US$50 in 24 hours.
- A judge who reached the limit was told to wait for next month, although Start over fixes it at once.

## Decision

1. **Per demo:** 50 AI actions and US$0.30 (were 25 and US$0.25), and 40 AI requests an hour (was 20).
2. **Reading a reply aloud is not an AI action.** Its cost still counts towards the budget, and it still counts
   as a request in the hourly limit.
3. **A daily cap for the whole server:** `SPIDY_AI_DAILY_BUDGET_USD`, 5 on the judge demo, 0 (off) by default.
   - The day is the Dubai day. Past the cap, new AI actions get 429 `daily_budget_reached` until midnight there.
     Everything that doesn't use AI keeps working.
   - The cost is kept in `core.ai_spend` (migration 0037), a row per model call with only the day and the cost.
     `usage_records` can't be used: row-level security hides other households, and its rows are erased with an
     ended demo.
4. **Clear messages** in English and draft Arabic: in the demo, a used-up family is told to press Start over; the
   daily cap has its own message.

## Consequences

- The most the demo can cost in tokens is about US$5 a day, plus the actions already running when the cap is reached.
- One visitor who keeps starting new demos could use the day's cap for everyone: at least 17 demos at US$0.30.
- **Not counted:** Google's charge per web search, and any search provider. Costs are list prices, not the bill. Keep
  a spending limit on the Gemini key as well.
- Google's own quota for the key is shared by every demo. These settings don't change it.
- An existing server keeps its old numbers until its `.env` is changed: `judge-demo.sh` writes them only for a
  new one.
