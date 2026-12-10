"""family tables and tenant_id (blueprint §12.5, §12.10; DIS-01; ADR 0019).

Renames the tables the Business edition left behind, and gives every
household key the blueprint's name:

- `companies` -> `family_groups`, `employees` -> `family_members`,
  `employee_documents` -> `documents`;
- `family_members.company_id` -> `tenant_id`, `documents.employee_id` ->
  `member_id`, and `household_id` -> `tenant_id` on tasks, calendar_events,
  shopping_lists, shopping_list_items, expenses, budgets and memory_records;
- `documents` gets its own `tenant_id` (backfilled from the member), so its
  RLS policy is `tenant_id = app_current_tenant()` with no join.

Indexes, constraints and RLS policies are renamed to match. Table and column
renames keep every foreign key and policy expression (PostgreSQL stores them
by object id; SQLite 3.26+ rewrites them). The tables stay in the default
schema: the `core`/`ai`/`personal` schema move is a later revision.

The backfill reads across households, so on PostgreSQL forced RLS is lifted on
`documents` and `family_members` inside this transaction only, as in 0007.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10 23:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = [("companies", "family_groups"), ("employees", "family_members"), ("employee_documents", "documents")]
HOUSEHOLD = ["tasks", "calendar_events", "shopping_lists", "shopping_list_items", "expenses", "budgets", "memory_records"]
# (table after the rename, old column, new column)
COLUMNS = [("family_members", "company_id", "tenant_id"), ("documents", "employee_id", "member_id")] + [
    (t, "household_id", "tenant_id") for t in HOUSEHOLD]
# (old index, new index, table after the rename, column after the rename)
INDEXES = [
    ("ix_companies_owner_user_id", "ix_family_groups_owner_user_id", "family_groups", "owner_user_id"),
    ("ix_employees_company_id", "ix_family_members_tenant_id", "family_members", "tenant_id"),
    ("ix_employee_documents_employee_id", "ix_documents_member_id", "documents", "member_id"),
    ("ix_employee_documents_number_hmac", "ix_documents_number_hmac", "documents", "number_hmac"),
] + [(f"ix_{t}_household_id", f"ix_{t}_tenant_id", t, "tenant_id") for t in HOUSEHOLD]
TENANT_DOC_SCOPE = "tenant_id = app_current_tenant()"  # function from 0004
OLD_DOC_SCOPE = "EXISTS (SELECT 1 FROM employees e WHERE e.id = employee_id)"
DOC_FK = "documents_tenant_id_fkey"


def _is_pg() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _new_name(table: str, name: str) -> str:
    """A constraint name after the rename, for a table under its new name."""
    for old, new in TABLES:
        if name.startswith(old + "_"):
            name = new + name[len(old):]
    key = {"family_members": ("company_id", "tenant_id"), "documents": ("employee_id", "member_id")}.get(
        table, ("household_id", "tenant_id"))
    return name.replace(key[0], key[1])


def _old_name(table: str, name: str) -> str:
    for old, new in TABLES:
        if name.startswith(new + "_"):
            name = old + name[len(new):]
    key = {"family_members": ("tenant_id", "company_id"), "documents": ("member_id", "employee_id")}.get(
        table, ("tenant_id", "household_id"))
    return name.replace(key[0], key[1])


def _rename_constraints(rename) -> None:
    """PostgreSQL only: rename the primary keys, foreign keys and unique constraints whose names carry an old name."""
    tables = [new for _, new in TABLES] + HOUSEHOLD
    rows = op.get_bind().execute(sa.text(
        "SELECT t.relname, c.conname FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
        "JOIN pg_namespace n ON n.oid = t.relnamespace "
        "WHERE n.nspname = current_schema() AND t.relname = ANY(:tables)"), {"tables": tables}).all()
    for table, name in rows:
        target = rename(table, name)
        if target != name:
            op.execute(f'ALTER TABLE {table} RENAME CONSTRAINT "{name}" TO "{target}"')


def _rename_indexes(pairs) -> None:
    for old, new, table, column in pairs:
        if _is_pg():
            op.execute(f'ALTER INDEX "{old}" RENAME TO "{new}"')
        else:  # SQLite cannot rename an index
            op.drop_index(old, table_name=table)
            op.create_index(new, table, [column], unique=False)


def upgrade() -> None:
    pg = _is_pg()
    for old, new in TABLES:
        op.rename_table(old, new)
    for table, old, new in COLUMNS:
        op.execute(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}")
    _rename_indexes(INDEXES)
    if pg:
        _rename_constraints(_new_name)
        for old, new in TABLES:
            op.execute(f"ALTER POLICY p_{old}__scope ON {new} RENAME TO p_{new}__scope")

    # documents.tenant_id, from each document's member.
    op.add_column("documents", sa.Column("tenant_id", sa.Uuid(), nullable=True))
    if pg:
        op.execute("ALTER TABLE documents NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE family_members NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE documents SET tenant_id = "
                "(SELECT m.tenant_id FROM family_members m WHERE m.id = documents.member_id)")
    if pg:
        op.execute("ALTER TABLE family_members FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")
    with op.batch_alter_table("documents") as batch:
        batch.alter_column("tenant_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(DOC_FK, "family_groups", ["tenant_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_documents_tenant_id", "documents", ["tenant_id"], unique=False)
    if pg:
        op.execute("DROP POLICY p_documents__scope ON documents")
        op.execute(f"CREATE POLICY p_documents__scope ON documents USING ({TENANT_DOC_SCOPE}) "
                   f"WITH CHECK ({TENANT_DOC_SCOPE})")


def downgrade() -> None:
    pg = _is_pg()
    if pg:
        op.execute("DROP POLICY p_documents__scope ON documents")
    op.drop_index("ix_documents_tenant_id", table_name="documents")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(DOC_FK, type_="foreignkey")
        batch.drop_column("tenant_id")
    if pg:
        for old, new in TABLES:
            if old != "employee_documents":
                op.execute(f"ALTER POLICY p_{new}__scope ON {new} RENAME TO p_{old}__scope")
        _rename_constraints(_old_name)
    _rename_indexes([(new, old, table, column) for old, new, table, column in INDEXES])
    for table, old, new in COLUMNS:
        op.execute(f"ALTER TABLE {table} RENAME COLUMN {new} TO {old}")
    for old, new in TABLES:
        op.rename_table(new, old)
    if pg:
        op.execute(f"CREATE POLICY p_employee_documents__scope ON employee_documents USING ({OLD_DOC_SCOPE}) "
                   f"WITH CHECK ({OLD_DOC_SCOPE})")
