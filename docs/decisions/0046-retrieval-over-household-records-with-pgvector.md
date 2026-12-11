# 0046. Retrieval over household records, pgvector where the database has it, and Gemini embeddings

- **Status:** Accepted (11 Dec 2026). The user's request of 11 Dec 2026 ("RAG, vector database"); tracker W34 (memory embeddings with pgvector) and W77 (RAG over documents, tasks, events and memories with pgvector).
- **Phase:** 1 and 2. Blueprint references: §5.4 (memory), §7.6 (retrieval pipeline), §12.4 (`ai` tables), DIS-15.

## Context

- Memory recall (ADR 0036) ranks consented memories by keywords and by vectors, merges the two rankings, and puts the best ones in the prompt.
  - Vectors are stored as JSON and compared in code, because no test database had pgvector (DIS-15).
  - The household's own records (tasks, events, documents) reach the model only when it calls a tool.
- Since ADR 0045 the local database is Supabase PostgreSQL, which offers the `vector` extension (0.8.2). Neon offers it too. The test cluster and CI's PostgreSQL do not, and installing it locally was not allowed (the download was refused).
- The only real embeddings provider was Azure OpenAI, which this project has no account for. The user has a Gemini key.

## Decision

1. **Retrieval over household records** (`app/agent/rag.py`).
   - On each agent turn, the reader's visible tasks, calendar events and documents are ranked against the message: keywords (the same normalisation and weighting as memory recall) and vectors when an embeddings provider is on, merged by reciprocal rank.
   - Up to 8 matching records, within 2,000 characters, go into the system prompt as quoted data, after the memories.
   - A message that matches nothing adds nothing.
   - The trace gets a Memory step, kind `retrieved`, worded on the device in English and Arabic.
   - The grounding check counts these records as sources.
2. **Who may see what.** Records are read with the lists' own rules (`visible_tasks`, `visible_events`, `document_members`, ADR 0023). A member never gets another member's private task.
3. **What text is used.**
   - A task: its title, notes, due time, amount, person and status.
   - An event: its title, time, place and people.
   - A document: its holder, kind and dates, never its number or last digits.
   - Card numbers are masked. The text itself is not stored.
4. **`ai.item_embeddings`** (migration 0026) holds one vector per record and model, with the SHA-256 of its text.
   - An edited record is embedded again before use, at most 32 a turn.
   - RLS forced, scoped to the household. Which records count is decided when retrieving.
   - No route returns these rows.
5. **pgvector where available** (migration 0026, PostgreSQL only).
   - If the server offers `vector`, the migration creates it (in schema `extensions` when that exists, as on Supabase) and adds an `embedding` column to `memory_embeddings` and `item_embeddings`.
   - A trigger fills that column from the JSON `vector`. It is a `SECURITY DEFINER` function with a fixed `search_path`. The application keeps writing JSON everywhere, and existing rows are filled.
   - Where the column exists, memory recall and record retrieval rank by cosine distance in SQL (`app/agent/vectors.py`). Only vectors made from the current text are ranked.
   - Elsewhere they rank in code, as before.
   - If creating the extension is refused, the migration goes on without it.
   - No ANN index: vectors of different sizes share the column, and one household's rows are few enough for an exact scan. An HNSW index on a fixed size is the step when one model is settled and rows grow.
   - Alembic's model comparison ignores the `embedding` column.
   - `scripts/supabase_roles.py` grants `spidy_app` use of the extension's schema, and checks it.
6. **Gemini embeddings** (`SPIDY_EMBEDDINGS_PROVIDER=gemini`).
   - Model `gemini-embedding-001`, 768 numbers, normalised, using `GEMINI_API_KEY`.
   - Off by default. Without a key it is off, with a warning.
   - Metered as kind `embedding` under the turn's action. The response has no token counts, so tokens are estimated at four characters each and marked as an estimate.
   - The price ($0.15 per million input tokens) is an Assumption, to check on the day.
   - Household text then leaves for Google, as chat already does.
7. **A failed vector step** (a provider error, or a refused SQL query) runs in a savepoint, is noted in the trace, and leaves keywords alone.

## Consequences

- **What it gives.** Questions about the household's own records ("when is the DEWA bill due?") reach the model with the matching record in front of it, before any tool call. With the Gemini provider on, a question finds records by meaning, not only shared words.
- **Tests.**
  - `tests/test_rag.py`: retrieval, visibility, document numbers, the vector path in code, a failed call, and the Gemini client against a stand-in.
  - The PostgreSQL isolation suite covers `item_embeddings`.
  - pgvector itself is checked on the user's Supabase project with synthetic data, not in the test suite: the test databases have no pgvector.
- **DIS-15** narrows: pgvector is used where it exists, without an ANN index. PostgreSQL full-text search is still not used; keywords are ranked in code.
- **Not run live:** the Gemini embeddings call. Turning it on is the user's choice (`SPIDY_EMBEDDINGS_PROVIDER=gemini`).
