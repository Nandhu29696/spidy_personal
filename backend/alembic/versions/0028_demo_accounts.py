"""Judge-demo accounts: users.demo_expires_at (ADR 0048).

- `users.demo_expires_at`: when a demo account made by `POST /demo/start`
  ends. NULL for every real account.
- PostgreSQL: the users policy also lets the worker see and delete demo
  accounts that have ended, so the daily `account_purge` erases them with
  everything they hold (`ON DELETE CASCADE`, as in 0019).
- The separate worker role (ADR 0021) can read the new column through
  `app_grant_worker_role()`.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-12 10:00:00
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0028'
down_revision: Union[str, None] = '0027'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEMO_GRANTS = ["GRANT SELECT (demo_expires_at) ON users"]


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants_before() -> list[str]:
    """The worker role's grants as 0027 left them."""
    m27 = _load("m0027", "0027_consumed_events.py")
    return m27._grants_before() + m27.BUS_GRANTS


def _scopes() -> tuple[str, str]:
    m19 = _load("m0019", "0019_account_deletion.py")
    new = f"{m19.NEW_SCOPE} OR ({m19.WORKER} AND demo_expires_at IS NOT NULL AND demo_expires_at <= now())"
    return m19.NEW_SCOPE, new


def _apply(grants: list[str]) -> None:
    m19 = _load("m0019", "0019_account_deletion.py")
    op.execute(m19._grant_function(grants))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def upgrade() -> None:
    op.add_column('users', sa.Column('demo_expires_at', sa.DateTime(timezone=True), nullable=True))
    if op.get_bind().dialect.name != "postgresql":
        return
    m19 = _load("m0019", "0019_account_deletion.py")
    m19._users_policy(_scopes()[1])
    _apply(_grants_before() + DEMO_GRANTS)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        m19 = _load("m0019", "0019_account_deletion.py")
        op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') "
                   f"THEN REVOKE SELECT (demo_expires_at) ON users FROM {m19.ROLE}; END IF; END $$")
        _apply(_grants_before())
        m19._users_policy(_scopes()[0])
    with op.batch_alter_table('users') as batch:
        batch.drop_column('demo_expires_at')
