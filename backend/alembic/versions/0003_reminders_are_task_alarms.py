"""reminders become the alarms of tasks (ADR 0008): reminders.task_id, and a
task for every active reminder whose owner has a household.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10 09:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RECURRENCES = ("none", "daily", "weekly", "monthly", "yearly")


def upgrade() -> None:
    with op.batch_alter_table('reminders') as batch_op:
        batch_op.add_column(sa.Column('task_id', sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f('ix_reminders_task_id'), ['task_id'], unique=False)
        batch_op.create_foreign_key('fk_reminders_task_id_tasks', 'tasks', ['task_id'], ['id'], ondelete='SET NULL')

    # Backfill: each active reminder gets a private task in its owner's first household.
    bind = op.get_bind()
    reminders = sa.table('reminders', sa.column('id', sa.Uuid()), sa.column('user_id', sa.Uuid()),
                         sa.column('title', sa.String()), sa.column('due_at', sa.DateTime(timezone=True)),
                         sa.column('recurrence', sa.String()), sa.column('status', sa.String()),
                         sa.column('task_id', sa.Uuid()))
    companies = sa.table('companies', sa.column('id', sa.Uuid()), sa.column('owner_user_id', sa.Uuid()),
                         sa.column('created_at', sa.DateTime(timezone=True)))
    tasks = sa.table('tasks', sa.column('id', sa.Uuid()), sa.column('household_id', sa.Uuid()),
                     sa.column('created_by', sa.Uuid()), sa.column('kind', sa.String()), sa.column('title', sa.String()),
                     sa.column('due_at', sa.DateTime(timezone=True)), sa.column('recurrence', sa.String()),
                     sa.column('status', sa.String()), sa.column('priority', sa.Integer()),
                     sa.column('visibility', sa.String()), sa.column('source', sa.String()),
                     sa.column('created_at', sa.DateTime(timezone=True)))
    rows = bind.execute(sa.select(reminders).where(reminders.c.status == 'active',
                                                   reminders.c.task_id.is_(None))).fetchall()
    for r in rows:
        household = bind.execute(sa.select(companies.c.id).where(companies.c.owner_user_id == r.user_id)
                                 .order_by(companies.c.created_at).limit(1)).scalar()
        if household is None:
            continue
        task_id = uuid.uuid4()
        bind.execute(tasks.insert().values(
            id=task_id, household_id=household, created_by=r.user_id, kind='task', title=' '.join(r.title.split())[:300],
            due_at=r.due_at, recurrence=r.recurrence if r.recurrence in RECURRENCES else 'none', status='open',
            priority=0, visibility='private', source='agent', created_at=sa.func.now()))
        bind.execute(reminders.update().where(reminders.c.id == r.id).values(task_id=task_id))


def downgrade() -> None:
    # Before 0003 a reminder stood alone: drop the tasks that are reminders (their
    # title and date stay in the reminders rows), so upgrading again does not
    # make duplicates.
    op.execute("DELETE FROM tasks WHERE id IN (SELECT task_id FROM reminders WHERE task_id IS NOT NULL)")
    with op.batch_alter_table('reminders') as batch_op:
        batch_op.drop_constraint('fk_reminders_task_id_tasks', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_reminders_task_id'))
        batch_op.drop_column('task_id')
