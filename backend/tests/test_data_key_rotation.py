"""SPIDY_DATA_KEY backup and rotation (ADR 0026). Synthetic data and test keys only."""

import io
import re
import uuid
from contextlib import asynccontextmanager

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select

from app.core.config import Settings, check_data_key
from app.db.models.compliance import Document, FamilyGroup, FamilyMember
from app.ops.data_key import run
from app.security import fieldcrypt
from app.security.fieldcrypt import DataKeyUnavailable, KeyRing, LocalKeyProvider
from tests.test_household import _owner

KEY_A = "test-only-key-A-" + "a" * 32
KEY_B = "test-only-key-B-" + "b" * 32
PHONE = "+971 50 765 4321"
A, B = LocalKeyProvider(KEY_A), LocalKeyProvider(KEY_B)


def _factory(db_session):
    @asynccontextmanager
    async def factory():
        yield db_session  # the test's one in-memory session, as in conftest
    return factory


async def _cli(db_session, *argv, ring: KeyRing, stdin=None) -> tuple[int, str]:
    lines: list[str] = []
    code = await run(list(argv), factory=_factory(db_session), ring=ring, stdin=stdin or io.StringIO(""),
                     out=lines.append)
    return code, "\n".join(lines)


def _use(monkeypatch, ring: KeyRing) -> None:
    """What the API runs with: the same as setting SPIDY_DATA_KEY (and _PREVIOUS)."""
    monkeypatch.setattr(fieldcrypt, "key_ring", lambda: ring)


async def _households(client, db_session, monkeypatch, ring: KeyRing):
    """Two seeded households (synthetic), with a phone saved on one member each."""
    _use(monkeypatch, ring)
    owners = [await _owner(client, f"rot{i}-{uuid.uuid4().hex[:6]}@example.com") for i in range(2)]
    for me in owners:
        member = (await me.get(me.h("/members"))).json()[0]
        assert (await me.send("PATCH", me.h(f"/members/{member['id']}"), {"phone": PHONE})).status_code == 200
    db_session.info.pop("fieldcrypt.deks", None)
    return owners


async def _seen(me) -> dict:
    """Every number and phone the owner can read through the API."""
    docs = (await me.get(me.h("/documents"))).json()
    numbers = {d["id"]: (await me.get(me.h(f"/documents/{d['id']}"))).json().get("number") for d in docs}
    phones = {m["id"]: m.get("phone") for m in (await me.get(me.h("/members"))).json()}
    return {"numbers": numbers, "phones": phones}


async def _rows(db_session, hid: str):
    household = (await db_session.scalars(select(FamilyGroup).where(FamilyGroup.id == uuid.UUID(hid))
                                          .execution_options(populate_existing=True))).one()
    docs = (await db_session.scalars(select(Document).where(Document.tenant_id == household.id)
                                     .execution_options(populate_existing=True))).all()
    return household, docs


def test_key_ids_are_stable_and_reveal_nothing() -> None:
    assert re.fullmatch(r"local-[0-9a-f]{12}", A.key_version)
    assert LocalKeyProvider(KEY_A).key_version == A.key_version != B.key_version
    assert KEY_A not in A.key_version and "a" * 12 not in A.key_version


def test_the_ring_opens_what_the_previous_key_wrapped() -> None:
    hid, dek = uuid.uuid4(), bytes(range(32))
    by_a = A.wrap(dek, hid)
    both = KeyRing(B, (A,))
    assert both.unwrap(by_a, hid, A.key_version) == (dek, A)
    assert both.unwrap(by_a, hid, fieldcrypt.LEGACY_KEY_VERSION) == (dek, A)  # written before key ids existed
    with pytest.raises(DataKeyUnavailable):
        KeyRing(B).unwrap(by_a, hid, A.key_version)  # the previous key removed too soon
    with pytest.raises(DataKeyUnavailable):
        both.unwrap(by_a, hid, B.key_version)  # a known label is trusted: no other key is tried
    with pytest.raises(DataKeyUnavailable):
        both.unwrap(by_a, uuid.uuid4(), A.key_version)  # still bound to its household
    sealed = A.seal_record(b"stored response", b"aad")
    assert both.open_record(sealed, b"aad") == b"stored response"
    with pytest.raises(InvalidTag):
        KeyRing(B).open_record(sealed, b"aad")
    assert KeyRing(A, (A,)).previous == ()  # the same key twice is one key


