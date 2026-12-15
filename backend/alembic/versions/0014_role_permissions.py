"""permissions and role_permissions; a household sees itself (blueprint §10.7,
§12.3, §12.7; ADR 0023).

- `permissions`: the permission codes the household routes check
  (app/household/access.py), ids derived from the code like `roles`.
- `role_permissions`: what each §10.7 role holds. The owner holds every
  code; adult and viewer hold their §10.7 rows; platform_admin holds none.
  Both tables are global, with no RLS. The data below is a frozen copy: a
  later change to the grants is a new revision, not an edit here.
- PostgreSQL: the `family_groups` policy gains the blueprint's "a household
  sees itself" rule (`id = app_current_tenant()`), so a member who is not the
  owner can read the household row once the API has put that household in
  scope (after its membership and permission check). Writes stay with the
  owner (`WITH CHECK owner_user_id = app_current_user()`).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-11 06:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0014'
down_revision: Union[str, None] = '0013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NAMESPACE = uuid.UUID("5b1f0c1e-7d43-4c55-9a51-2f6a3c0d0e11")  # as app/db/models/membership.py
PERMISSIONS = {
    "household.all_records": "Read and change every record in the household, whoever created it",
    "members.read": "See the family members and their details",
    "members.manage": "Add and change family members",
    "documents.read_all": "See every member's documents",
    "documents.read_own": "See the documents of the member this account is",
    "documents.manage": "Change and delete documents",
    "tasks.read": "See shared tasks and one's own",
    "tasks.write": "Add tasks; change and delete one's own",
    "tasks.assigned": "See and tick the chores assigned to the member this account is",
    "shopping.read": "See shared shopping lists and one's own",
    "shopping.write": "Add lists and items, and tick items, on lists one can see",
    "shopping.tick": "Tick items on lists one can see",
    "calendar.read": "See the shared calendar and one's own events",
    "calendar.write": "Add events; delete one's own",
    "finance.read": "See shared spending and one's own",
    "finance.write": "Record spending and set one's own budgets; delete one's own",
    "memory.own": "Keep and manage one's own memories",
    "notifications.read": "Read one's own notifications",
    "actions.approve": "Approve L3 actions on household records, and every L4 action",
    "household.export": "Export the household's data",
    "household.invite": "Invite another account into the household",
    "roles.manage": "Change members' roles",
}
GRANTS = {
    "owner": sorted(PERMISSIONS),
    "adult": ["calendar.read", "calendar.write", "documents.read_own", "finance.read", "finance.write", "memory.own",
              "notifications.read", "shopping.read", "shopping.write", "tasks.read", "tasks.write"],
    "viewer": ["notifications.read", "shopping.read", "shopping.tick", "tasks.assigned"],
    "platform_admin": [],
}
USER = "app_current_user()"
TENANT = "app_current_tenant()"
OLD_POLICY = f"USING (owner_user_id = {USER}) WITH CHECK (owner_user_id = {USER})"
NEW_POLICY = f"USING (owner_user_id = {USER} OR id = {TENANT}) WITH CHECK (owner_user_id = {USER})"


def _role_id(code: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, code)


def _permission_id(code: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, "permission:" + code)


def upgrade() -> None:
    permissions = op.create_table(
        'permissions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=64), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='uq_permissions__code'),
    )
    role_permissions = op.create_table(
        'role_permissions',
        sa.Column('role_id', sa.Uuid(), nullable=False),
        sa.Column('permission_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('role_id', 'permission_id'),
    )
    op.bulk_insert(permissions, [{"id": _permission_id(c), "code": c, "description": d} for c, d in PERMISSIONS.items()])
    op.bulk_insert(role_permissions, [{"role_id": _role_id(r), "permission_id": _permission_id(p)}
                                      for r, codes in GRANTS.items() for p in codes])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY p_family_groups__scope ON family_groups")
        op.execute(f"CREATE POLICY p_family_groups__scope ON family_groups {NEW_POLICY}")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY p_family_groups__scope ON family_groups")
        op.execute(f"CREATE POLICY p_family_groups__scope ON family_groups {OLD_POLICY}")
    op.drop_table('role_permissions')
    op.drop_table('permissions')
