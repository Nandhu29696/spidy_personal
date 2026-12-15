"""A data key that loses a race, or that was made in a rolled-back transaction,
must never seal a value: nobody could open it again (audit F1 and F2)."""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models.compliance import FamilyGroup
from app.db.models.user import User
from app.db.models.voice import VoiceKey
from app.security import fieldcrypt
from app.voice.store import open_sealed, voice_dek
from app.voice.store import seal as seal_object

FIELD = "members.phone"


@pytest_asyncio.fixture
async def maker(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'keys.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
    await engine.dispose()


async def _household(maker) -> tuple[uuid.UUID, uuid.UUID]:
    async with maker() as db:
        user = User(email=f"{uuid.uuid4().hex}@example.com")
        db.add(user)
        await db.flush()
        home = FamilyGroup(owner_user_id=user.id, name="Synthetic")
        db.add(home)
        await db.commit()
        return user.id, home.id


async def test_two_requests_that_make_the_first_key_share_one(maker) -> None:
    _, hid = await _household(maker)
    async with maker() as a, maker() as b:
        # Both requests have loaded the household and seen no key. The references are kept on purpose.
        loaded = [await a.get(FamilyGroup, hid), await b.get(FamilyGroup, hid)]
        await a.commit()
        await b.commit()
        assert all(h.dek_wrapped is None for h in loaded)
        first = await fieldcrypt.seal(a, hid, FIELD, "from A")
        await a.commit()
        second = await fieldcrypt.seal(b, hid, FIELD, "from B")
        await b.commit()
        assert loaded[0].dek_wrapped is not None
    async with maker() as db:
        assert await fieldcrypt.unseal(db, hid, FIELD, first) == "from A"
        assert await fieldcrypt.unseal(db, hid, FIELD, second) == "from B"


async def test_the_second_write_changes_nothing_even_after_reading_no_key(maker, monkeypatch) -> None:
    """The other request commits between this one's read and its write."""
    _, hid = await _household(maker)
    sealed = {}
    async with maker() as other, maker() as db:
        execute = db.execute

        async def execute_after_the_other(statement, *args, **kwargs):
            if statement.is_update and not sealed:
                sealed["other"] = None
                sealed["other"] = await fieldcrypt.seal(other, hid, FIELD, "theirs")
                await other.commit()
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", execute_after_the_other)
        mine = await fieldcrypt.seal(db, hid, FIELD, "mine")
        await db.commit()
    async with maker() as db:
        assert await fieldcrypt.unseal(db, hid, FIELD, sealed["other"]) == "theirs"
        assert await fieldcrypt.unseal(db, hid, FIELD, mine) == "mine"


@pytest.mark.parametrize("end", ["rollback", "close", "savepoint"])
async def test_a_key_from_an_undone_transaction_is_forgotten(maker, end) -> None:
    uid, hid = await _household(maker)
    async with maker() as db:
        kept = await db.get(FamilyGroup, hid)  # stays in the session throughout
        if end == "savepoint":
            savepoint = await db.begin_nested()
        await fieldcrypt.household_dek(db, hid)
        await voice_dek(db, uid)
        if end == "savepoint":
            await savepoint.rollback()
        else:
            await getattr(db, end)()
        assert not any(db.info.get(name) for name in fieldcrypt.KEY_CACHES)

        blob = await fieldcrypt.seal(db, hid, FIELD, "kept")
        audio = seal_object(await voice_dek(db, uid), "voice/x", b"audio")
        await db.commit()
        assert kept is not None
    async with maker() as db:
        assert await fieldcrypt.unseal(db, hid, FIELD, blob) == "kept"
        assert open_sealed(await voice_dek(db, uid), "voice/x", audio) == b"audio"


async def test_two_requests_that_make_the_first_voice_key_share_one(maker, monkeypatch) -> None:
    uid, _ = await _household(maker)
    other_key = {}
    async with maker() as other, maker() as db:
        execute = db.execute

        async def execute_after_the_other(statement, *args, **kwargs):
            if statement.is_insert and not other_key:
                other_key["dek"] = None
                other_key["dek"] = await voice_dek(other, uid)
                await other.commit()
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", execute_after_the_other)
        assert await voice_dek(db, uid) == other_key["dek"]
        await db.commit()
        assert await db.scalar(select(func.count()).select_from(VoiceKey)) == 1


async def test_a_household_that_is_not_there_has_no_key(maker) -> None:
    async with maker() as db:
        with pytest.raises(LookupError):
            await fieldcrypt.household_dek(db, uuid.uuid4())
