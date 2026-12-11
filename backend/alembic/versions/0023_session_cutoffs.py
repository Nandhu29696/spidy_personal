"""Session cut-offs: sign-out ends access tokens and live streams (ADR 0038).

- `users.sessions_revoked_at`: set by "sign out everywhere"
  (`POST /auth/logout-all`) and when the account is closed. Every access token
  of the account issued before it is refused.
- `devices.signed_out_at`: set by signing out on one device
  (`POST /auth/logout`). That device's access tokens issued before it are
  refused; the device stays registered, so signing in again works.

No RLS change: both tables keep their policies (migration 0008), and a user
reads only their own rows.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-11 23:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0023'
down_revision: Union[str, None] = '0022'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('sessions_revoked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('devices', sa.Column('signed_out_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('devices') as batch:
        batch.drop_column('signed_out_at')
    with op.batch_alter_table('users') as batch:
        batch.drop_column('sessions_revoked_at')
