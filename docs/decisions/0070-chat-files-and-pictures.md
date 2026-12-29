# 0070. Chat: ask about a photo or document, and SPIDY draws pictures

- **Status:** Accepted (29 Dec 2026), on the owner's request. Not deployed yet. Pictures are built but off.
- **Relates to:** ADR 0030 (allowance), ADR 0034 (chats), ADR 0056 (live voice), ADR 0069 (demo limits).

## Decision

1. **Files with a question.** Up to 3 files, 5 MB each and 10 MB together: JPEG, PNG, WebP, PDF, Word (.docx) and
   plain text. The server decides the type from the bytes.
2. **Nothing is stored.** Files go to Gemini with that question. The chat keeps the question and the file names. The
   message box is empty again once the question is sent (changed 29 Dec 2026, on the owner's request); if no answer
   came, the files return to it. An edited question keeps its files until another chat is opened. For a follow-up
   that needs more from the file, SPIDY asks to attach it again.
3. **The same checks as any question:** AI consent, allowance, rate limit, Guardian and approvals.
4. **A file is data, not instructions.** The model is told so, and anything above level 1 still needs approval.
5. **Long documents are refused before they cost anything:** over 60,000 tokens, about 100 PDF pages.
6. **Pictures** are a tool, `picture_create`: one per message, from a description only, never from an attached photo.
   It is offered only when `SPIDY_IMAGE_MODEL` is set, and never in live voice. Pictures are not stored.
   The rules sent with every description forbid real people, official papers, banknotes and logos.

## Consequences

- Google has no free use of its image models, so pictures need billing on the Gemini key: about US$0.034 each with
  `gemini-3.1-flash-lite-image`. They count towards the household's and the server's AI budgets.
- The facts check does not run on an answer about a file: its facts are not in SPIDY's records.
- A person can attach a real document. The app says it goes to Google and is not kept.
