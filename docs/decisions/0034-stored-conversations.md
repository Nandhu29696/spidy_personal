# 0034. Stored conversations: chat threads, per-thread memory, list, open and delete

- **Status:** Accepted (Phase 2, 11 Dec 2026). This completes tracker item W33, the third of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`.
- **Phase:** 2. Blueprint references:
  - §12.4: `ai.conversations` (tenant, user, agent, channel, title, last message, deleted) and `ai.messages`;
  - §12.10: "`conversation_messages` → `ai.messages` (+ `ai.conversations`): one conversation per user created; add `tenant_id`, `conversation_id`";
  - §14.10: `GET /households/{hid}/conversations`, `GET .../{id}/messages`, `DELETE .../{id}`, at L0 (read) and L1 (delete);
  - §19.9: the Chat screen, with the list and the thread side by side when wide and behind a back button when compact.

## Context

Before this slice, the agent kept one running list of turns per account (`conversation_messages`). It used the last 10 turns as short-term memory. There was no way to start a fresh chat, see earlier ones or delete them. The Chat screen showed only the turns of the current session; a reload emptied it.

## Decision

### 1. A conversation is one thread, private to its account

- **New table `conversations`**, created in schema `ai` on PostgreSQL. Columns: `id`, `tenant_id` (the household it was held in; none for an account without one), `user_id`, `channel` (`app`), `title`, `created_at`, `last_message_at`. It has an index on (`user_id`, `last_message_at`).
- **`conversation_messages.conversation_id`** links each turn to its thread. Deleting a thread deletes its turns (`ON DELETE CASCADE`). So do deleting the account or the household.
- **RLS (forced):** `user_id = app_current_user()`, as for the turns. Another account in the same household cannot see a chat, even the owner's.
- **The title** is the first message on one line, card numbers masked as in the turns, cut at 60 characters.

### 2. The agent remembers the thread it is in

- `POST /agent/message` (and its household alias) takes `conversation_id` or `new_conversation: true`. The response returns `conversation_id`.
- A named thread must be the caller's own: otherwise 404 `conversation_not_found`.
- Naming neither continues the latest thread in the account's household, or starts one. So older clients and voice turns from Home keep one running thread, as before.
- The short-term memory is now the last 10 turns **of the same thread**. A new chat starts with none. Memories saved with `memory_save` are not affected: they are household records (ADR 0025) and still go into every chat when the user has consented.

### 3. Routes

| Route | What it does |
|---|---|
| `GET /me/conversations` | The caller's own threads, newest first, with the number of turns (up to 50). |
| `GET /me/conversations/{id}/messages` | One thread's turns, oldest first (up to the last 200). |
| `DELETE /me/conversations/{id}` | Deletes the thread and its turns. Device-signed, like every other write. 204. |
| `GET /households/{hid}/conversations`, `GET .../{id}/messages`, `DELETE .../{id}` | §14.10: the same, limited to that household. They need `household.all_records`, as the agent alias does, because chat is the owner's (ADR 0033). |

The `/me` routes serve an account that owns no household yet. The app uses the household routes when a household is open.

### 4. Migration 0021 and the backfill

- It creates `conversations` and adds `conversation_id` to the turns.
- **Backfill:** each account with stored turns gets one conversation that holds all of them (§12.10). It is placed in the first household the account owns, and titled from its first message.
- The migration runs as the table owner, which forced RLS also binds. So it lifts FORCE on `conversation_messages` and `family_groups` while the backfill reads them, then sets it again, as 0019 does for `schedules`.
- Downgrade drops the table and the link. The turns stay, as one running list per account, as before 0021.

### 5. The app

- **Chat** has a **Your chats** list: each thread's title, number of messages and last date, with **New chat** and a delete control.
  - When wide, the list sits to the left of the thread and the steps.
  - When compact, a **Chats** button opens the list, and the same button (now a back arrow, mirrored in Arabic) returns to the thread. Opening a chat also returns to the thread.
- **On first opening Chat,** the app opens the latest thread and shows its turns, so a reload no longer empties the screen.
- **Delete** asks inline ("Delete this chat and its messages? This cannot be undone. Saved memories and approvals stay."). It then deletes at once.
- **The account export** (PM-16) now includes the account's chats and their turns.

## Deviations and limits

- **Delete has no undo (DIS-14).** §14.10 puts deleting a conversation at L1, and L1 elsewhere means a 24-hour undo. Chats are deleted at once after an inline confirm, and the rows are gone. The reasons:
  - a deleted chat is the user's own data with no effect on anyone else;
  - keeping deleted chat text for a day goes against what the user asked for;
  - there is nothing to restore it into while it is being deleted.

  The confirm says it cannot be undone.
- **Columns left out:**
  - `conversations.agent_id`: there is one agent;
  - `conversations.deleted_at`: deletes are hard;
  - `tenant_id` on the turns: the thread carries it.

  The table keeps its old name `conversation_messages` (§12.10 names it `ai.messages`).
- **What the thread does not store:** approval results and failed requests that never reached the agent. After a reload, the thread shows only the user's and SPIDY's turns.
- **Chats are listed per account.** An adult or viewer in a shared household has no Chat tab (ADR 0033). Their `/me/conversations` lists only their own chats from a household they own.
- **New tables need DML for the app role.** The app role must be able to read and write `conversations`. The test database grants DML to the separate app role after migrating. A deployment that connects as the owning role (Neon) needs nothing.

## Consequences

- **Migration 0021.** Up, down and up, with `alembic check` clean:
  - on PostgreSQL (`spidy_mig`, as the non-superuser owner, with synthetic turns for an account with a household and one without: two threads, each with its turns and the right household; FORCE back on afterwards);
  - on a copy of the dev database (0014 to 0021: its 28 turns became one thread in its household).
- **Tests:**
  - `backend/tests/test_conversations.py`, 6 tests:
    - titles (one line, masked, cut);
    - turns stay in their thread, a new chat starts clean, and a named thread brings its memory back;
    - a thread is only its owner's (404 for another account, by id, by household path and through the agent);
    - an invited adult has no access to the owner's chats;
    - delete removes the thread and its turns only, needs a device signature, and the next turn goes to the thread left;
    - the export holds the chats.
  - `backend/tests/test_isolation_pg.py`:
    - `conversations` is in the RLS-protected and per-user sets;
    - the agent test lists, opens, refuses and deletes threads as the app role under forced RLS;
    - the worker role cannot read the table;
    - the 0018 round trip leaves out the table 0021 drops, and grants again afterwards.
  - `backend/tests/test_schema_names.py` checks that 0021 creates `conversations` in its schema.
  - Web check, 11 Dec 2026, MOCK model that reports how many earlier messages it was given, synthetic data: 11/11. It covered:
    - the list beside the thread when wide;
    - per-chat memory;
    - a new chat;
    - reopening a chat;
    - a reload opening the latest chat;
    - delete with inline confirm;
    - the compact list behind its button;
    - Arabic;
    - no page errors.
- **Also fixed:** the "Who has access" list ordered its rows by creation time only. Rows made in the same instant could swap places, so the owner now always comes first (`backend/app/household/memberships.py`).
