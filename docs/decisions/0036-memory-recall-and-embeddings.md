# 0036. Memory recall: keyword and vector ranking, stored embeddings

- **Status:** Accepted (Phase 2, 11 Dec 2026). Tracker item W34, the fifth of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. **Partly done:** pgvector and a real embeddings service are not in place (deviation DIS-15 and the "Not done" list below).
- **Phase:** 2. Blueprint references:
  - §5.4: memory embeddings ("Vectors for semantic recall, stored in pgvector in the same database", Azure OpenAI `text-embedding-3-small` in UAE North) and contextual retrieval ("Hybrid search (Postgres full text with `simple` and `arabic` configs, plus pgvector) ... always filtered by `tenant_id`");
  - §7.6: the retrieval pipeline (a query from the message, full-text and pgvector search under RLS, a reciprocal-rank merge, a token budget, retrieved text wrapped as data);
  - §12.4: `ai.memory_embeddings`;
  - §11 (private rows inside a household): memories and their vectors belong to one member, with `user_id = current user` as a second predicate.

## Context

Before this slice, the agent put the user's **20 newest** memories into the prompt, whatever the message said. With more than 20 memories, an older one that answered the question was never seen. The `memory_embeddings` table did not exist.

Two things the blueprint names could not be done here:

- **pgvector.** It is not installed on the local PostgreSQL 17 cluster. Building or installing it means writing into `C:/Program Files/PostgreSQL`, and the build rules allow installs on D: only. Whether Neon has it enabled for this project is unchecked. A pgvector column that no test has run is a risk to the next deploy's migration.
- **Azure OpenAI embeddings.** No Azure resource or key exists for this project, and it is a paid service. The build rules allow no paid services without the user.

## Decision

### 1. Recall ranks memories for each message

`app/agent/recall.py` chooses which memories go into the prompt, and in what order:

1. **Keywords.** The message and each memory are split into words and normalised:
   - case is ignored;
   - Arabic diacritics and tatweel are removed, and letter forms are folded (أ إ آ to ا, ة to ه, ى to ي);
   - common prefixes (و ب ك ف with ال, and لل, ال) and suffixes (ات ون ين ها ه; English -s -es -ed -ing -ies) are stripped;
   - stop words are dropped in both languages.

   Memories are ranked by the IDF-weighted words they share with the message.
2. **Vectors**, when an embeddings provider is on. The message, and every memory without a current vector, are embedded in **one call** (at most 32 memories a turn). Memories are ranked by cosine similarity, from a floor of 0.3 up.
3. **Merge.** The two rankings are combined by reciprocal rank (k = 60). Relevant memories come first. The newest others fill the remaining places, up to **20 memories and 4,000 characters**. A message that matches nothing therefore sees what it saw before.

Recall only runs while memory consent is on. It reads only the user's own memories in this household, at most 500. Recalled memories still go into the prompt as quoted data, never as instructions; the header now says they are "most relevant to this message first".

Each memory put in the prompt gets `last_used_at`. The trace gains a **Memory** step: how many memories were used, how many matched, the keyword and vector match counts, how many memories were embedded, the model, and any embeddings error.

### 2. Vectors are stored per memory and model

- **New table `memory_embeddings`** (migration `0022`), created in schema `ai` on PostgreSQL. Columns: `memory_id`, `tenant_id`, `owner_user_id`, `model`, `dims`, `content_hash` (SHA-256 of the text the vector was made from), `vector` (JSON), `created_at`. It is unique on (`memory_id`, `model`).
- **Model.** Vectors of different models are never compared; recall uses only the current model's.
- **Edits.** An edited memory's hash no longer matches, so its vector is made again before it is used. The row is updated, not added to.
- **Deletes.** Deleting a memory deletes its vectors (`ON DELETE CASCADE`). So do forget-all, deleting the account and deleting the household.
- **RLS (forced):** `tenant_id = app_current_tenant() AND owner_user_id = app_current_user()`. Another adult in the same household cannot read or write the owner's vectors. The worker role has no grant on the table.
- **When vectors are made.** They are made when recall first needs them, inside the user's own turn and RLS scope, so no other process ever reads memory text. Nothing is backfilled.
- **Masking.** Card numbers are masked before any text is sent to an embeddings model.

