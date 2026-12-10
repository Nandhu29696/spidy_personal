"""row-level security on every household and user-content table (blueprint §12.7,
ADR 0009). PostgreSQL only; on SQLite this revision does nothing.

Policies read the transaction-local settings app.user_id and app.tenant_id
(set by app/db/tenancy.py). A missing setting reads as NULL, so RLS fails
closed: no row is visible and no row can be written. RLS is FORCED, so it
also applies to the table owner; only superusers and BYPASSRLS roles skip it.
The app must connect with a NOBYPASSRLS role that is not a superuser.

Not covered yet (later Phase 1 slice): the identity tables users, devices,
refresh_tokens, oauth_accounts and passkeys. Sign-in and the device-signature
check read them before any user context exists; they need the separate
`spidy_personal_auth` role from §12.7.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10 10:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "app_current_tenant()"
USER = "app_current_user()"

# table -> the row's scope; every policy is USING and WITH CHECK the same expression.
POLICIES: dict[str, str] = {
    # Tenant root: a user sees the households they own (membership is ownership today).
    "companies": f"owner_user_id = {USER}",
    # Household tables.
    "employees": f"company_id = {TENANT}",
    "employee_documents": "EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_id)",  # e is itself RLS-filtered
    "tasks": f"household_id = {TENANT}",
    "calendar_events": f"household_id = {TENANT}",
    "shopping_lists": f"household_id = {TENANT}",
    "shopping_list_items": f"household_id = {TENANT}",
    "expenses": f"household_id = {TENANT}",
    "budgets": f"household_id = {TENANT}",
    "memory_records": f"household_id = {TENANT}",
    # User-owned content with no household column yet.
    "reminders": f"user_id = {USER}",
    "pending_actions": f"user_id = {USER}",
    "agent_events": f"user_id = {USER}",
    "conversation_messages": f"user_id = {USER}",
    "consents": f"user_id = {USER}",
}


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE OR REPLACE FUNCTION app_current_tenant() RETURNS uuid LANGUAGE sql STABLE AS
        $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION app_current_user() RETURNS uuid LANGUAGE sql STABLE AS
        $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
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
    op.execute("DROP FUNCTION IF EXISTS app_current_user()")
    op.execute("DROP FUNCTION IF EXISTS app_current_tenant()")
