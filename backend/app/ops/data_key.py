"""`python -m app.ops.data_key`: back up, check and rotate SPIDY_DATA_KEY (ADR 0026).

Commands:
  fingerprint     Show the key id of SPIDY_DATA_KEY, and of SPIDY_DATA_KEY_PREVIOUS if set.
  verify          Read only. Every household's data key opens, and every encrypted field
                  decrypts. Also says how many households are still on the previous key.
  check-backup    Read a key on standard input (hidden when typed) and say whether it opens
                  every household's data key: the test of a backup or a restore.
  rotate          Re-wrap each household's data key under SPIDY_DATA_KEY and recompute the
                  document lookup hashes. A dry run unless --apply is given.
                  --new-deks also gives each household a new data key and re-encrypts its
                  fields (after a suspected leak). It needs --app-stopped: a request in flight
                  could otherwise write with the old data key.

Rules:
- **Nothing secret is printed.** It never prints a key, a data key or a decrypted value. Households
  are named by id.
- **Run it as the table owner.** On PostgreSQL it must run as the role that owns the household tables
  (SPIDY_OPS_DATABASE_URL, else SPIDY_DATABASE_URL), because the tables have FORCE ROW LEVEL
  SECURITY.
- **How it reaches every household.** It lifts FORCE on `family_groups`, `family_members`,
  `documents` and `voice_keys` inside each of its own transactions and puts it back before the transaction ends,
  as migration 0005 does. Other sessions wait on those tables for the length of one batch. After
  each batch it checks that FORCE is on again.
- **A household that fails a check is left unchanged.**
- **Voice keys (ADR 0041).** Each user's voice data key is checked and, by `rotate`, re-wrapped
  too. `--new-deks` leaves voice keys as they are.

Exit status: 0 when every check passes, 1 when something failed, 2 for a usage error.
"""

import argparse
import asyncio
import getpass
import sys
import uuid
from collections import Counter
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.compliance import Document, FamilyGroup, FamilyMember
from app.db.models.voice import VoiceKey
from app.security import fieldcrypt
from app.security.fieldcrypt import VOICE_DEK, DataKeyUnavailable, KeyRing, LocalKeyProvider

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
TABLES = ("family_groups", "family_members", "documents", "voice_keys")
DOC_FIELD, PHONE_FIELD = "documents.number", "members.phone"  # the associated-data names in app/household/sensitive.py
CACHE = "fieldcrypt.deks"


class OpsError(Exception):
    """Stops the run; the message says what to do."""


@dataclass
class Report:
    households: int = 0
    without_key: int = 0
    opened_by: Counter = field(default_factory=Counter)  # "current" | "previous"
    stored_versions: Counter = field(default_factory=Counter)
    fields: int = 0
    rewrapped: int = 0
    rekeyed: int = 0
    rehashed: int = 0
    voice_keys: int = 0
    voice_rewrapped: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    @property
    def voice_failures(self) -> int:
        return sum(1 for line in self.failures if line.startswith("voice key"))

    def lines(self) -> list[str]:
        out = [
            f"Households: {self.households} ({self.without_key} have no data key yet: nothing encrypted)",
            "Stored key versions: " + (", ".join(f"{v} ({n})" for v, n in sorted(self.stored_versions.items())) or "none"),
        ]
        if self.opened_by:
            out.append(f"Opened with the current key: {self.opened_by['current']}; "
                       f"with the previous key: {self.opened_by['previous']}")
        out.append(f"Encrypted fields checked: {self.fields}")
        if self.rewrapped or self.rekeyed or self.rehashed:
            out.append(f"Data keys re-wrapped: {self.rewrapped}; new data keys: {self.rekeyed}; "
                       f"lookup hashes recomputed: {self.rehashed}")
        out.append(f"Voice data keys opened: {self.voice_keys - self.voice_failures}"
                   + (f"; re-wrapped: {self.voice_rewrapped}" if self.voice_rewrapped else ""))
        out.extend(f"FAILED {line}" for line in self.failures)
        return out


