"""roles and memberships (blueprint §10.7, §12.3, §14.3; ADR 0022).

- `roles`: the four §10.7 roles (owner, adult, viewer, platform_admin), with
  ids derived from the code (app/db/models/membership.py). Global; no RLS.
- `memberships`: tenant_id, user_id, role_id, member_id, status (invited,
  active, removed), invited_by. Unique (tenant_id, user_id).
- Backfill: every existing household gets an `active` `owner` membership for
  its `owner_user_id`, linked to its "self" member when there is one. On
  PostgreSQL, FORCE RLS on `family_groups` and `family_members` is lifted only
  inside this transaction to list them (as in 0007 and 0010), then restored.
- RLS on `memberships` (forced): a user reads their own memberships, so the
  API can find their households before one is in scope; reads and writes
  otherwise need the household in scope.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-11 04:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0013'
down_revision: Union[str, None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Must match app/db/models/membership.py (role ids are uuid5 of the code).
_ROLE_NAMESPACE = uuid.UUID("5b1f0c1e-7d43-4c55-9a51-2f6a3c0d0e11")
ROLES = {
    "owner": "The sponsor or main account holder: everything in the household",
    "adult": "An invited adult with an account: their own records, shared lists and calendar",
    "viewer": "A limited account: assigned lists and chores only",
    "platform_admin": "SPIDY operations staff: no household content by default",
}
TENANT = "app_current_tenant()"
USER = "app_current_user()"


def _role_id(code: str) -> uuid.UUID:
    return uuid.uuid5(_ROLE_NAMESPACE, code)


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    roles = op.create_table(
        'roles',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=32), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='uq_roles__code'),
    )
    op.bulk_insert(roles, [{"id": _role_id(c), "code": c, "description": d} for c, d in ROLES.items()])

    memberships = op.create_table(
        'memberships',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('role_id', sa.Uuid(), nullable=False),
        sa.Column('member_id', sa.Uuid(), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('invited_by', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('invited', 'active', 'removed')", name='ck_memberships__status'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id']),
        sa.ForeignKeyConstraint(['member_id'], ['family_members.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['invited_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'user_id', name='uq_memberships__tenant_id_user_id'),
    )
    op.create_index('ix_memberships__user_id', 'memberships', ['user_id'])

    bind = op.get_bind()
    if pg:
        op.execute("ALTER TABLE family_groups NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE family_members NO FORCE ROW LEVEL SECURITY")
    households = bind.execute(sa.text("SELECT id, owner_user_id FROM family_groups")).all()
    selves = {}
    for tenant_id, member_id in bind.execute(sa.text(
            "SELECT tenant_id, id FROM family_members WHERE relationship = 'self' ORDER BY full_name")).all():
        selves.setdefault(str(tenant_id), member_id)
    if households:
        op.bulk_insert(memberships, [
            {"id": uuid.uuid4(), "tenant_id": _uuid(h), "user_id": _uuid(owner), "role_id": _role_id("owner"),
             "member_id": _uuid(selves[str(h)]) if str(h) in selves else None, "status": "active"}
            for h, owner in households
        ])
    if pg:
        op.execute("ALTER TABLE family_members FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE family_groups FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_memberships__read_own ON memberships FOR SELECT USING (user_id = {USER})")
        op.execute(f"CREATE POLICY p_memberships__scope ON memberships USING (tenant_id = {TENANT}) "
                   f"WITH CHECK (tenant_id = {TENANT})")


def _uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def downgrade() -> None:
    op.drop_index('ix_memberships__user_id', table_name='memberships')
    op.drop_table('memberships')  # its policies go with it
    op.drop_table('roles')
