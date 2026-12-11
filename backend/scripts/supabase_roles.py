"""Set up SPIDY's database roles and privileges on a Supabase project (ADR 0045).

Run as the table owner, after `alembic upgrade head`, from `backend/`:

    python -m scripts.supabase_roles            # check only: prints what is wrong
    python -m scripts.supabase_roles --apply    # make it so (safe to re-run)

What it does with --apply:

1. Makes the app role `spidy_app` (LOGIN, NOSUPERUSER, NOBYPASSRLS) when it is
   missing, with a new random password sent as a SCRAM verifier, so the
   plain password never reaches the server or its logs. The password is
   printed nowhere: it is written into `backend/.env` as the user part of
   `SPIDY_DATABASE_URL`, and the owner's URL moves to `SPIDY_OPS_DATABASE_URL`.
2. Gives the app role DML on SPIDY's tables, sequences and schemas, now and
   for tables later migrations make.
3. Takes every privilege on SPIDY's tables, sequences and functions away from
   Supabase's API roles (`anon`, `authenticated`, `service_role`), now and by
   default, so the project's Data API cannot read them, whatever RLS says.

The checks: every SPIDY table has RLS on and forced; the app role cannot
bypass RLS; the API roles hold no privilege on SPIDY's tables.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import asyncpg

from app.core.config import get_settings

APP_ROLE = "spidy_app"
SCHEMAS = ("public", "core", "ai", "personal")
API_ROLES = ("anon", "authenticated", "service_role")
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
# Tables without RLS by design (ADR 0023, ADR 0040's restore drill): reference data.
NO_RLS = {"alembic_version", "roles", "permissions", "role_permissions"}


def scram_verifier(password: str, iterations: int = 4096) -> str:
    """PostgreSQL's SCRAM-SHA-256 verifier, as `ALTER ROLE ... PASSWORD` accepts it."""
    salt = secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def plain_url(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def owner_connection() -> tuple[asyncpg.Connection, str]:
    s = get_settings()
    url = s.ops_database_url or s.database_url
    conn = await asyncpg.connect(plain_url(url), ssl="require", statement_cache_size=0, timeout=30)
    return conn, url


async def spidy_tables(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch(
        """select n.nspname as schema, c.relname as name, c.relrowsecurity as rls, c.relforcerowsecurity as forced
           from pg_class c join pg_namespace n on n.oid = c.relnamespace
           where c.relkind in ('r', 'p') and n.nspname = any($1::text[]) order by 1, 2""", list(SCHEMAS))


async def check(conn: asyncpg.Connection) -> list[str]:
    problems: list[str] = []
    for t in await spidy_tables(conn):
        if t["name"] not in NO_RLS and not (t["rls"] and t["forced"]):
            problems.append(f"{t['schema']}.{t['name']}: RLS is not on and forced")
    role = await conn.fetchrow("select rolsuper, rolbypassrls, rolcanlogin from pg_roles where rolname = $1", APP_ROLE)
    if role is None:
        problems.append(f"role {APP_ROLE} is missing")
    elif role["rolsuper"] or role["rolbypassrls"] or not role["rolcanlogin"]:
        problems.append(f"role {APP_ROLE} must LOGIN and be NOSUPERUSER NOBYPASSRLS")
    leaks = await conn.fetch(
        """select grantee, table_schema, count(*) as n from information_schema.role_table_grants
           where grantee = any($1::text[]) and table_schema = any($2::text[]) group by 1, 2""",
        list(API_ROLES), list(SCHEMAS))
    vector_schema = await conn.fetchval(
        "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'vector'")
    if vector_schema and role is not None and not await conn.fetchval(
            "SELECT has_schema_privilege($1, $2, 'USAGE')", APP_ROLE, vector_schema):
        problems.append(f"role {APP_ROLE} cannot use schema {vector_schema} (pgvector)")
    for leak in leaks:
        problems.append(f"{leak['grantee']} holds {leak['n']} privileges on tables in {leak['table_schema']}")
    return problems


async def apply(conn: asyncpg.Connection, owner_url: str) -> bool:
    """Returns True when it made the role (and so a new password to store)."""
    new_password = None
    async with conn.transaction():
        exists = await conn.fetchval("select 1 from pg_roles where rolname = $1", APP_ROLE)
        if not exists:
            new_password = secrets.token_urlsafe(32)
            verifier = scram_verifier(new_password)
            await conn.execute(f"CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE "
                               f"PASSWORD '{verifier}'")
        await conn.execute(f"ALTER ROLE {APP_ROLE} SET search_path = public, core, ai, personal")
        owner = await conn.fetchval("select current_user")
        for schema in SCHEMAS:
            await conn.execute(f"GRANT USAGE ON SCHEMA {schema} TO {APP_ROLE}")
            await conn.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {APP_ROLE}")
            await conn.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {APP_ROLE}")
            await conn.execute(f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} "
                               f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}")
            await conn.execute(f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} "
                               f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}")
            api = ", ".join(API_ROLES)
            await conn.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM {api}")
            await conn.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {schema} FROM {api}")
            await conn.execute(f"REVOKE ALL ON ALL FUNCTIONS IN SCHEMA {schema} FROM {api}")
            await conn.execute(f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} REVOKE ALL ON TABLES FROM {api}")
            await conn.execute(f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} REVOKE ALL ON SEQUENCES FROM {api}")
            await conn.execute(f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} REVOKE ALL ON FUNCTIONS FROM {api}")
        # pgvector's type and operators live in the extension's schema (ADR 0046).
        vector_schema = await conn.fetchval(
            "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'vector'")
        if vector_schema:
            await conn.execute(f'GRANT USAGE ON SCHEMA "{vector_schema}" TO {APP_ROLE}')
        if new_password:
            write_env(owner_url, new_password)
    return new_password is not None


def write_env(owner_url: str, password: str) -> None:
    """The app's URL becomes the app role's; the owner's moves to SPIDY_OPS_DATABASE_URL."""
    parts = urlsplit(plain_url(owner_url))
    owner_user = unquote(parts.username or "")
    suffix = owner_user[owner_user.index("."):] if "." in owner_user else ""  # Supabase pooler: role.<project-ref>
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    app_url = urlunsplit(parts._replace(netloc=f"{quote(APP_ROLE + suffix, safe='.')}:{quote(password, safe='')}@{host}"))
    text = ENV_FILE.read_text(encoding="utf-8")
    ENV_FILE.with_name(".env.before-supabase-roles").write_text(text, encoding="utf-8")  # git-ignored (.env.*)
    lines = [ln for ln in text.splitlines() if not re.match(r"\s*SPIDY_(OPS_)?DATABASE_URL\s*=", ln)]
    lines += [f"SPIDY_DATABASE_URL={app_url}", f"SPIDY_OPS_DATABASE_URL={plain_url(owner_url)}"]
    tmp = ENV_FILE.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, ENV_FILE)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    conn, owner_url = await owner_connection()
    try:
        if args.apply:
            made = await apply(conn, owner_url)
            print(f"{APP_ROLE}: {'made; its URL is in backend/.env' if made else 'already there'}")
        problems = await check(conn)
    finally:
        await conn.close()
    for p in problems:
        print("PROBLEM:", p)
    print("OK" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
