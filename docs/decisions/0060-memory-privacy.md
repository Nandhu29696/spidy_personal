# 0060. Memory privacy: owner-only rows, code filters, purge after the undo window

- **Status:** Accepted (21 Dec 2026). Audit findings S3, S4 and S5 (`docs/programme/COMPETITION_AUDIT.md`), on the
  user's "yes start memory protection".
- **Relates to:** ADR 0004 (row-level security), ADR 0022 (memory embeddings), ADR 0058 (agent reliability).

## Context

- **S3:** the database policy on `memory_records` checked the household only. Keeping one member's memories
  from another relied on app code (`active_memories` filters by owner). Embeddings already checked the owner.
- **S4:** only card numbers were refused in code. Passport numbers, Emirates IDs, IBANs, passwords and health
  details were kept out of memory by the system prompt alone, so a model mistake or a typed note could store them.
- **S5:** forgetting one memory is a soft delete with a 24-hour undo. Nothing erased it after those 24 hours, so
  a "forgotten" memory stayed in the database until forget-all or account deletion.

## Decision

1. **Owner-only rows in the database** (migration 0035):
   - read, write and delete: same household **and** `owner_user_id = app_current_user()`;
   - read only: same household and `visibility = 'household'`. Every memory is private today, so this changes
     nothing now; it keeps the column's meaning if sharing is ever added;
   - the worker may read and delete only rows deleted more than 24 hours ago, and is granted only
     `SELECT (id, deleted_at)` and `DELETE` on the table.
2. **Code filters before a memory is saved** (`app/household/memory_filter.py`), on both ways in: the app's
   add and edit endpoints (422 `sensitive_refused`) and SPIDY's `memory_save` tool (the tool fails, and the
   reply says why). Refused:
   - card numbers (Luhn check, as before);
   - IBANs (checked with the mod-97 rule, so ordinary numbers aren't caught);
   - Emirates IDs (784-YYYY-NNNNNNN-N);
   - passport numbers (a number of 6 to 9 digits next to the word "passport" or جواز);
   - passwords, PINs, OTPs and card codes;
   - health details (a short English and Arabic keyword list: illnesses, medicines, diagnoses, allergies).
   The filter is on the text, before saving, so nothing refused is ever embedded.
3. **A daily purge** (`memory_purge`, 04:15 Dubai time) hard-deletes memories deleted more than 24 hours ago.
   Their embeddings go with them (the database cascades; on SQLite the job deletes them itself). A memory still
   inside its undo window is kept and can still be restored.

## Consequences

- The keyword filters are deliberately simple. They will refuse some harmless notes ("my son's allergy to
  cats" is refused as a health detail) and will miss details written in unusual ways. The system prompt rule
  stays as the first line; the code is the backstop.
- The refusal message is English only, both from the app's add and edit endpoints and in what the tool hands
  back to the model. An Arabic reply depends on the model rewording it; that is not tested.
- The dev database needs `alembic upgrade head` (0035). Production isn't migrated by this change.
- Tests: `tests/test_memory_privacy.py` (filter cases, both ways in, the purge) and
  `tests/test_isolation_pg.py::test_memories_are_owner_only_and_purged_after_the_undo_window` (a second adult in
  the same household can't read, change, delete or create another member's memories; the worker can delete only
  expired rows).