async def _force(db: AsyncSession, on: bool) -> None:
    for table in TABLES:
        try:
            await db.execute(text(f"ALTER TABLE {table} {'' if on else 'NO '}FORCE ROW LEVEL SECURITY"))
        except DBAPIError as exc:
            raise OpsError(
                f"Could not change row-level security on {table}: run this as the role that owns the "
                "household tables (set SPIDY_OPS_DATABASE_URL to the migration role's connection)"
            ) from exc


async def _check_forced(factory: SessionFactory) -> None:
    async with factory() as db:
        rows = (await db.execute(text(
            "SELECT relname FROM pg_class WHERE oid IN ("
            + ", ".join(f"to_regclass('{t}')" for t in TABLES) + ") AND NOT relforcerowsecurity"))).scalars().all()
        await db.rollback()
    if rows:
        raise OpsError("FORCE ROW LEVEL SECURITY is off on " + ", ".join(rows)
                       + ": turn it back on now (ALTER TABLE ... FORCE ROW LEVEL SECURITY)")


@asynccontextmanager
async def _every_household(factory: SessionFactory, *, write: bool):
    """One transaction that can see every household. Commits only when `write`."""
    async with factory() as db:
        postgres = db.get_bind().dialect.name == "postgresql"
        db.info.pop(CACHE, None)
        try:
            if postgres:
                await _force(db, False)
            yield db
            if postgres:
                await _force(db, True)
            if write:
                await db.commit()
            else:
                await db.rollback()
        except BaseException:
            await db.rollback()
            raise
        finally:
            db.info.pop(CACHE, None)
    if postgres:
        await _check_forced(factory)


async def _each_batch(factory: SessionFactory, batch: int, *, write: bool, step) -> None:
    """Calls `await step(session, households)` for each batch of households, in id order,
    each batch in its own transaction (committed only when `write`)."""
    after: uuid.UUID | None = None
    while True:
        async with _every_household(factory, write=write) as db:
            query = select(FamilyGroup).order_by(FamilyGroup.id).limit(batch)
            if after is not None:
                query = query.where(FamilyGroup.id > after)
            if write:
                query = query.with_for_update()
            households = (await db.scalars(query.execution_options(populate_existing=True))).all()
            if not households:
                return
            await step(db, households)
            after = households[-1].id


async def _fields(db: AsyncSession, household_id: uuid.UUID, lock: bool):
    docs = select(Document).where(Document.tenant_id == household_id, Document.number_enc.is_not(None))
    members = select(FamilyMember).where(FamilyMember.tenant_id == household_id, FamilyMember.phone_enc.is_not(None))
    if lock:
        docs, members = docs.with_for_update(), members.with_for_update()
    opts = {"populate_existing": True}
    return (await db.scalars(docs.execution_options(**opts))).all(), (await db.scalars(members.execution_options(**opts))).all()


async def _open(db: AsyncSession, household: FamilyGroup, ring: KeyRing, report: Report, *, lock: bool):
    """The household's data key, the provider that opened it and its decrypted fields; None on failure."""
    report.households += 1
    if household.dek_wrapped is None:
        report.without_key += 1
        return None
    report.stored_versions[household.dek_key_version or "none"] += 1
    try:
        dek, provider = ring.unwrap(household.dek_wrapped, household.id, household.dek_key_version)
    except DataKeyUnavailable:
        report.failures.append(f"household {household.id}: no configured key opens its data key "
                               f"(stored version {household.dek_key_version})")
        return None
    report.opened_by["current" if provider is ring.current else "previous"] += 1
    docs, members = await _fields(db, household.id, lock)
    values: dict[tuple[str, uuid.UUID], str] = {}
    try:
        for doc in docs:
            values[("doc", doc.id)] = fieldcrypt.decrypt_with(dek, household.id, DOC_FIELD, doc.number_enc)
        for member in members:
            values[("member", member.id)] = fieldcrypt.decrypt_with(dek, household.id, PHONE_FIELD, member.phone_enc)
    except (InvalidTag, ValueError):
        report.failures.append(f"household {household.id}: an encrypted field does not decrypt with its data key")
        return None
    report.fields += len(values)
    return dek, provider, docs, members, values


