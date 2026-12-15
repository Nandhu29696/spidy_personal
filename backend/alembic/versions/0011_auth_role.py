"""the separate sign-in role, spidy_personal_auth (blueprint §12.7, §13; ADR 0020).
PostgreSQL only; on SQLite this revision does nothing.

- Creates `spidy_personal_auth` NOLOGIN NOBYPASSRLS, if it is missing and this
  role may create roles. If it may not, the revision says so (NOTICE) and goes
  on: a missing role must never stop the service from starting (ADR 0014).
- `app_grant_auth_role()` grants that role exactly what sign-in uses, and
  nothing on any household table. `devices` is limited to (id, user_id,
  identity_pubkey, revoked_at), as in §12.7. The revision calls it when the
  role exists; an operator who creates the role later calls it once.
- `app_is_auth()` changes: once `spidy_personal_auth` can log in (an operator
  turns it on, with a password, when `SPIDY_AUTH_DATABASE_URL` is deployed),
  the auth flag counts only for that role. The main app role then cannot read
  across users even if the flag is set, because only a role that may alter
  roles can switch it. While the role cannot log in, the flag works as before.

Roles belong to the whole cluster, so the downgrade revokes the grants and
restores the old function but leaves the role itself.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-11 00:30:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0011'
down_revision: Union[str, None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLE = "spidy_personal_auth"
IDENTITY_TABLES = ("users", "oauth_accounts", "refresh_tokens", "passkeys", "webauthn_challenges", "devices")

# Exactly what app/auth and the signature check do as this role.
GRANTS = [
    "GRANT SELECT, INSERT ON users",                                    # sign-up, login, Google sign-in
    "GRANT SELECT, INSERT ON oauth_accounts",                           # Google sign-in links
    "GRANT SELECT, INSERT ON refresh_tokens",                           # issue and look up
    "GRANT UPDATE (revoked_at) ON refresh_tokens",                      # rotation
    "GRANT SELECT ON passkeys",                                         # passkey login
    "GRANT UPDATE (sign_count, last_used_at) ON passkeys",
    "GRANT SELECT, INSERT, DELETE ON webauthn_challenges",              # login challenges; sweep of old ones
    "GRANT UPDATE (used_at) ON webauthn_challenges",                    # single-use claim
    "GRANT SELECT (id, user_id, identity_pubkey, revoked_at) ON devices",  # signature check, login, refresh
]

OLD_IS_AUTH = "SELECT coalesce(current_setting('app.auth', true), '') = 'on'"
NEW_IS_AUTH = f"""SELECT CASE
        WHEN coalesce(current_setting('app.auth', true), '') <> 'on' THEN false
        WHEN NOT app_auth_role_in_use() THEN true
        ELSE pg_has_role(current_user, '{ROLE}', 'MEMBER')
    END"""


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                BEGIN
                    CREATE ROLE {ROLE} NOLOGIN NOBYPASSRLS;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE '{ROLE} was not created: this role may not create roles. See ADR 0020.';
                END;
            END IF;
        END $$
    """)
    grants = "\n".join(f"            {g} TO {ROLE};" for g in GRANTS)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION app_grant_auth_role() RETURNS void LANGUAGE plpgsql AS $fn$
        BEGIN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO {ROLE}', current_schema());
{grants}
        END $fn$
    """)
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') "
               f"THEN PERFORM app_grant_auth_role(); END IF; END $$")
    op.execute(f"""
        CREATE OR REPLACE FUNCTION app_auth_role_in_use() RETURNS boolean LANGUAGE sql STABLE AS
        $$ SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}' AND rolcanlogin) $$
    """)
    op.execute(f"CREATE OR REPLACE FUNCTION app_is_auth() RETURNS boolean LANGUAGE sql STABLE AS $$ {NEW_IS_AUTH} $$")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"CREATE OR REPLACE FUNCTION app_is_auth() RETURNS boolean LANGUAGE sql STABLE AS $$ {OLD_IS_AUTH} $$")
    op.execute("DROP FUNCTION IF EXISTS app_auth_role_in_use()")
    tables = ", ".join(IDENTITY_TABLES)
    op.execute(f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                REVOKE ALL ON {tables} FROM {ROLE};
                EXECUTE format('REVOKE USAGE ON SCHEMA %I FROM {ROLE}', current_schema());
            END IF;
        END $$
    """)
    op.execute("DROP FUNCTION IF EXISTS app_grant_auth_role()")
