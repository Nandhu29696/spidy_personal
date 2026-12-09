# SPIDY: Mentor Meeting Brief (10 Dec 2026)

**Status:** two entries, one deadline (15 Dec 2026).

| Entry | Category | One line |
|---|---|---|
| **SPIDY Business** | Best Business AI Agent | An AI compliance officer for UAE small businesses: it watches employees' passports, visas and Emirates IDs, plans renewals in the right order, prepares the work, and acts only after the owner's signed approval. |
| **SPIDY Personal** | Best Personal AI Agent | A family admin agent for UAE residents: a spoken morning brief, a family document wallet (dependants' visas follow the sponsor's), document scanning, reminders, in Arabic and English. |

## What already works (measured, 9 Dec 2026)
- **Agent:** Gemini function calling with a visible step-by-step trace.
- **Specialist roles:**
  - **Guardian:** refuses payments and government submissions before the AI sees them;
  - **Planner:** passport, then visa, then Emirates ID;
  - **Reader:** document photos;
  - **Doer:** reminders, calendar, message drafts.
- **Approvals:** bound to the exact content (SHA-256), signed by a key on the owner's device, expire after 10 minutes, run once.
- **Live evaluation:**
  - two full runs, 52/54 scenario runs passed; the 2 misses were correct answers the grader didn't recognise;
  - 12/12 refusals of payments and submissions;
  - document reader 12/12 after we fixed it guessing hidden numbers (9/12 before).
- **On a real Android phone:** a signed approval ran end to end.
- **Other access:** a web console, and an MCP server so other AI agents can use SPIDY (propose-only).
- **Hosting:** ready for Render + Neon (free); the production image was tested against Postgres.

## What we're building next (by 15 Dec)
- React Native (Expo) apps for **web and mobile** for both entries, on the same tested backend.
- The Personal backend: households, sponsor → dependant links, daily brief.

## Honest gaps
- **No customer interviews yet.**
- **Pricing:** not set.
- **Data:** synthetic only.
- **Personal data:** not field-encrypted yet.
- **Voice on the phone:** not re-verified.

## Questions for the mentor
1. **Two entries:** should one engine power both, or will judges see shared code as one product entered twice? How do we make the difference obvious?
2. **Which entry is stronger** for the overall Dubai AI Agent of the Year? Where should the last 6 days go?
3. **Customer evidence:** can the mentor introduce 3–5 SME owners or PRO businesses for quick interviews before the 15th?
4. **Regulation:** is describing the rules as "SPIDY planning policy, with links to the official ICP/GDRFA sources" enough, or do we need an official source or a partner?
5. **Business model:** subscription per company vs per employee vs through PRO partners: which would a UAE SME accept?
6. **Demo:** show live, or a recorded video with a live backup?
7. **Pitch:** is "we never pay, submit or send without your signed approval" the right headline for trust?

## Ask
- **Introductions:** to SME owners, PRO or typing-service businesses, or an HR/PRO expert who can check our document rules.
