"""notification_preferences (blueprint §12.3, §14.10, §18.5; ADR 0027).

- `notification_preferences`: one row per user and channel (`in_app`, `push`,
  `digest`), with optional quiet hours (local Asia/Dubai times, both or
  neither). A missing row means the channel's default.
- RLS (forced): a user's own rows only.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-10 23:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0016'
down_revision: Union[str, None] = '0015'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"


def upgrade() -> None:
    op.create_table(
        'notification_preferences',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.String(length=16), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('quiet_from', sa.Time(), nullable=True),
        sa.Column('quiet_to', sa.Time(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("channel IN ('in_app', 'push', 'digest')", name='ck_notification_preferences__channel'),
        sa.CheckConstraint("(quiet_from IS NULL) = (quiet_to IS NULL)", name='ck_notification_preferences__quiet_pair'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'channel'),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_notification_preferences__own ON notification_preferences "
                   f"USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    op.drop_table('notification_preferences')  # its policy goes with it