def test_settings_refuse_a_wrong_previous_key() -> None:
    with pytest.raises(RuntimeError):
        check_data_key(Settings(data_key=KEY_A, data_key_previous=KEY_A, _env_file=None))
    with pytest.raises(RuntimeError):
        check_data_key(Settings(environment="production", data_key=KEY_B, data_key_previous="short", _env_file=None))
    check_data_key(Settings(environment="production", data_key=KEY_B, data_key_previous=KEY_A, _env_file=None))
    check_data_key(Settings(data_key=KEY_B, data_key_previous="", _env_file=None))  # empty means unset


async def test_a_rotation_from_start_to_finish(client, db_session, monkeypatch) -> None:
    owners = await _households(client, db_session, monkeypatch, KeyRing(A))
    before = [await _seen(me) for me in owners]
    assert all(PHONE in seen["phones"].values() and any(seen["numbers"].values()) for seen in before)
    # One household as stored before key ids existed (ADR 0010).
    legacy, _ = await _rows(db_session, owners[1].hid)
    legacy.dek_key_version = fieldcrypt.LEGACY_KEY_VERSION
    await db_session.commit()

    code, text = await _cli(db_session, "verify", ring=KeyRing(A))
    assert code == 0 and "Opened with the current key: 2; with the previous key: 0" in text, text

    # Step 1: the app now runs with the new key current and the old one previous. Nothing is unreadable.
    both = KeyRing(B, (A,))
    _use(monkeypatch, both)
    db_session.info.pop("fieldcrypt.deks", None)
    assert [await _seen(me) for me in owners] == before
    code, text = await _cli(db_session, "verify", ring=both)
    assert code == 0 and "still on the previous key: run rotate --apply" in text, text

    # Step 2: a dry run writes nothing.
    wrapped = {me.hid: (await _rows(db_session, me.hid))[0].dek_wrapped for me in owners}
    code, text = await _cli(db_session, "rotate", ring=both)
    assert code == 0 and "Dry run" in text and "Data keys re-wrapped: 2" in text, text
    assert {me.hid: (await _rows(db_session, me.hid))[0].dek_wrapped for me in owners} == wrapped

    # Step 3: apply. Every data key is re-wrapped under B, lookup hashes are B's, values unchanged.
    code, text = await _cli(db_session, "rotate", "--apply", "--batch", "1", ring=both)
    assert code == 0 and "Data keys re-wrapped: 2" in text and "lookup hashes recomputed:" in text, text
    assert "Keep SPIDY_DATA_KEY_PREVIOUS for 24 hours" in text
    for me in owners:
        household, docs = await _rows(db_session, me.hid)
        assert household.dek_key_version == B.key_version and household.dek_wrapped != wrapped[me.hid]
        dek = B.unwrap(household.dek_wrapped, household.id)
        for doc in docs:
            if doc.number_enc:
                number = fieldcrypt.decrypt_with(dek, household.id, "documents.number", doc.number_enc)
                assert doc.number_hmac == fieldcrypt.lookup_hash(household.id, number, B)
    code, text = await _cli(db_session, "rotate", "--apply", ring=both)
    assert code == 0 and "re-wrapped" not in text, text  # a second run has nothing to do

    # Step 4: the previous key is removed. Everything still reads.
    _use(monkeypatch, KeyRing(B))
    db_session.info.pop("fieldcrypt.deks", None)
    assert [await _seen(me) for me in owners] == before
    code, text = await _cli(db_session, "verify", ring=KeyRing(B))
    assert code == 0 and "Opened with the current key: 2; with the previous key: 0" in text, text

    # The backup check: the old key no longer opens anything; the new one opens all.
    code, old = await _cli(db_session, "check-backup", ring=KeyRing(B), stdin=io.StringIO(KEY_A + "\n"))
    assert code == 1 and "does NOT open" in old and owners[0].hid in old, old
    code, new = await _cli(db_session, "check-backup", ring=KeyRing(B), stdin=io.StringIO(KEY_B + "\n"))
    assert code == 0 and "This key opens every household's data key" in new, new

    # Nothing secret was ever printed.
    printed = "\n".join([text, old, new])
    numbers = [n for seen in before for n in seen["numbers"].values() if n]
    for secret in (KEY_A, KEY_B, PHONE, *numbers):
        assert secret not in printed


