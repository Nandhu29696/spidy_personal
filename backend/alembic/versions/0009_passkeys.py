"""passkeys: WebAuthn ceremonies (blueprint §12.3, §14.10; ADR 0016).

Adds `name`, `transports` and `last_used_at` to passkeys, and the
webauthn_challenges table, which holds each single-use challenge between the
options call and the verify call. On PostgreSQL the new table is under forced
RLS with the identity-table rule (ADR 0014): your own rows, or the auth flag
for login, which runs before a user is known.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10 23:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCOPE = "user_id = app_current_user() OR app_is_auth()"  # functions from 0004 and 0008


def upgrade() -> None:
    with op.batch_alter_table('passkeys') as batch_op:
        batch_op.add_column(sa.Column('name', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('transports', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        'webauthn_challenges',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('purpose', sa.String(length=16), nullable=False),
        sa.Column('challenge', sa.LargeBinary(), nullable=False),
        sa.Column('action_id', sa.Uuid(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('webauthn_challenges') as batch_op:
        batch_op.create_index(batch_op.f('ix_webauthn_challenges_expires_at'), ['expires_at'], unique=False)

    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE webauthn_challenges ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE webauthn_challenges FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_webauthn_challenges__scope ON webauthn_challenges USING ({SCOPE}) WITH CHECK ({SCOPE})")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS p_webauthn_challenges__scope ON webauthn_challenges")
    with op.batch_alter_table('webauthn_challenges') as batch_op:
        batch_op.drop_index(batch_op.f('ix_webauthn_challenges_expires_at'))
    op.drop_table('webauthn_challenges')
    with op.batch_alter_table('passkeys') as batch_op:
        batch_op.drop_column('last_used_at')
        batch_op.drop_column('transports')
        batch_op.drop_column('name')
