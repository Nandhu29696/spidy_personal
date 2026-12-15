# 0020. A separate sign-in role, `spidy_personal_auth`

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice". The next open Phase 1 item was the separate sign-in role, which ADR 0014 left for later.
- **Phase:** 1 (§12.7, §13; blueprint line 2838: "`spidy_personal_auth` role — Login, refresh and device-signature lookups before a tenant is known — Separate pool — Column-level grants on identity tables")

## Context

Since ADR 0014 the identity tables (`users`, `devices`, `refresh_tokens`, `oauth_accounts`, `passkeys`) have forced RLS: a user sees only their own rows. Some paths run before any user is known: sign-up, login, Google sign-in, refresh, passkey login, and the device-signature check. Those paths set a transaction-local `app.auth` flag, which opens the identity tables across users.

That flag is set by the main application role. The main role also reads and writes every household table. So a bug or an injection that sets `app.auth` on the main role would open every account's identity rows to the role that holds everything else.

The blueprint wants something else. Sign-in uses its own login role and pool. That role has column grants on the identity tables only, and the device lookup is limited to `(id, user_id, identity_pubkey, revoked_at)`.

## Decision

1. **A second, optional connection.**
   - `SPIDY_AUTH_DATABASE_URL` gives sign-in its own engine (`AuthSessionLocal`, a pool of 2 plus 3 overflow).
   - **Unset:** nothing changes, and sign-in uses the main session with the flag, as in ADR 0014. Local runs, SQLite and the tests work this way.
   - **Set:** these paths open a session on that URL and set the flag there:
     - `get_auth_db` (sign-up, login, Google sign-in, refresh, and passkey login options and verify);
     - `identity_lookup` (the device-signature check and the passkey duplicate check).
2. **Device lookups read four columns.**
   - `app/auth/device_key.py` returns a `DeviceKey` holding `id`, `user_id`, `identity_pubkey` and `revoked_at`, through a column-limited SELECT.
   - The signature check, token issue, refresh rotation and passkey login use it instead of loading the whole `Device` row.
3. **Migration `0011`.**
   - **The role:** creates `spidy_personal_auth NOLOGIN NOBYPASSRLS`. If the migrating role lacks CREATEROLE, the migration raises a NOTICE and carries on. Sign-in then stays on the flag path until an operator creates the role.
   - **The grants:** `app_grant_auth_role()` grants only what sign-in uses:

     | Table | Grant |
     |---|---|
     | `users`, `oauth_accounts` | SELECT, INSERT |
     | `refresh_tokens` | SELECT, INSERT, and UPDATE of `revoked_at` |
     | `passkeys` | SELECT, and UPDATE of `sign_count` and `last_used_at` |
     | `webauthn_challenges` | SELECT, INSERT, DELETE, and UPDATE of `used_at` |
     | `devices` | SELECT of `id`, `user_id`, `identity_pubkey` and `revoked_at` only |

     It also grants USAGE on the schema. It grants nothing on any household, document or AI table. The migration calls it when the role exists, and an operator can call it again later.
   - **The flag check:** `app_is_auth()` now asks `app_auth_role_in_use()`, which is true when the role can log in.
     - **The role can log in:** the flag opens the identity tables only for members of `spidy_personal_auth`. Setting `app.auth` on the main role then opens nothing.
     - **The role cannot log in:** the flag works as in ADR 0014, so turning the role on and off needs no redeploy of the policies.
   - **The downgrade:** restores the old `app_is_auth()`, revokes the grants and drops the two functions. It keeps the role, because roles belong to the whole cluster and other databases may use it.
4. **This differs from the blueprint in one way.** The blueprint gives the role its own policy (`p_devices__auth_lookup ... TO spidy_personal_auth USING (true)`). Here the role still has to set the flag, and the existing flag policies apply. The effect is the same; the difference is one more condition:
   - the auth role without the flag sees no users;
   - the main role with the flag sees no users once the role is in use.

## Turning it on (Render and Neon, operator steps)

The demo on Render keeps the flag path until these steps are done. Run them as the database owner on Neon:

1. If the migration reported the NOTICE (no CREATEROLE), create the role and grant to it:
   `CREATE ROLE spidy_personal_auth NOLOGIN NOBYPASSRLS; SELECT app_grant_auth_role();`
   Whether Neon's owner role has CREATEROLE is **not verified**. Neon may need the role created in its console instead, then `SELECT app_grant_auth_role();`.
2. `ALTER ROLE spidy_personal_auth LOGIN PASSWORD '<new secret>';`
3. In Render, set `SPIDY_AUTH_DATABASE_URL` to a connection string for `spidy_personal_auth`, then redeploy.

Between steps 2 and 3, sign-in fails: the role can log in, so the main role's flag no longer opens anything, but the service does not use the role yet. Do the two steps together, or set the variable first and then run step 2. To turn it off, run `ALTER ROLE spidy_personal_auth NOLOGIN;` and remove the variable.

## Consequences

- With the role on, sign-in runs as a role that cannot read a single household row, document or AI record, and cannot read a device's name, platform or anything but its key.
- The main role keeps the flag code paths for local runs and tests. Once the role is on, those paths open nothing on PostgreSQL.
- A second pool adds up to 5 connections. Neon's connection limit for this project has not been checked.
- **Still open:**
  - the separate worker role (§12.7);
  - moving the identity tables into the `core` schema (§12.10);
  - turning the role on in the Render demo, which is the operator steps above.

## Verification (10 Dec 2026, local PostgreSQL 17, synthetic data)

- **`tests/test_isolation_pg.py::test_separate_sign_in_role`.** The test makes the role able to log in, then checks four things:
  - **The main role's flag stops working:** it sees 0 users and 0 devices, and login without the auth pool is refused with 401.
  - **Every sign-in path works through the auth pool:**
    - sign-up and login;
    - device registration;
    - a signed request (the demo seed);
    - a wrong password (401);
    - a device owned by another account (401);
    - passkey login options;
    - login with a device, then refresh rotation.
  - **The auth role reads the four device-key columns across users.** It is refused ("permission denied") on:
    - `devices.name`;
    - `family_groups`, `documents` and `agent_events`;
    - UPDATE of `users`;
    - DELETE from `refresh_tokens`.
  - **The auth role without the flag sees no users.** Afterwards the test turns the role off again and checks that the flag path works.
- **Migrations, as `spidy_owner`, a non-superuser without CREATEROLE:**
  - **Role absent:** base to head ran with the NOTICE, and `alembic check` is clean. The flag path still works.
  - **Operator path:** the admin then created the role and the owner ran `SELECT app_grant_auth_role()`. That gave exactly the grants in the table above.
  - **Downgrade to 0010:** removes every grant and both functions, and keeps the role.
  - **Re-upgrade:** with the role present, the upgrade grants again, and `alembic check` is clean.
  - **SQLite:** the revision is a no-op both ways.
