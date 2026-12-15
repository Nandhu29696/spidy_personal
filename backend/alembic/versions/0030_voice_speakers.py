"""Personal voice: a consenting speaker's voice, trained from the app (ADR 0052).

- `voice_speakers`: another person who agreed, in her own recorded words, to SPIDY
  reading the owner's replies in her voice. Her consent recording and takes are kept
  on the team's voice server (voice_engine/), not here.
- `voice_speaker_takes`: metadata of each accepted take sent to that server.
- Created in schema `personal` on PostgreSQL, with forced RLS: the user's own rows,
  `user_id = app_current_user()`, as in 0024 and 0025.
- Downgrade drops the tables. Data on the voice server is not touched.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-14 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0030'
down_revision: Union[str, None] = '0029'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TABLES = ("voice_speakers", "voice_speaker_takes")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.create_table(
        'voice_speakers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('display_name', sa.String(length=80), nullable=False),
        sa.Column('full_name', sa.String(length=120), nullable=False),
        sa.Column('relationship', sa.String(length=40), nullable=False),
        sa.Column('language', sa.String(length=8), nullable=False),
        sa.Column('engine_speaker', sa.String(length=48), nullable=False),
        sa.Column('consent_record_sha256', sa.String(length=64), nullable=False),
        sa.Column('consent_check', sa.String(length=48), nullable=False),
        sa.Column('attested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cross_border_accepted', sa.Boolean(), nullable=False),
        sa.Column('device_id', sa.Uuid(), nullable=True),
        sa.Column('state', sa.String(length=16), nullable=False),
        sa.Column('route', sa.String(length=32), nullable=True),
        sa.Column('engine_voice', sa.String(length=64), nullable=True),
        sa.Column('job_id', sa.String(length=32), nullable=True),
        sa.Column('failure_reason', sa.String(length=500), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("state IN ('collecting', 'training', 'ready', 'failed', 'removed')",
                           name='ck_voice_speakers__state'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('engine_speaker', name='uq_voice_speakers__engine_speaker'),
        schema=table_schema('voice_speakers', dialect),
    )
    op.create_index('ix_voice_speakers__user_id', 'voice_speakers', ['user_id'], unique=False)
    op.create_index('uq_voice_speakers__user_id_active', 'voice_speakers', ['user_id'], unique=True,
                    postgresql_where=sa.text('active'), sqlite_where=sa.text('active = 1'))

    op.create_table(
        'voice_speaker_takes',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('speaker_id', sa.Uuid(), nullable=False),
        sa.Column('script_line_id', sa.String(length=32), nullable=True),
        sa.Column('engine_name', sa.String(length=64), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['speaker_id'], ['voice_speakers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('speaker_id', 'sha256', name='uq_voice_speaker_takes__speaker_id_sha256'),
        schema=table_schema('voice_speaker_takes', dialect),
    )
    op.create_index('ix_voice_speaker_takes__speaker_id', 'voice_speaker_takes', ['speaker_id'], unique=False)

    if dialect != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_{table}__own ON {table} USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    op.drop_index('ix_voice_speaker_takes__speaker_id', table_name='voice_speaker_takes')
    op.drop_table('voice_speaker_takes')
    op.drop_index('uq_voice_speakers__user_id_active', table_name='voice_speakers')
    op.drop_index('ix_voice_speakers__user_id', table_name='voice_speakers')
    op.drop_table('voice_speakers')  # their policies go with them
