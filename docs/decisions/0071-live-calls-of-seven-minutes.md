# 0071. A live call can last seven minutes on the free Gemini key

- **Status:** Accepted (29 Dec 2026). The owner asked for calls of at least 5 to 7 minutes on the free key, with no
  added cost. Not deployed yet.
- **Changes:** ADR 0056, point 7 (cost and limits). **Relates to:** ADR 0030, ADR 0069.

## Context

- Calls ended after a minute or two with "The AI allowance is used up", although Google had refused nothing.
- Live models have no price in SPIDY's list, so each turn was metered at the highest listed price. In a test call of
  eight short turns (88 seconds), Gemini reported about 9,600 input tokens on the first turn and 14,400 on the
  eighth, because every turn sends the whole call again. SPIDY priced that at about US$0.25, the whole demo budget.
- Each turn was also one AI action, so 25 actions meant at most 25 replies.
- The Gemini key has no billing. Google's price page lists free use of the Live model.

## Decision

1. **A whole call is one AI action.** The number of actions is checked when a call starts, not during it.
2. **`SPIDY_LIVE_FREE_TIER`** (default false): when true, a call's own tokens are recorded at US$0. Set it only while
   the key has no billing. Other models a call uses, such as web research, are metered as before.
3. **The time limit is 420 seconds** (was 300): `SPIDY_LIVE_MAX_SECONDS`.

## Consequences

- With the setting on, the time limit and the number of calls limit live voice, not the money budgets.
- **If billing is turned on, remove `SPIDY_LIVE_FREE_TIER`.** Otherwise real cost is not counted. Without it, the
  money budget ends calls early, as before.
- Google's own free limits still apply, are shared by everyone using the key, and can change. SPIDY cannot see how
  much is left.
