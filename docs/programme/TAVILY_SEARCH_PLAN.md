# Plan: free web search for the News and Scout agents (Tavily)

- **Status:** Proposed, 27 December 2026. No Tavily code is written yet. Waiting for the owner's review and API key.
- **Covers:** task 1 of `SPIDY_fix_prompt.md`.

## The problem

- `news_brief` (News) and `web_research` (Scout) both use Gemini's Google Search grounding, through `ask()` in
  `backend/app/tools/research.py`.
- Tested on 27 December with the key in the local `backend/.env`: ordinary Gemini calls work, but search calls
  return `429 RESOURCE_EXHAUSTED` on both models (`gemini-3.5-flash-lite` and `gemini-3-flash-preview`).
- Google's pricing page lists search grounding as not available on the free tier for these models.
- The live server's key and log have not been checked. Its symptoms match.

## The proposal

Search with Tavily, then let the existing Gemini key summarise the results. No Google search quota is needed.

1. The user asks a question.
2. SPIDY removes emails, card numbers and long numbers, as it does today (`clean_question`).
3. Tavily returns titles, links, dates and short extracts.
4. Gemini writes a short answer from those extracts only, and the source links are shown under it.
5. If Tavily fails or the credits run out, the user gets the short "can't search right now" message.

### Why Tavily

Read from the providers' own pages on 27 December 2026. Check again before building.

| Service | Free amount | Fit |
|---|---|---|
| **Tavily** | 1,000 credits a month, no card; a basic search costs 1 credit | Covers news and web. Stops when used up, with no charge |
| Serper | 2,500 searches, no card | The page doesn't say if this is monthly or one-time |
| Exa | $10 of credit a month | May ask for a card |
| GNews, NewsData.io | 100 a day; 200 credits a day | News is 12 hours late; no general web search |
| NewsAPI.org | 100 a day | The free plan can't be used on a live site |

## Steps

**Owner, first**

- [ ] Create an account at https://www.tavily.com
- [ ] Add `TAVILY_API_KEY=` with the key to `backend/.env`. Never put the key in chat, code or git.
- [ ] Tell Claude the key is in place.

**Claude, after that**

- [ ] Read Tavily's terms for use in a public demo. Stop and report if they don't allow it.
- [ ] Add a Tavily search client and a setting that chooses the search provider, so it can be switched off.
- [ ] Use it in the shared `ask()`, so News and Scout both get it. News uses Tavily's news topic and a date range.
- [ ] Treat web text as data, never as instructions, as today.
- [ ] Keep Gemini usage metered, cache repeated questions for a short time, and add a daily search cap.
- [ ] Log failures by status code only: never the key or the question.
- [ ] Add tests that never reach the network, and an ADR.
- [ ] Update the app's privacy text (English and Arabic) to say that search questions go to Tavily.
- [ ] Check the three questions below on the laptop, then show the owner the results.

**Owner, last**

- [ ] Review and approve the change.
- [ ] Add the key to the server's `.env` in `/opt/spidy/deploy/hostinger` (the app container reads that whole file)
      and approve the deploy.

## Done when

These return a real answer with sources on the live demo:

1. "We're going to London from 15 Jan to 25 Jan. Are our documents ready?"
2. "What documents do I need to sponsor my parents in Dubai?"
3. "What's the news in Dubai this week?"

## Limits and risks

- The 1,000 credits are shared by everyone using the demo: about 33 searches a day.
- Questions leave the server for Tavily as well as Google.
- Tavily's terms and free-plan rate limit have not been confirmed.

## The other option

Turn on billing for the Gemini key's project, with a spending limit. The existing search should then work without
Tavily. Google's page gives 5,000 free searches a month on the paid tier, then $14 per 1,000. One question can use
several searches, and chat may also be charged.

## Related work, already done

Branch `fix/research-recovery`, not committed yet:

- After a passing Google fault, search pauses for 30 seconds instead of 5 minutes. Quota, billing and key errors
  still pause for 5 minutes.
- A refused search moves to the second model at once, without waiting to retry.
- The server log shows Google's error code, without the key or the question.

This makes search recover sooner. It does not fix the missing quota.
