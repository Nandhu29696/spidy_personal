"""invitations (blueprint §5.13.1 PM-13, §14.10; ADR 0024).

- `invitations`: an owner-approved offer of an `adult` or `viewer` membership
  in one household, optionally linked to a person record; status pending,
  accepted or revoked; expires_at (7 days). No token column: the link is an
  HMAC of the ids, checked by the API (app/household/invites.py).
- RLS (forced): reads and writes need the household in scope. The API puts
  a household in scope for a non-member only after the link's HMAC checks out.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-11 08:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0015'
down_revision: Union[str, None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "app_current_tenant()"


def upgrade() -> None:
    op.create_table(
        'invitations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('role_id', sa.Uuid(), nullable=False),
        sa.Column('member_id', sa.Uuid(), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('invited_by', sa.Uuid(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('accepted_by', sa.Uuid(), nullable=True),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name='ck_invitations__status'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id']),
        sa.ForeignKeyConstraint(['member_id'], ['family_members.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['invited_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['accepted_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_invitations__tenant_id', 'invitations', ['tenant_id'])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE invitations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE invitations FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_invitations__scope ON invitations USING (tenant_id = {TENANT}) "
                   f"WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.drop_index('ix_invitations__tenant_id', table_name='invitations')
    op.drop_table('invitations')  # its policy goes with it
