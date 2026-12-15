"""Backup and restore drill on a local PostgreSQL (tracker W39, part; blueprint
§24.6 "restore drill"). Synthetic data only.

    python -m scripts.restore_drill --out <folder>          # from backend/

It builds a source database, migrates it as the non-superuser owner, fills it
through the real API with two synthetic households, then:
1. dumps it with `pg_dump -Fc` and restores it into a new database;
2. checks the restored copy: Alembic revision, row counts in every table,
   RLS enabled and forced, policies, table grants, the database `search_path`;
3. opens every encrypted field with the drill's data key
   (`python -m app.ops.data_key verify`), and shows a wrong key fails;
4. signs in to the restored copy through the API and reads the household;
5. writes `drill.json` and `drill.md` to `--out`, and drops both databases
   (unless `--keep`).

The data key is made for the drill and never printed. Nothing here touches
Render, Neon or the user's development database. The PostgreSQL client tools
are read from `--pg-bin`; nothing is installed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SRC, DST = "spidy_drill_src", "spidy_drill_dst"
PASSWORD = "correct horse battery"  # synthetic accounts only
EMAILS = ["drill-a@example.com", "drill-b@example.com"]


def _psql(args, db: str, sql: str) -> str:
    out = subprocess.run([str(Path(args.pg_bin) / "psql"), "-h", args.host, "-p", str(args.port), "-U", args.admin,
                          "-d", db, "-v", "ON_ERROR_STOP=1", "-Atc", sql], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"psql failed: {out.stderr.strip()}")
    return out.stdout.strip()


def _url(args, db: str, driver: str = "postgresql+asyncpg") -> str:
    return f"{driver}://{args.owner}@{args.host}:{args.port}/{db}"


def _env(args, db: str, key: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "SPIDY_DATA_KEY_PREVIOUS"}
    return {**env, "PYTHONPATH": str(BACKEND), "GEMINI_API_KEY": "", "SPIDY_EMBEDDINGS_PROVIDER": "off",
            "SPIDY_DATABASE_URL": _url(args, db), "SPIDY_OPS_DATABASE_URL": _url(args, db), "SPIDY_DATA_KEY": key,
            "SPIDY_NONCE_CACHE_BACKEND": "memory", "SPIDY_STATE_BACKEND": "memory",
            "SPIDY_WORKER_MODE": "off"}


def _run(cmd: list[str], env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=BACKEND, env=env, capture_output=True, text=True)


# ---------------------------------------------------------------- child modes

async def _seed() -> None:
    """Child process: two synthetic households through the real API."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app
    from tests.signing_helper import make_device_keypair, sign_headers

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://drill") as c:
        for email in EMAILS:
            assert (await c.post("/api/v1/auth/signup", json={"email": email, "password": PASSWORD})).status_code == 201
            bare = (await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})).json()["access_token"]
            key, pem = make_device_keypair()
            device = (await c.post("/api/v1/devices", headers={"Authorization": f"Bearer {bare}"},
                                   json={"name": "Drill device", "platform": "web", "identity_pubkey": pem,
                                         "integrity_token": "tok"})).json()["device"]["id"]
            token = (await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD,
                                                             "device_id": device})).json()["access_token"]
            path = "/api/v1/compliance/demo/seed"
            headers = {**sign_headers(key, device_id=device, method="POST", path=path, body=b"{}"),
                       "Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            seeded = await c.post(path, content=b"{}", headers=headers)
            assert seeded.status_code == 200, seeded.text
    print("seeded")


async def _login() -> None:
    """Child process: sign in to the restored copy and read the household."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://drill") as c:
        token = (await c.post("/api/v1/auth/login", json={"email": EMAILS[0], "password": PASSWORD})).json()["access_token"]
        households = (await c.get("/api/v1/households", headers={"Authorization": f"Bearer {token}"})).json()
        hid = households[0]["id"]
        members = (await c.get(f"/api/v1/households/{hid}/members", headers={"Authorization": f"Bearer {token}"})).json()
        print(json.dumps({"households": len(households), "members": sorted(m["full_name"] for m in members)}))


# ---------------------------------------------------------------- the drill

TABLES_SQL = ("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
              "WHERE c.relkind = 'r' AND n.nspname IN ('public', 'core', 'ai', 'personal') ORDER BY 1")
RLS_SQL = ("SELECT n.nspname || '.' || c.relname || ':' || c.relrowsecurity || ':' || c.relforcerowsecurity "
           "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind = 'r' "
           "AND n.nspname IN ('core', 'ai', 'personal') ORDER BY 1")
# The role catalog is global and has no RLS by design (ADR 0022, 0023; migrations 0013, 0014).
GLOBAL_TABLES = {"core.roles", "core.permissions", "core.role_permissions"}
POLICIES_SQL = "SELECT schemaname || '.' || tablename || ':' || policyname FROM pg_policies ORDER BY 1"
GRANTS_SQL = ("SELECT grantee || ':' || table_schema || '.' || table_name || ':' || privilege_type "
              "FROM information_schema.role_table_grants WHERE grantee LIKE 'spidy%' ORDER BY 1")
SEARCH_PATH_SQL = ("SELECT coalesce(string_agg(array_to_string(s.setconfig, ','), ';'), '') FROM pg_db_role_setting s "
                   "JOIN pg_database d ON d.oid = s.setdatabase WHERE d.datname = '{db}'")


def _snapshot(args, db: str) -> dict:
    tables = _psql(args, db, TABLES_SQL).splitlines()
    counts = {t: int(_psql(args, db, f"SELECT count(*) FROM {t}")) for t in tables}
    return {"counts": counts, "rls": _psql(args, db, RLS_SQL).splitlines(),
            "policies": _psql(args, db, POLICIES_SQL).splitlines(), "grants": _psql(args, db, GRANTS_SQL).splitlines(),
            "search_path": _psql(args, "postgres", SEARCH_PATH_SQL.format(db=db))}


def drill(args) -> int:
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(48)  # the drill's own data key; never printed
    steps: list[dict] = []

    def step(name: str, ok: bool, note: str = "") -> None:
        steps.append({"step": name, "ok": bool(ok), "note": note})
        print(("PASS " if ok else "FAIL ") + name + (f"  ({note})" if note else ""), flush=True)

    for db in (SRC, DST):
        _psql(args, "postgres", f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    _psql(args, "postgres", f"CREATE DATABASE {SRC} OWNER {args.owner}")
    migrated = _run([sys.executable, "-m", "alembic", "upgrade", "head"], _env(args, SRC, key))
    step("source migrated to head as the owner", migrated.returncode == 0, migrated.stderr.strip()[-200:] if migrated.returncode else "")
    head = _run([sys.executable, "-m", "alembic", "heads"], _env(args, SRC, key)).stdout.split()[0]
    seeded = _run([sys.executable, "-m", "scripts.restore_drill", "--child", "seed"], _env(args, SRC, key))
    step("two synthetic households made through the API", seeded.returncode == 0 and "seeded" in seeded.stdout,
         seeded.stderr.strip()[-300:] if seeded.returncode else "")
    before = _snapshot(args, SRC)
    rows = sum(before["counts"].values())

    dump = out / "drill.dump"
    started = time.perf_counter()
    dumped = subprocess.run([str(Path(args.pg_bin) / "pg_dump"), "-h", args.host, "-p", str(args.port), "-U", args.admin,
                             "-Fc", "-Z", "0", "-f", str(dump), SRC], capture_output=True, text=True)
    dump_s = time.perf_counter() - started
    step("pg_dump -Fc (uncompressed, so its bytes can be searched)", dumped.returncode == 0, f"{dump.stat().st_size if dump.exists() else 0} bytes, {dump_s:.1f} s")
    raw = dump.read_bytes() if dump.exists() else b""
    step("the dump holds no plaintext document number (the seed's are DEMO-..-2000 onwards)",
         bool(raw) and b"DEMO-" not in raw)

    _psql(args, "postgres", f"CREATE DATABASE {DST} OWNER {args.owner}")
    started = time.perf_counter()
    restored = subprocess.run([str(Path(args.pg_bin) / "pg_restore"), "-h", args.host, "-p", str(args.port), "-U",
                               args.admin, "-d", DST, "--exit-on-error", str(dump)], capture_output=True, text=True)
    restore_s = time.perf_counter() - started
    step("pg_restore into a new database", restored.returncode == 0,
         f"{restore_s:.1f} s" if restored.returncode == 0 else restored.stderr.strip()[-300:])

    missing_path = _snapshot(args, DST)["search_path"]
    step("as ADR 0031 says, a -Fc dump does not carry the database search_path", "search_path" not in missing_path,
         missing_path or "none")
    _psql(args, "postgres", f"ALTER DATABASE {DST} SET search_path TO public, core, ai, personal")
    after = _snapshot(args, DST)

    current = _run([sys.executable, "-m", "alembic", "current"], _env(args, DST, key)).stdout.strip()
    step("restored copy is at the same Alembic revision", current.startswith(head), current)
    step("row counts match in every table", after["counts"] == before["counts"], f"{len(after['counts'])} tables, {rows} rows")
    scoped = [r for r in after["rls"] if r.split(":")[0] not in GLOBAL_TABLES]
    step("RLS enabled and forced as in the source", after["rls"] == before["rls"] and all(r.endswith(":true:true") for r in scoped),
         f"{len(scoped)} tables forced; {len(after['rls']) - len(scoped)} global catalog tables without RLS, as ADR 0023 says")
    step("policies match", after["policies"] == before["policies"], f"{len(after['policies'])} policies")
    step("table grants to the app roles match", after["grants"] == before["grants"], f"{len(after['grants'])} grants")
    step("search_path set again on the copy", after["search_path"] == before["search_path"], after["search_path"])

    verified = _run([sys.executable, "-m", "app.ops.data_key", "verify"], _env(args, DST, key))
    step("every encrypted field opens with the backed-up key", verified.returncode == 0,
         verified.stdout.strip().splitlines()[-1] if verified.stdout.strip() else verified.stderr.strip()[-200:])
    wrong = _run([sys.executable, "-m", "app.ops.data_key", "verify"], _env(args, DST, secrets.token_urlsafe(48)))
    step("a wrong key opens nothing (the backup is what matters)", wrong.returncode == 1)

    login = _run([sys.executable, "-m", "scripts.restore_drill", "--child", "login"], _env(args, DST, key))
    seen = json.loads(login.stdout.strip().splitlines()[-1]) if login.returncode == 0 else {}
    step("sign-in and the household work on the copy", seen.get("households") == 1 and len(seen.get("members", [])) == 3,
         json.dumps(seen) if seen else login.stderr.strip()[-300:])

    if not args.keep:
        for db in (SRC, DST):
            _psql(args, "postgres", f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        dump.unlink(missing_ok=True)

    passed = sum(s["ok"] for s in steps)
    result = {"date": time.strftime("%Y-%m-%d %H:%M"), "postgres": _psql(args, "postgres", "SHOW server_version"),
              "revision": head, "tables": len(before["counts"]), "rows": rows, "dump_seconds": round(dump_s, 2),
              "restore_seconds": round(restore_s, 2), "passed": passed, "steps": steps}
    (out / "drill.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    lines = [f"# Restore drill, {result['date']}", "",
             f"PostgreSQL {result['postgres']}, revision {head}, {result['tables']} tables, {rows} rows (synthetic). "
             f"Dump {result['dump_seconds']} s, restore {result['restore_seconds']} s. **{passed} / {len(steps)} passed.**", "",
             "| Step | Result | Note |", "|---|---|---|"]
    lines += [f"| {s['step']} | {'pass' if s['ok'] else '**FAIL**'} | {s['note']} |" for s in steps]
    (out / "drill.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{passed}/{len(steps)} passed. Report in {out}")
    return 0 if passed == len(steps) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--child", choices=["seed", "login"], help=argparse.SUPPRESS)
    ap.add_argument("--out", type=Path, default=Path("restore_drill_out"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=55432)
    ap.add_argument("--admin", default="spidy", help="a role that can create databases and run pg_dump")
    ap.add_argument("--owner", default="spidy_owner", help="the non-superuser that owns the tables")
    ap.add_argument("--pg-bin", default="C:/Program Files/PostgreSQL/17/bin")
    ap.add_argument("--keep", action="store_true", help="keep both databases and the dump")
    args = ap.parse_args()
    if args.child == "seed":
        asyncio.run(_seed())
        return 0
    if args.child == "login":
        asyncio.run(_login())
        return 0
    return drill(args)


if __name__ == "__main__":
    sys.exit(main())