### 3. The embeddings provider is a setting, off by default

`SPIDY_EMBEDDINGS_PROVIDER` (`app/providers/embeddings.py`):

- `off` (default): keyword recall only.
- `azure`: Azure OpenAI `text-embedding-3-small`, 1536 dimensions, through the REST embeddings call. It needs `SPIDY_AZURE_OPENAI_ENDPOINT` and `SPIDY_AZURE_OPENAI_API_KEY` (with `SPIDY_AZURE_EMBEDDINGS_DEPLOYMENT` and `SPIDY_AZURE_OPENAI_API_VERSION`, default `2024-10-21`). Without the endpoint and key it is off, with a warning, rather than failing turns. **It has only been run against a stand-in HTTP transport, never against Azure.**
- `mock`: a **MOCK** that hashes words into 256 numbers, for tests and local checks. It is not a language model: "car" and "vehicle" share nothing, and two unrelated words can share a bucket. It runs on the server and is never shown to users as real.

### 4. Metering and failures

- **Metering.** Embedding calls are metered by the Model Gateway as kind `embedding`, under the turn's run id. They add cost but are not a second AI action.
- **Price.** `text-embedding-3-small` is priced at USD 0.02 per 1M tokens. This is the OpenAI list price, used as a proxy (blueprint §21.4); the Azure UAE North price is unverified.
- **Unbilled providers.** A provider that runs on the server (the MOCK) is not metered.
- **Failures.** A failed embeddings call is not metered. The turn carries on with keywords, and the Memory step records the error type.

### 5. The app

- **Memory list (More).** Each memory says **Last used {date}** or **Not used yet**. The note under the card says the memories that match the message come first.
- **Chat trace.** The Memory step is worded on the device, in English and Arabic with Arabic plural forms: "Used 20 saved memories (1 matching this message)".
- **Chat list dates.** The conversation routes now give times in UAE time, as the household routes do, so the chat list shows the Dubai day. This was found during this slice's web check: a chat from 01:30 in Dubai on 11 Dec was shown as 10 Dec.

## Deviations

**DIS-15. Vectors as JSON, ranked in code, not pgvector.** Keyword ranking also runs in code, not PostgreSQL full-text search.

- **Why:**
  - pgvector cannot be installed where this is tested (section Context);
  - one code path behaves the same on SQLite and PostgreSQL and is covered by both test suites;
  - each user's memories are capped at 500 per turn, which a cosine loop in code handles in milliseconds.
- **Revisit** when pgvector is available locally and confirmed on Neon, or when a user can hold more than 500 memories. Then:
  - add a `vector(1536)` column with an HNSW index;
  - add a GIN index for `simple` and `arabic` full-text search;
  - move both rankings into SQL, keeping the same merge.

**Other differences:**

- **The cosine floor of 0.3 is an Assumption.** The W36 evals should tune it against the real model. It was raised from 0.2 during the web check, when the MOCK's word hashing gave an unrelated "Hello there" a score of 0.236.
- **Vectors are made inside the turn, not by the worker.** The blueprint has the worker container run embeddings. Doing it in the turn keeps memory text out of the worker role's reach. The cost is that the first turn after a new memory waits for one embeddings call.
- **The export leaves out vectors.** It holds the memories; vectors are derived from them.

## Not done

- pgvector and full-text indexes (DIS-15).
- **A real embeddings call.** It needs an Azure resource in UAE North and the user's go-ahead for a paid service.
- **Arabic-to-English recall.** Keywords cannot match across languages, and the MOCK cannot either. A real multilingual embeddings model might; this is unmeasured.
- **Retrieval over document fields and saved checklists.** §7.6 also names them; here only memories are recalled.

## Consequences

- An old memory that answers the message now reaches the model; before, only the newest 20 did.
- Turning on embeddings later is a setting, not a code change. Vectors are made as they are needed.
- Tests:
  - SQLite: 245 passed, 19 skipped. `tests/test_memory_recall.py` has 11 tests.
  - PostgreSQL: 19 passed. The new test is `test_memory_embeddings_under_rls`.
  - Web check: 10/10.