async def _voice_keys(factory: SessionFactory, ring: KeyRing, report: Report, *, write: bool, rewrap: bool) -> None:
    """Each user's voice data key (ADR 0041): it must open, and `rewrap` moves it onto the current key.
    `--new-deks` does not change voice keys: their objects are files, which would need re-encrypting.
    The objects themselves are not opened here; the key that seals them is."""
    async with _every_household(factory, write=write) as db:
        query = select(VoiceKey).order_by(VoiceKey.user_id)
        if write:
            query = query.with_for_update()
        for row in (await db.scalars(query.execution_options(populate_existing=True))).all():
            report.voice_keys += 1
            try:
                dek, provider = ring.unwrap(row.dek_wrapped, row.user_id, row.dek_key_version, VOICE_DEK)
            except DataKeyUnavailable:
                report.failures.append(f"voice key of user {row.user_id}: no configured key opens it "
                                       f"(stored version {row.dek_key_version})")
                continue
            if rewrap and (provider is not ring.current or row.dek_key_version != ring.current.key_version):
                row.dek_wrapped = ring.current.wrap(dek, row.user_id, VOICE_DEK)
                row.dek_key_version = ring.current.key_version
                report.voice_rewrapped += 1
        await db.flush()


async def verify(factory: SessionFactory, ring: KeyRing, *, batch: int = 100) -> Report:
    report = Report()

    async def step(db: AsyncSession, households) -> None:
        for household in households:
            await _open(db, household, ring, report, lock=False)

    await _each_batch(factory, batch, write=False, step=step)
    await _voice_keys(factory, ring, report, write=False, rewrap=False)
    return report


async def check_backup(factory: SessionFactory, candidate: LocalKeyProvider, *, batch: int = 100) -> Report:
    """Does this key, on its own, open every household's data key?"""
    report = Report()
    ring = KeyRing(candidate)

    async def step(_db: AsyncSession, households) -> None:
        for household in households:
            report.households += 1
            if household.dek_wrapped is None:
                report.without_key += 1
                continue
            report.stored_versions[household.dek_key_version or "none"] += 1
            try:
                ring.unwrap(household.dek_wrapped, household.id, household.dek_key_version)
                report.opened_by["current"] += 1
            except DataKeyUnavailable:
                report.failures.append(f"household {household.id}: this key does not open its data key "
                                       f"(stored version {household.dek_key_version})")

    await _each_batch(factory, batch, write=False, step=step)
    await _voice_keys(factory, ring, report, write=False, rewrap=False)
    return report


async def rotate(factory: SessionFactory, ring: KeyRing, *, apply: bool, new_deks: bool = False,
                 batch: int = 100) -> Report:
    """Bring every household onto the current key. Idempotent: a second run changes nothing
    (except with `new_deks`, which always issues new data keys)."""
    report = Report()
    current = ring.current

    async def step(db: AsyncSession, households) -> None:
        for household in households:
            opened = await _open(db, household, ring, report, lock=apply)
            if opened is None:
                continue
            dek, provider, docs, members, values = opened
            if not (new_deks or provider is not current or household.dek_key_version != current.key_version):
                continue
            target = AESGCM.generate_key(bit_length=256) if new_deks else dek
            if new_deks:
                for doc in docs:
                    doc.number_enc = fieldcrypt.encrypt_with(target, household.id, DOC_FIELD, values[("doc", doc.id)])
                for member in members:
                    member.phone_enc = fieldcrypt.encrypt_with(target, household.id, PHONE_FIELD,
                                                               values[("member", member.id)])
                report.rekeyed += 1
            household.dek_wrapped = current.wrap(target, household.id)
            household.dek_key_version = current.key_version
            report.rewrapped += 1
            for doc in docs:
                digest = fieldcrypt.lookup_hash(household.id, values[("doc", doc.id)], current)
                if doc.number_hmac != digest:
                    doc.number_hmac = digest
                    report.rehashed += 1
        await db.flush()

    await _each_batch(factory, batch, write=apply, step=step)
    await _voice_keys(factory, ring, report, write=apply, rewrap=True)
    return report


