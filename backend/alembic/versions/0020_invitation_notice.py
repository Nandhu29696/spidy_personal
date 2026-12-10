"""The owner is told when an invitation is accepted (tracker W71; ADR 0033).

Accepting an invitation writes an `invitation.accepted` event to the outbox;
the worker turns it into an `invitation_notice` job, which writes the owner's
in-app notification. The separate worker role (ADR 0021) needs to read the
household's invitations for that, so `app_grant_worker_role()` now grants
SELECT on `invitations` too. PostgreSQL only; nothing changes on SQLite.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-11 18:00:00
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op


revision: str = '0020'
down_revision: Union[str, None] = '0019'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOTICE_GRANTS = ["GRANT SELECT ON invitations"]


def _m0019():
    spec = importlib.util.spec_from_file_location("m0019", Path(__file__).with_name("0019_account_deletion.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _apply(grants: list[str]) -> None:
    m = _m0019()
    op.execute(m._grant_function(grants))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m.ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    m = _m0019()
    _apply(m._worker_grants() + m.PURGE_GRANTS + NOTICE_GRANTS)


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    m = _m0019()
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m.ROLE}') "
               f"THEN REVOKE SELECT ON invitations FROM {m.ROLE}; END IF; END $$")
    op.execute(m._grant_function(m._worker_grants() + m.PURGE_GRANTS))
