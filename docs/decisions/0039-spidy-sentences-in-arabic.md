# 0039. SPIDY's own sentences in Arabic

- **Status:** Accepted (Phase 2, 11 Dec 2026). Tracker item W64 ("Agent replies in Arabic"), suggested during Phase 2. On 11 Dec 2026 the user pointed out that 34 tracker items were still open; the standing instruction is "continue until everything completed".
- **Phase:** 2. Blueprint references: §19 (Arabic and right-to-left), §25.4 E (the Arabic eval), PP10.

## Context

- Since ADR 0037 the model is told to reply in the language the user writes in, and the Guardian refuses in the request's language.
- The server still wrote some sentences itself, in English only:
  - the fixed replies when the model fails, has nothing to say, or runs out of tool rounds;
  - the approval summary of a proposal. It is the chat reply and the body of the approval card. The card's title is already worded on the device.
- So an Arabic request for a shopping item, a task for another member or a renewal pack got an English sentence in Arabic chat.

## Decision

1. **The request decides.** `app/agent/arabic.py` `language_of()`: any Arabic letter makes the turn Arabic, the Guardian's rule (ADR 0037).
2. **Fixed replies** come from a table of English and Arabic pairs (`FIXED`).
3. **Approval summaries** of the proposals the agent can make in chat are written in Arabic: `task_create`, `shopping_add`, `calendar_add`, `prepare_renewal_pack` and `reminder_delete`.
   - `create_proposal` takes the turn's language. With Arabic it replaces the tool's English summary, and the pending action stores the Arabic one, so the card shows the same sentence as the chat.
   - Names, titles, list names and dates stay as the tools give them; numbers of reminders agree in Arabic (one, two, 3 to 10, 11 and above).
4. **Trace steps worded on the device.** The web check showed the common trace steps in English on an Arabic screen. `stepTitle` in `app/src/ui/trace.tsx` now words them from the step's kind and detail: allowed, refused (with the category), the tool chosen, the answer composed, a tool's "ok", and the approval needed (with the tool's label). English stays as before; tool ids stay as they are.
5. **App-only proposals** (delete a document, forget memories, export, invite, remove a member, change access, delete the account) are made from the app's buttons, not from a message, so they keep the English summary. Their card titles are already in the app's language.

## Tests

- `tests/test_arabic_replies.py` (5): the language rule and the number forms; fixed replies in each language; an Arabic request for a shopping item, a task for another member and a renewal pack gets an Arabic reply and card, and the same proposal asked in English stays English.
- Web check (`webcheck`, `chat`): an Arabic shopping request shows the Arabic summary; the trace steps are in Arabic on the Arabic screen.

## Deviations and limits

- **Draft Arabic**, written by Claude and not reviewed by a native speaker (W53, DIS-16).
- The language is per request, not the app's setting: an English request typed with the app in Arabic gets English, as the model's reply does.
- The live agent eval has not run on the Arabic scenarios (W36), so the model's own Arabic replies are not measured.

## Consequences

- A conversation in Arabic no longer switches to English when SPIDY proposes something.
- A new chat-proposable tool needs its Arabic summary in `arabic.py`; without one it falls back to the English sentence.