async def test_new_data_keys_need_the_app_stopped(client, db_session, monkeypatch) -> None:
    owners = await _households(client, db_session, monkeypatch, KeyRing(A))
    before = [await _seen(me) for me in owners]
    old_deks = {}
    for me in owners:
        household, _ = await _rows(db_session, me.hid)
        old_deks[me.hid] = A.unwrap(household.dek_wrapped, household.id)

    code, text = await _cli(db_session, "rotate", "--apply", "--new-deks", ring=KeyRing(B, (A,)))
    assert code == 2 and "stop the API and the worker first" in text

    code, text = await _cli(db_session, "rotate", "--apply", "--new-deks", "--app-stopped", ring=KeyRing(B, (A,)))
    assert code == 0 and "new data keys: 2" in text, text
    for me in owners:
        household, _ = await _rows(db_session, me.hid)
        assert B.unwrap(household.dek_wrapped, household.id) != old_deks[me.hid]
        member = (await db_session.scalars(select(FamilyMember).where(
            FamilyMember.tenant_id == household.id, FamilyMember.phone_enc.is_not(None))
            .execution_options(populate_existing=True))).first()
        with pytest.raises(InvalidTag):  # the old data key no longer opens anything
            fieldcrypt.decrypt_with(old_deks[me.hid], household.id, "members.phone", member.phone_enc)
    _use(monkeypatch, KeyRing(B))
    db_session.info.pop("fieldcrypt.deks", None)
    assert [await _seen(me) for me in owners] == before


async def test_a_damaged_household_is_reported_and_left_alone(client, db_session, monkeypatch) -> None:
    owners = await _households(client, db_session, monkeypatch, KeyRing(A))
    broken, _ = await _rows(db_session, owners[0].hid)
    member = (await db_session.scalars(select(FamilyMember).where(
        FamilyMember.tenant_id == broken.id, FamilyMember.phone_enc.is_not(None)))).first()
    member.phone_enc = member.phone_enc[:-1] + bytes([member.phone_enc[-1] ^ 1])
    await db_session.commit()
    wrapped, broken_id = broken.dek_wrapped, broken.id

    code, text = await _cli(db_session, "rotate", "--apply", ring=KeyRing(B, (A,)))
    assert code == 1 and f"FAILED household {broken_id}" in text and "Data keys re-wrapped: 1" in text, text
    broken, _ = await _rows(db_session, owners[0].hid)
    assert broken.dek_wrapped == wrapped and broken.dek_key_version == A.key_version  # untouched
    other, _ = await _rows(db_session, owners[1].hid)
    assert other.dek_key_version == B.key_version
    code, text = await _cli(db_session, "verify", ring=KeyRing(B, (A,)))
    assert code == 1 and f"FAILED household {broken_id}" in text


async def test_fingerprint_and_usage(db_session) -> None:
    code, text = await _cli(db_session, "fingerprint", ring=KeyRing(B, (A,)))
    assert code == 0 and text == f"SPIDY_DATA_KEY: {B.key_version}\nSPIDY_DATA_KEY_PREVIOUS: {A.key_version}"
    assert (await _cli(db_session, "verify", "--batch", "0", ring=KeyRing(A)))[0] == 2
    assert (await _cli(db_session, "check-backup", ring=KeyRing(A)))[0] == 2  # no key given
    assert (await _cli(db_session, "shred", ring=KeyRing(A)))[0] == 2
