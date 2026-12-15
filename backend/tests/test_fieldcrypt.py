"""DC2 envelope encryption (ADR 0010): document numbers and member phones are
never stored in plaintext; the API still shows them to the owner. Synthetic data."""

import uuid

import pytest
from cryptography.exceptions import InvalidTag
from httpx import AsyncClient
from sqlalchemy import select, text

from app.core.config import Settings, check_data_key
from app.db.base import Base
from app.db.models.compliance import FamilyGroup, Document
from app.security import fieldcrypt
from tests.test_household import _owner

PASSPORT = "N 1234-5678"
PHONE = "+971 50 123 4567"


def test_ciphertext_is_bound_to_household_and_field() -> None:
    dek = bytes(range(32))
    h1, h2 = uuid.uuid4(), uuid.uuid4()
    blob = fieldcrypt.encrypt_with(dek, h1, "documents.number", PASSPORT)
    assert PASSPORT.encode() not in blob
    assert fieldcrypt.decrypt_with(dek, h1, "documents.number", blob) == PASSPORT
    with pytest.raises(InvalidTag):
        fieldcrypt.decrypt_with(dek, h2, "documents.number", blob)  # copied into another household
    with pytest.raises(InvalidTag):
        fieldcrypt.decrypt_with(dek, h1, "members.phone", blob)  # copied into another column
    assert fieldcrypt.encrypt_with(dek, h1, "documents.number", PASSPORT) != blob  # fresh nonce each time


def test_lookup_hash_is_per_household_and_normalised() -> None:
    h1, h2 = uuid.uuid4(), uuid.uuid4()
    assert fieldcrypt.lookup_hash(h1, "n12345678") == fieldcrypt.lookup_hash(h1, PASSPORT)
    assert fieldcrypt.lookup_hash(h1, PASSPORT) != fieldcrypt.lookup_hash(h2, PASSPORT)
    assert fieldcrypt.last4(PASSPORT) == "5678"


def test_wrapped_key_needs_the_master_secret() -> None:
    hid = uuid.uuid4()
    one = fieldcrypt.LocalKeyProvider("a" * 40)
    dek = bytes(32)
    wrapped = one.wrap(dek, hid)
    assert dek not in wrapped and one.unwrap(wrapped, hid) == dek
    with pytest.raises(InvalidTag):
        fieldcrypt.LocalKeyProvider("b" * 40).unwrap(wrapped, hid)
    with pytest.raises(InvalidTag):
        one.unwrap(wrapped, uuid.uuid4())


def test_production_refuses_the_placeholder_data_key() -> None:
    with pytest.raises(RuntimeError):
        check_data_key(Settings(environment="production", _env_file=None))
    check_data_key(Settings(environment="production", data_key="k" * 40, _env_file=None))
    check_data_key(Settings(_env_file=None))  # dev is allowed


async def test_numbers_and_phones_are_encrypted_at_rest_but_shown_to_the_owner(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "crypt1@example.com")
    lina = next(m for m in (await me.get(me.h("/members"))).json() if m["full_name"] == "Lina Haddad")

    # Save a document and a member phone through the API.
    saved = await me.send("POST", "/api/v1/compliance/documents", {
        "member_id": lina["id"], "doc_type": "passport", "number": PASSPORT, "expiry_date": "2030-01-31"})
    assert saved.status_code in (200, 201), saved.text
    doc_id = saved.json()["document_id"]
    assert (await me.send("PATCH", me.h(f"/members/{lina['id']}"), {"phone": PHONE})).status_code == 200

    # The owner sees them: last 4 in the list, the full number on the detail view, the phone on the member.
    listed = next(d for d in (await me.get(me.h("/documents"))).json() if d["id"] == doc_id)
    assert listed["number_last4"] == "5678" and "number" not in listed
    assert (await me.get(me.h(f"/documents/{doc_id}"))).json()["number"] == PASSPORT
    assert next(m for m in (await me.get(me.h("/members"))).json() if m["id"] == lina["id"])["phone"] == PHONE

    # Editing the number re-encrypts it.
    edited = await me.send("PATCH", me.h(f"/documents/{doc_id}"), {"number": "X9990001"})
    assert edited.json()["number"] == "X9990001" and edited.json()["number_last4"] == "0001"

    # The row holds ciphertext, a keyed hash and the last 4, and the household a wrapped key.
    row = await db_session.get(Document, uuid.UUID(doc_id))
    await db_session.refresh(row)
    assert row.number_enc and b"X9990001" not in row.number_enc and len(row.number_hmac) == 32
    household = await db_session.get(FamilyGroup, uuid.UUID(me.hid))
    assert household.dek_wrapped and household.dek_key_version == fieldcrypt.key_provider().key_version

    # A dump of every column of every table holds none of the plaintext values,
    # including the seeded synthetic numbers.
    secrets = [b"X9990001", b"N 1234-5678", b"N1234", b"+971 50 123 4567", b"DEMO-PA-"]
    for table in Base.metadata.sorted_tables:
        for values in (await db_session.execute(text(f"SELECT * FROM {table.name}"))).all():
            for value in values:
                raw = value if isinstance(value, bytes) else str(value).encode()
                assert not any(s in raw for s in secrets), (table.name, value)

    # The export the owner approves holds the decrypted values.
    from app.household.service import build_export

    user_id = household.owner_user_id
    export = await build_export(db_session, user_id)
    lina_out = next(m for m in export["members"] if m["id"] == lina["id"])
    assert lina_out["phone"] == PHONE and any(d["number"] == "X9990001" for d in lina_out["documents"])


async def test_each_household_has_its_own_data_key(client: AsyncClient, db_session) -> None:
    a = await _owner(client, "crypt2@example.com")
    b = await _owner(client, "crypt3@example.com")
    keys = (await db_session.scalars(select(FamilyGroup.dek_wrapped).where(
        FamilyGroup.id.in_([uuid.UUID(a.hid), uuid.UUID(b.hid)])))).all()
    assert len(set(keys)) == 2
    da = await fieldcrypt.household_dek(db_session, uuid.UUID(a.hid))
    db_session.info.pop("fieldcrypt.deks", None)
    dbk = await fieldcrypt.household_dek(db_session, uuid.UUID(b.hid))
    assert da != dbk
