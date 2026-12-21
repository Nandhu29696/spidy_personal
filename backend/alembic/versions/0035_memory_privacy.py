"""Memory privacy: owner-only rows, and the purge after the undo window (ADR 0060).

- `memory_records` policy: the household AND the memory's owner. It was the household only, so keeping one
  family member's memories from another relied on application code alone (audit S3). A second policy, for
  SELECT only, lets the household read a memory its owner marked `visibility = 'household'`.
- A memory deleted in the app can be undone for 24 hours. The worker may now see and delete memories deleted
  more than 24 hours ago, and nothing else; their embeddings go with them (ON DELETE CASCADE; referential
  actions are not subject to RLS). Audit S5.
- `memory_purge`: a daily system schedule, 04:15 Asia/Dubai.
- The separate worker role gets the columns the purge reads and DELETE on memory_records.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-21 15:00:00
"""
import importlib.util
import uuid
from pathlib import Path
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core.time import utcnow
from app.worker.cron import next_run


revision: str = '0035'
down_revision: Union[str, None] = '0034'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CRON, TZ = "15 4 * * *", "Asia/Dubai"
TENANT, USER, WORKER = "app_current_tenant()", "app_current_user()", "app_is_worker()"
OLD_SCOPE = f"tenant_id = {TENANT}"
OWNER_SCOPE = f"tenant_id = {TENANT} AND owner_user_id = {USER}"
SHARED_SCOPE = f"tenant_id = {TENANT} AND visibility = 'household'"
EXPIRED = f"{WORKER} AND deleted_at IS NOT NULL AND deleted_at < now() - interval '24 hours'"
PURGE_GRANTS = ["GRANT SELECT (id, deleted_at) ON memory_records", "GRANT DELETE ON memory_records"]

_schedules = sa.table(
    'schedules',
    sa.column('id', sa.Uuid()), sa.column('tenant_id', sa.Uuid()), sa.column('user_id', sa.Uuid()),
    sa.column('kind', sa.String()), sa.column('cron', sa.String()), sa.column('timezone', sa.String()),
    sa.column('next_run_at', sa.DateTime(timezone=True)), sa.column('enabled', sa.Boolean()),
)


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants_before() -> list[str]:
    """The worker role's grants as 0028 left them (nothing between 0028 and here changes them)."""
    m28 = _load("m0028", "0028_demo_accounts.py")
    return m28._grants_before() + m28.DEMO_GRANTS


def _apply(grants: list[str]) -> None:
    m19 = _load("m0019", "0019_account_deletion.py")
    op.execute(m19._grant_function(grants))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def _schedule(pg: bool, add: bool) -> None:
    if pg:  # schedules are the worker's rows; this session is the owner, not the worker
        op.execute("ALTER TABLE schedules NO FORCE ROW LEVEL SECURITY")
    if add:
        op.bulk_insert(_schedules, [{"id": uuid.uuid4(), "tenant_id": None, "user_id": None, "kind": "memory_purge",
                                     "cron": CRON, "timezone": TZ, "next_run_at": next_run(CRON, TZ, utcnow()),
                                     "enabled": True}])
    else:
        op.execute("DELETE FROM schedules WHERE kind = 'memory_purge'")
    if pg:
        op.execute("ALTER TABLE schedules FORCE ROW LEVEL SECURITY")


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    _schedule(pg, add=True)
    if not pg:
        return
    op.execute("DROP POLICY IF EXISTS p_memory_records__scope ON memory_records")
    op.execute(f"CREATE POLICY p_memory_records__scope ON memory_records USING ({OWNER_SCOPE}) "
               f"WITH CHECK ({OWNER_SCOPE})")
    op.execute(f"CREATE POLICY p_memory_records__shared ON memory_records FOR SELECT USING ({SHARED_SCOPE})")
    op.execute(f"CREATE POLICY p_memory_records__purge_read ON memory_records FOR SELECT USING ({EXPIRED})")
    op.execute(f"CREATE POLICY p_memory_records__purge ON memory_records FOR DELETE USING ({EXPIRED})")
    _apply(_grants_before() + PURGE_GRANTS)


def downgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    if pg:
        m19 = _load("m0019", "0019_account_deletion.py")
        op.execute(f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') THEN
                    REVOKE DELETE ON memory_records FROM {m19.ROLE};
                    REVOKE SELECT (id, deleted_at) ON memory_records FROM {m19.ROLE};
                END IF;
            END $$
        """)
        _apply(_grants_before())
        for name in ("purge", "purge_read", "shared", "scope"):
            op.execute(f"DROP POLICY IF EXISTS p_memory_records__{name} ON memory_records")
        op.execute(f"CREATE POLICY p_memory_records__scope ON memory_records USING ({OLD_SCOPE}) "
                   f"WITH CHECK ({OLD_SCOPE})")
    _schedule(pg, add=False)
