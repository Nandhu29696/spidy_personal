"""Tables move into the core, ai and personal schemas (blueprint §12.3 to §12.5, §12.10; ADR 0031).

PostgreSQL only; on SQLite this revision does nothing (SQLite has no schemas).

- `CREATE SCHEMA core, ai, personal`, then `ALTER TABLE ... SET SCHEMA` for
  every table. A table keeps its rows, indexes, constraints, sequences, RLS
  policies, triggers and grants when it changes schema; foreign keys follow it.
- USAGE on the three schemas is granted to PUBLIC, which is what every role
  already had on `public`. It lets a role look a table up, nothing more: table
  grants and RLS still decide what it may read or write.
- The database's `search_path` becomes `public, core, ai, personal`, so the
  unqualified names in the ORM, the SQL functions and the policies keep
  working. It applies to new sessions; this session sets it too, so that
  revisions after this one, run in the same `alembic upgrade`, see it. A role
  that does not own the database cannot change it: the path is then set for
  the migrating role only, with a notice.
- The SQL functions (`app_current_user()` and the others) stay in `public`.

The table list is frozen here on purpose: `app/db/schemas.py` can grow, this
revision must not.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-11 10:30:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0018'
down_revision: Union[str, None] = '0017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA_OF = {
    "core": ("users", "oauth_accounts", "refresh_tokens", "passkeys", "webauthn_challenges", "devices",
             "memberships", "roles", "permissions", "role_permissions", "invitations", "consents",
             "usage_records", "notifications", "notification_preferences", "reminders", "jobs", "schedules",
             "domain_events", "idempotency_keys"),
    "ai": ("agent_events", "conversation_messages", "pending_actions", "memory_records"),
    "personal": ("family_groups", "family_members", "documents", "tasks", "calendar_events", "expenses",
                 "budgets", "shopping_lists", "shopping_list_items"),
}
SEARCH_PATH = "public, core, ai, personal"


def _database_search_path(clause: str) -> None:
    """On the database, so every role gets it; only the database's owner may.

    Otherwise, on the migrating role in this database (any role may set its
    own defaults), with a notice: other roles then need the same setting."""
    op.execute(f"""
        DO $$ BEGIN
            BEGIN
                EXECUTE format('ALTER DATABASE %I {clause}', current_database());
            EXCEPTION WHEN insufficient_privilege THEN
                EXECUTE format('ALTER ROLE CURRENT_USER IN DATABASE %I {clause}', current_database());
                RAISE NOTICE 'search_path set for % only: this role does not own the database. See ADR 0031.',
                    current_user;
            END;
        END $$
    """)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for schema, tables in SCHEMA_OF.items():
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        op.execute(f"GRANT USAGE ON SCHEMA {schema} TO PUBLIC")
        for table in tables:
            op.execute(f"ALTER TABLE public.{table} SET SCHEMA {schema}")
    _database_search_path(f"SET search_path TO {SEARCH_PATH}")
    op.execute(f"SET search_path TO {SEARCH_PATH}")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for schema, tables in SCHEMA_OF.items():
        for table in tables:
            op.execute(f"ALTER TABLE {schema}.{table} SET SCHEMA public")
        op.execute(f"DROP SCHEMA {schema}")  # RESTRICT: refuses if anything else was put there
    _database_search_path("RESET search_path")
    op.execute('SET search_path TO "$user", public')  # the PostgreSQL default
