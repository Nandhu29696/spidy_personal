# 0014. Row-level security on the identity tables, with an auth flag

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice".
- **Phase:** 1

## Context

ADR 0009 put forced RLS on every household and user-content table. It left out the five identity tables: `users`, `devices`, `refresh_tokens`, `oauth_accounts` and `passkeys`. Some steps read them **before a user is known**:

- sign-up, which checks whether the email exists;
- login, which looks up the email and password hash;
- Google sign-in, which looks up the OAuth link;
- token refresh, which looks up the token hash;
- the device-signature check, which looks up the device's public key.

The blueprint's design (§12.3, §12.7, §13) covers this with a separate login role, `spidy_personal_auth`:

- it uses its own connection pool;
- it has column-level grants on the identity tables, for example only (`id`, `user_id`, `identity_pubkey`, `revoked_at`) on `devices`;
- it has `FOR SELECT TO spidy_personal_auth` policies.

The user stays on Render and Neon (ADR 0010). There is one database role and one connection string. The container runs `alembic upgrade head` at start-up, so a migration that needs a role which does not exist would stop the service from starting.

## Decision

1. **Policies (migration `0008`, PostgreSQL only).** RLS is enabled and forced on all five tables. A user sees and writes only their own rows:
   - `users`: `id = app_current_user()`;
   - the other four: `user_id = app_current_user()`.

   Each policy also allows `app_is_auth()`, which reads the transaction-local setting `app.auth`. Unset means false, so the tables are closed without context.
2. **Who sets the flag.** Only two places set it.
   - **`get_auth_db`** (`app/auth/deps.py`) is the session dependency for `/auth/signup`, `/auth/login`, `/auth/oauth/google` and `/auth/refresh`. It sets the flag and no tenant, so household data stays closed on those routes.
   - **`auth_scope(db)`** (`app/db/tenancy.py`) wraps the one device lookup in `verify_device_signature`. It adds the flag for that query only, then restores the request's previous scope. The request's user and household scope stay in place throughout.
3. **Bearer paths take their scope from the token first.** `get_current_user` and the MCP endpoint set the user scope from the verified token before reading the user row. Before this change they read the row first.
4. **The worker does not touch the identity tables.** Foreign-key checks are not subject to RLS, so household tables still reference `users`.

### Why a flag, not the separate role (yet)

The flag gives the main protection on the current hosting with no new infrastructure. Every route outside sign-in, such as a household route, the agent, MCP or the worker, can no longer read another user's email, password hash, devices or tokens, even through a bug or an injected query.

The flag does not give the column-level restriction, because the sign-in code can still read every column. The planned step to the full design:

- create `spidy_personal_auth` (`LOGIN NOBYPASSRLS`) with the blueprint's column grants;
- point `get_auth_db` and `auth_scope` at a second engine through a new setting, `SPIDY_AUTH_DATABASE_URL`;
- keep the flag as defence in depth.

That needs a second Neon role and connection string, which is the user's decision.

## Consequences

- **The isolation suite** now treats the identity tables as protected. The only table it allows without RLS is `alembic_version`. A new test checks four things:
  - login with a device, refresh, a wrong password and a duplicate sign-up all behave as before under RLS;
  - a user scope sees only its own user, device and token rows;
  - writing a device for another user is refused;
  - the flag alone opens `users`, but not `companies`.
- **One extra statement per signed request.** On PostgreSQL the signature lookup sets the flag and resets it around one query.
- **Future migrations** that read `users` or `devices` must lift FORCE RLS inside their own transaction, as `0005` and `0007` do for `companies`.
