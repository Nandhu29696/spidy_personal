# 0066. SPIDY's agents: a page that shows each agent, how a request works, and a question to try

- **Status:** Accepted (22 Dec 2026), on the user's "we need to show what are the agents we have and how works.
  how user can use", with the page in the app and the competition documents.
- **Relates to:** ADR 0061 to 0065 (the Travel, Weather, News, Notification and Email agents), ADR 0058 (agent
  reliability), the activity steps ("How SPIDY worked it out") and the guided tour.

## Context

- SPIDY has four core agents (Listener, Guardian, Memory, Brain) and ten specialists. Each tool belongs to one
  specialist (`backend/app/tools/*.py`, `agent=`).
- The app only named the agents in each request's steps and in one line of the tour. Nothing listed them, said what
  each does, or showed a family how to use one. Judges and families had to guess which question reaches which agent.

## Decision

1. **A sheet, "SPIDY's agents"** (`app/src/home/Agents.tsx`). A centred dialog on wide screens and full screen on
   phones, like the approval sheet. Escape closes it on the web. It shows:
   - how a request works, in five numbered steps;
   - the core team, with one line each;
   - the ten specialists, each with what it does, whether it only reads or waits for approval, and a question to try.
     Watcher and Reader have no question: they say where to see them (Today's brief, Add a document).
2. **Two ways in:** a "Meet the agents" button in Ask SPIDY on Home, and a "SPIDY's agents" card at the top of More.
3. **"Try it"** closes the sheet and asks the question in Ask SPIDY on Home, through the same `desk.run` as a typed
   question. Nothing new reaches the server, so the Guardian and the approval levels apply as before. The email
   example still waits for one tap, and the renewal pack still needs an approval.
   - Home then scrolls to Ask SPIDY. On the web the card's position is read at that moment (`scrollIntoView`),
     because `onLayout` on the web only fires when a card's size changes, not when cards above it grow.
   - From More, Home opens with the question already running and scrolls once it is drawn.
4. **The words** are in `agents.*` in English and Arabic. The questions reuse the existing chat ideas where there is
   one, and the trip question reuses `ask.trip` with the same dates as the Ask SPIDY idea.

## Consequences

- No backend change, no migration and no new permission. The TypeScript check passes.
- Checked on screen with a stand-in model: in English at 1440, 390 and 320 px and in Arabic at 1440 px. The sheet
  opens from Home and More, Try it runs the question and Home scrolls to the answer, and nothing spills off the
  screen.
- The Arabic wording is a draft, like the rest of the Arabic, and the demo family's names stay in Latin letters in
  some Arabic questions.
- Not yet tried with the live AI model. Which specialist answers a question is the model's choice, so a Try it
  question can occasionally reach a different specialist; the steps show which one did.
