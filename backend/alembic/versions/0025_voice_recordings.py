"""Personal voice, V2: recordings and their quality reports (ADR 0042; docs/voice/VOICE_AI_DATABASE_DESIGN.md).

- `voice_recordings`: one take of a script line for a profile. The audio is an
  encrypted object in the voice store; the row keeps its key until the take
  is deleted, and then only the metadata (`object_key` cleared).
- `voice_quality_reports`: the analyser's report on a take, one per take.
- Created in schema `personal` on PostgreSQL, with forced RLS: the user's own
  rows, `user_id = app_current_user()`, as in 0024.
- Downgrade drops the tables. Objects in the voice store are not touched.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-11 23:40:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0025'
down_revision: Union[str, None] = '0024'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TABLES = ("voice_recordings", "voice_quality_reports")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.create_table(
        'voice_recordings',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('profile_id', sa.Uuid(), nullable=False),
        sa.Column('script_line_id', sa.String(length=32), nullable=True),
        sa.Column('object_key', sa.String(length=200), nullable=True),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('mime', sa.String(length=40), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('used_for_training', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('analysing', 'accepted', 'rejected', 'deleted')",
                           name='ck_voice_recordings__status'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['profile_id'], ['voice_profiles.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('profile_id', 'sha256', name='uq_voice_recordings__profile_id_sha256'),
        schema=table_schema('voice_recordings', dialect),
    )
    op.create_index('ix_voice_recordings__profile_id', 'voice_recordings', ['profile_id'], unique=False)

    op.create_table(
        'voice_quality_reports',
        sa.Column('recording_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('sample_rate', sa.Integer(), nullable=False),
        sa.Column('channels', sa.SmallInteger(), nullable=False),
        sa.Column('rms_dbfs', sa.Float(), nullable=False),
        sa.Column('peak_dbfs', sa.Float(), nullable=False),
        sa.Column('clipped_ratio', sa.Float(), nullable=False),
        sa.Column('snr_db', sa.Float(), nullable=False),
        sa.Column('speech_ratio', sa.Float(), nullable=False),
        sa.Column('single_speaker', sa.Boolean(), nullable=True),
        sa.Column('verdict', sa.String(length=16), nullable=False),
        sa.Column('reasons', sa.String(length=200), nullable=False),
        sa.Column('analyser_version', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("verdict IN ('accepted', 'rejected')", name='ck_voice_quality_reports__verdict'),
        sa.ForeignKeyConstraint(['recording_id'], ['voice_recordings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('recording_id'),
        schema=table_schema('voice_quality_reports', dialect),
    )

    if dialect != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_{table}__own ON {table} USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    op.drop_table('voice_quality_reports')
    op.drop_index('ix_voice_recordings__profile_id', table_name='voice_recordings')
    op.drop_table('voice_recordings')  # their policies go with them
