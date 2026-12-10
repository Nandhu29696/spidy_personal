"""row-level security on the identity tables (blueprint §12.7; ADR 0014).
PostgreSQL only; on SQLite this revision does nothing.

users, devices, refresh_tokens, oauth_accounts and passkeys show a user only
their own rows (`app.user_id`). The steps that run before a user is known
(sign-up, login, Google sign-in, refresh, the device-signature lookup) set
the transaction-local flag `app.auth`, read by `app_is_auth()`; unset means
false, so the policies fail closed. Only `app/auth` and the signature check
set it.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-10 21:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AUTH = "app_is_auth()"
USER = "app_current_user()"
POLICIES = {
    "users": f"id = {USER} OR {AUTH}",
    "devices": f"user_id = {USER} OR {AUTH}",
    "refresh_tokens": f"user_id = {USER} OR {AUTH}",
    "oauth_accounts": f"user_id = {USER} OR {AUTH}",
    "passkeys": f"user_id = {USER} OR {AUTH}",
}


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE OR REPLACE FUNCTION app_is_auth() RETURNS boolean LANGUAGE sql STABLE AS
        $$ SELECT coalesce(current_setting('app.auth', true), '') = 'on' $$
    """)
    for table, scope in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_{table}__scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in reversed(list(POLICIES)):
        op.execute(f"DROP POLICY IF EXISTS p_{table}__scope ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS app_is_auth()")
