import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import MetaData, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.db.base import Base
from app.db.schemas import SCHEMA_OF, SCHEMAS
from app.db.models import (  # noqa: F401 — registers tables on Base.metadata
    Device,
    OAuthAccount,
    Passkey,
    PendingAction,
    RefreshToken,
    Reminder,
    User,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Migrations run as the role that owns the tables: SPIDY_OPS_DATABASE_URL when
# set (on Supabase the app's own role cannot run DDL), else the main URL.
# `%` is doubled because the option goes through configparser interpolation.
_settings = get_settings()
config.set_main_option("sqlalchemy.url", (_settings.ops_database_url or _settings.database_url).replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def _schema_metadata() -> MetaData:
    """The models with each table in its PostgreSQL schema (ADR 0031), for autogenerate and `alembic check`.

    The ORM models are unqualified and found through `search_path`; compared as
    they are, they would be looked for in one schema only. The copy follows what
    PostgreSQL reflection reports with that `search_path`:
    - a foreign key to a table in the same schema names that schema;
    - a foreign key to another schema names none (the table is on the path), so
      it points at an unqualified stand-in, which `_ours` leaves out of the comparison;
    - index names are the models' own (`ix_<table>_<column>`), not schema-prefixed.
    """
    placed = MetaData(naming_convention={"ix": "ix_%(table_name)s_%(column_0_name)s"})
    for table in target_metadata.sorted_tables:  # the stand-ins
        table.to_metadata(placed, schema=None)
    for table in target_metadata.sorted_tables:
        own = SCHEMA_OF[table.name]
        table.to_metadata(placed, schema=own, referred_schema_fn=lambda _t, _s, fk, _r, own=own: (
            own if SCHEMA_OF[fk.referred_table.name] == own else None))
    return placed


def _ours(obj, name, type_, reflected, compare_to) -> bool:
    if type_ == "table" and not reflected and obj.schema is None:
        return False  # a stand-in
    if type_ == "column" and name == "embedding" and reflected and compare_to is None:
        return False  # pgvector's column, made by migration 0026 only where the extension exists (ADR 0046)
    return True


def _schemas(name, type_, parent_names) -> bool:
    return type_ != "schema" or name in SCHEMAS or name in (None, "public")


def do_run_migrations(connection) -> None:
    placed = False
    if connection.dialect.name == "postgresql":
        placed = bool(connection.exec_driver_sql("SELECT count(*) FROM pg_namespace WHERE nspname = 'core'").scalar())
        # The database's own search_path (migration 0018), for this session: a role
        # setting can override it, as Supabase's `postgres` role does (ADR 0046).
        connection.exec_driver_sql("SET search_path TO public, core, ai, personal")
        connection.commit()  # end the probe's transaction, or the migrations would run inside it and never commit
    if placed:
        context.configure(connection=connection, target_metadata=_schema_metadata(), include_schemas=True,
                          include_name=_schemas, include_object=_ours)
    else:
        context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        hide_parameters=True,  # audit F3
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
