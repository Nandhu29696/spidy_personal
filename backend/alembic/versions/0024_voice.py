"""Personal voice, V1 (ADR 0025, ADR 0041; docs/voice/VOICE_AI_DATABASE_DESIGN.md).

- `voice_consent_records` (append-only by use), `voice_profiles`,
  `voice_settings`, `voice_keys`. Created in schema `personal` on PostgreSQL.
- RLS (forced) on each: the user's own rows, `user_id = app_current_user()`.
  The worker gets nothing: account erasure removes these rows through the FK
  cascade from `users`, and V1 queues no voice job.
- No audio column anywhere: audio is an encrypted object in the voice store.
- Downgrade drops the tables. Objects in the voice store are not touched; the
  ADR says how to clear them.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-11 23:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0024'
down_revision: Union[str, None] = '0023'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TABLES = ("voice_consent_records", "voice_profiles", "voice_settings", "voice_keys")
PURPOSES = "purpose IN ('voice_clone', 'voice_clone_cross_border')"
STATES = ("state IN ('draft', 'collecting', 'ready_to_train', 'training', 'pending_verification', 'active', "
          "'inactive', 'failed', 'deleting', 'deleted')")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.create_table(
        'voice_consent_records',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('purpose', sa.String(length=40), nullable=False),
        sa.Column('granted', sa.Boolean(), nullable=False),
        sa.Column('statement_version', sa.String(length=32), nullable=False),
        sa.Column('statement_sha256', sa.String(length=64), nullable=False),
        sa.Column('typed_name', sa.String(length=200), nullable=True),
        sa.Column('spoken_object_key', sa.String(length=200), nullable=True),
        sa.Column('provider', sa.String(length=32), nullable=True),
        sa.Column('provider_region', sa.String(length=32), nullable=True),
        sa.Column('device_id', sa.Uuid(), nullable=True),
        sa.Column('ip_hash', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(PURPOSES, name='ck_voice_consent_records__purpose'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        schema=table_schema('voice_consent_records', dialect),
    )
    op.create_index('ix_voice_consent_records__user_id_purpose_created_at', 'voice_consent_records',
                    ['user_id', 'purpose', 'created_at'], unique=False)

    op.create_table(
        'voice_profiles',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('consent_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('state', sa.String(length=24), nullable=False),
        sa.Column('languages', sa.String(length=64), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('tier', sa.String(length=16), nullable=False),
        sa.Column('provider_voice_id', sa.String(length=128), nullable=True),
        sa.Column('failure_reason', sa.String(length=200), nullable=True),
        sa.Column('verify_failures', sa.SmallInteger(), nullable=False),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('speaker_match_score', sa.Float(), nullable=True),
        sa.Column('transcript_check', sa.String(length=16), nullable=False),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deactivated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(STATES, name='ck_voice_profiles__state'),
        sa.CheckConstraint("tier IN ('instant', 'professional')", name='ck_voice_profiles__tier'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['consent_id'], ['voice_consent_records.id']),
        sa.PrimaryKeyConstraint('id'),
        schema=table_schema('voice_profiles', dialect),
    )
    op.create_index('ix_voice_profiles__user_id', 'voice_profiles', ['user_id'], unique=False)
    op.create_index('uq_voice_profiles__user_id_active', 'voice_profiles', ['user_id'], unique=True,
                    postgresql_where=sa.text("state = 'active'"), sqlite_where=sa.text("state = 'active'"))

    op.create_table(
        'voice_settings',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('personal_voice_mode', sa.Boolean(), nullable=False),
        sa.Column('default_profile_id', sa.Uuid(), nullable=True),
        sa.Column('speed', sa.Float(), nullable=False),
        sa.Column('latency_mode', sa.String(length=16), nullable=False),
        sa.Column('replay_cache_hours', sa.SmallInteger(), nullable=False),
        sa.Column('language_routes', sa.String(length=200), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('speed >= 0.7 AND speed <= 1.3', name='ck_voice_settings__speed'),
        sa.CheckConstraint("latency_mode IN ('quality', 'balanced', 'fastest')", name='ck_voice_settings__latency_mode'),
        sa.CheckConstraint('replay_cache_hours IN (0, 24)', name='ck_voice_settings__replay_cache_hours'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
        schema=table_schema('voice_settings', dialect),
    )

    op.create_table(
        'voice_keys',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('dek_wrapped', sa.LargeBinary(), nullable=False),
        sa.Column('dek_key_version', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
        schema=table_schema('voice_keys', dialect),
    )

    if dialect != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_{table}__own ON {table} USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    op.drop_table('voice_keys')
    op.drop_table('voice_settings')
    op.drop_index('uq_voice_profiles__user_id_active', table_name='voice_profiles')
    op.drop_index('ix_voice_profiles__user_id', table_name='voice_profiles')
    op.drop_table('voice_profiles')
    op.drop_index('ix_voice_consent_records__user_id_purpose_created_at', table_name='voice_consent_records')
    op.drop_table('voice_consent_records')  # their policies go with them
