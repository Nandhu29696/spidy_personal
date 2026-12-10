"""Stored conversations (blueprint §12.4 `ai.conversations`, §14.10; ADR 0034).

- `conversations`: one chat thread, private to its user, in the household it
  was held in (none for an account without one). Created in schema `ai` on
  PostgreSQL; tables made after 0018 are created in their schema here.
- `conversation_messages.conversation_id`: the thread a turn belongs to. The
  agent's short-term memory is now the last turns of the same thread.
- Backfill: each account with stored turns gets one conversation, holding all
  of them, in the first household it owns (§12.10: "one conversation per user
  created"). Titled from its first message.
- RLS (forced): `user_id = app_current_user()`, as for the messages. The
  backfill runs as the table owner, so it lifts FORCE on the tables it reads
  for the moment it runs, as 0019 does.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-11 18:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0021'
down_revision: Union[str, None] = '0020'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TITLE_MAX = 60
READ = ("conversation_messages", "family_groups")

_conversations = sa.table(
    'conversations',
    sa.column('id', sa.Uuid()), sa.column('tenant_id', sa.Uuid()), sa.column('user_id', sa.Uuid()),
    sa.column('channel', sa.String()), sa.column('title', sa.String()),
    sa.column('created_at', sa.DateTime(timezone=True)), sa.column('last_message_at', sa.DateTime(timezone=True)),
)
_messages = sa.table(
    'conversation_messages',
    sa.column('user_id', sa.Uuid()), sa.column('role', sa.String()), sa.column('text', sa.String()),
    sa.column('created_at', sa.DateTime(timezone=True)), sa.column('conversation_id', sa.Uuid()),
)
_households = sa.table(
    'family_groups',
    sa.column('id', sa.Uuid()), sa.column('owner_user_id', sa.Uuid()), sa.column('created_at', sa.DateTime(timezone=True)),
)


def title_from(text: str | None) -> str:
    """Frozen copy of the app's rule: the first message, on one line, cut at 60."""
    words = " ".join((text or "").split())
    if not words:
        return "Chat"
    return words if len(words) <= TITLE_MAX else words[: TITLE_MAX - 1].rstrip() + "…"


def _backfill() -> None:
    bind = op.get_bind()
    users = bind.execute(
        sa.select(_messages.c.user_id, sa.func.min(_messages.c.created_at), sa.func.max(_messages.c.created_at))
        .group_by(_messages.c.user_id)
    ).fetchall()
    for user_id, first_at, last_at in users:
        first_text = bind.execute(
            sa.select(_messages.c.text).where(_messages.c.user_id == user_id, _messages.c.role == 'user')
            .order_by(_messages.c.created_at).limit(1)
        ).scalar()
        household = bind.execute(
            sa.select(_households.c.id).where(_households.c.owner_user_id == user_id)
            .order_by(_households.c.created_at).limit(1)
        ).scalar()
        conversation_id = uuid.uuid4()
        bind.execute(_conversations.insert().values(
            id=conversation_id, tenant_id=household, user_id=user_id, channel='app', title=title_from(first_text),
            created_at=first_at, last_message_at=last_at))
        bind.execute(_messages.update().where(_messages.c.user_id == user_id).values(conversation_id=conversation_id))


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    op.create_table(
        'conversations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=True),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.String(length=16), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('last_message_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        schema=table_schema('conversations', op.get_bind().dialect.name),
    )
    op.create_index('ix_conversations__user_id_last_message_at', 'conversations', ['user_id', 'last_message_at'])
    with op.batch_alter_table('conversation_messages') as batch:
        batch.add_column(sa.Column('conversation_id', sa.Uuid(), nullable=True))
        batch.create_index(batch.f('ix_conversation_messages_conversation_id'), ['conversation_id'], unique=False)
        batch.create_foreign_key('fk_conversation_messages_conversation_id_conversations', 'conversations',
                                 ['conversation_id'], ['id'], ondelete='CASCADE')
    if pg:  # the owner reads every account's turns once, then FORCE is back
        for table in READ:
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    _backfill()
    if not pg:
        return
    for table in READ:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversations FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY p_conversations__scope ON conversations "
               f"USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    # The turns stay (they were one thread per account before 0021); only the
    # threads, and the link to them, go.
    with op.batch_alter_table('conversation_messages') as batch:
        batch.drop_constraint('fk_conversation_messages_conversation_id_conversations', type_='foreignkey')
        batch.drop_index(batch.f('ix_conversation_messages_conversation_id'))
        batch.drop_column('conversation_id')
    op.drop_index('ix_conversations__user_id_last_message_at', table_name='conversations')
    op.drop_table('conversations')  # its policy goes with it