def _session_factory() -> tuple[SessionFactory, Callable]:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import get_settings

    settings = get_settings()
    engine = create_async_engine(settings.ops_database_url or settings.database_url, poolclass=NullPool,
                                 hide_parameters=True)
    return async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession), engine.dispose


def _read_key(stream=sys.stdin) -> str:
    key = getpass.getpass("Backed-up SPIDY_DATA_KEY: ") if stream.isatty() else stream.readline()
    return key.strip()


async def run(argv: list[str], *, factory: SessionFactory | None = None, ring: KeyRing | None = None,
              stdin=sys.stdin, out=print) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ops.data_key", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fingerprint")
    for name in ("verify", "check-backup", "rotate"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--batch", type=int, default=100)
    rot = sub.choices["rotate"]
    rot.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    rot.add_argument("--new-deks", action="store_true", help="also give every household a new data key")
    rot.add_argument("--app-stopped", action="store_true", help="confirm the API and worker are stopped")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0

    if args.command != "check-backup":  # a backup check needs only the key it is given
        ring = ring or fieldcrypt.key_ring()
    if args.command == "fingerprint":
        out(f"SPIDY_DATA_KEY: {ring.current.key_version}")
        for provider in ring.previous:
            out(f"SPIDY_DATA_KEY_PREVIOUS: {provider.key_version}")
        return 0
    if args.batch < 1:
        out("--batch must be 1 or more")
        return 2
    if args.command == "rotate" and args.new_deks and not args.app_stopped:
        out("--new-deks re-encrypts every field: stop the API and the worker first, then add --app-stopped")
        return 2

    dispose = None
    if factory is None:
        factory, dispose = _session_factory()
    try:
        if args.command == "verify":
            report = await verify(factory, ring, batch=args.batch)
            out(f"Current key: {ring.current.key_version}")
            for line in report.lines():
                out(line)
            if report.ok and report.opened_by["previous"]:
                out(f"{report.opened_by['previous']} household(s) still on the previous key: run rotate --apply")
        elif args.command == "check-backup":
            key = _read_key(stdin)
            if not key:
                out("No key given")
                return 2
            candidate = LocalKeyProvider(key)
            del key
            report = await check_backup(factory, candidate, batch=args.batch)
            out(f"Key given: {candidate.key_version}")
            for line in report.lines():
                out(line)
            out("This key opens every household's data key" if report.ok
                else "This key does NOT open every household's data key")
        else:
            report = await rotate(factory, ring, apply=args.apply, new_deks=args.new_deks, batch=args.batch)
            out(f"Current key: {ring.current.key_version}")
            for line in report.lines():
                out(line)
            if not args.apply:
                out("Dry run: nothing was written. Add --apply to write.")
            elif ring.previous:
                out("Keep SPIDY_DATA_KEY_PREVIOUS for 24 hours after this run (stored idempotent responses "
                    "sealed under it expire then), and keep its backup for as long as you keep database "
                    "backups taken before this run.")
    except OpsError as exc:
        out(f"Stopped: {exc}")
        return 1
    finally:
        if dispose is not None:
            await dispose()
    return 0 if report.ok else 1


def main() -> None:
    sys.exit(asyncio.run(run(sys.argv[1:])))


if __name__ == "__main__":
    main()
