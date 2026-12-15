"""envelope-encrypt DC2 fields (ADR 0010): document numbers and member phones.

Adds companies.dek_wrapped/dek_key_version, employee_documents.number_enc/
number_hmac/number_last4 and employees.phone_enc; encrypts every existing value
under its household's new data key; then drops the plaintext columns.

The key comes from SPIDY_DATA_KEY (app/security/fieldcrypt.py), as in the app.
If it is missing in production the app refuses to start, so this revision
never encrypts under the development placeholder there.

On PostgreSQL the three tables have FORCE ROW LEVEL SECURITY (0004), which
also applies to the owner running this migration and would hide every row.
The backfill lifts FORCE for the length of this transaction and restores it.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10 12:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("companies", "employees", "employee_documents")


def _uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _force(enabled: bool) -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"ALTER TABLE {table} {'' if enabled else 'NO '}FORCE ROW LEVEL SECURITY")


def _tables():
    companies = sa.table("companies", sa.column("id", sa.Uuid()), sa.column("dek_wrapped", sa.LargeBinary()),
                         sa.column("dek_key_version", sa.String()))
    employees = sa.table("employees", sa.column("id", sa.Uuid()), sa.column("company_id", sa.Uuid()),
                         sa.column("phone", sa.String()), sa.column("phone_enc", sa.LargeBinary()))
    documents = sa.table("employee_documents", sa.column("id", sa.Uuid()), sa.column("employee_id", sa.Uuid()),
                         sa.column("number", sa.String()), sa.column("number_enc", sa.LargeBinary()),
                         sa.column("number_hmac", sa.LargeBinary()), sa.column("number_last4", sa.String()))
    return companies, employees, documents


def _deks(bind, companies, create: bool) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from app.security.fieldcrypt import key_provider

    provider, deks = key_provider(), {}
    for row in bind.execute(sa.select(companies.c.id, companies.c.dek_wrapped)).fetchall():
        hid = _uuid(row.id)
        if row.dek_wrapped is not None:
            deks[hid] = provider.unwrap(bytes(row.dek_wrapped), hid)
        elif create:
            dek = AESGCM.generate_key(bit_length=256)
            bind.execute(companies.update().where(companies.c.id == row.id).values(
                dek_wrapped=provider.wrap(dek, hid), dek_key_version=provider.key_version))
            deks[hid] = dek
    return deks


def upgrade() -> None:
    op.add_column("companies", sa.Column("dek_wrapped", sa.LargeBinary(), nullable=True))
    op.add_column("companies", sa.Column("dek_key_version", sa.String(length=32), nullable=True))
    op.add_column("employees", sa.Column("phone_enc", sa.LargeBinary(), nullable=True))
    op.add_column("employee_documents", sa.Column("number_enc", sa.LargeBinary(), nullable=True))
    op.add_column("employee_documents", sa.Column("number_hmac", sa.LargeBinary(length=32), nullable=True))
    op.add_column("employee_documents", sa.Column("number_last4", sa.String(length=4), nullable=True))
    op.create_index(op.f("ix_employee_documents_number_hmac"), "employee_documents", ["number_hmac"], unique=False)

    from app.security.fieldcrypt import encrypt_with, last4, lookup_hash

    bind = op.get_bind()
    _force(False)
    companies, employees, documents = _tables()
    deks = _deks(bind, companies, create=True)
    for m in bind.execute(sa.select(employees.c.id, employees.c.company_id, employees.c.phone)
                          .where(employees.c.phone.isnot(None))).fetchall():
        hid = _uuid(m.company_id)
        if m.phone.strip():
            bind.execute(employees.update().where(employees.c.id == m.id).values(
                phone_enc=encrypt_with(deks[hid], hid, "members.phone", m.phone.strip())))
    rows = bind.execute(sa.select(documents.c.id, documents.c.number, employees.c.company_id)
                        .select_from(documents.join(employees, employees.c.id == documents.c.employee_id))
                        .where(documents.c.number.isnot(None))).fetchall()
    for d in rows:
        hid, number = _uuid(d.company_id), d.number.strip()
        if number:
            bind.execute(documents.update().where(documents.c.id == d.id).values(
                number_enc=encrypt_with(deks[hid], hid, "documents.number", number),
                number_hmac=lookup_hash(hid, number), number_last4=last4(number)))
    _force(True)

    with op.batch_alter_table("employee_documents") as batch_op:
        batch_op.drop_column("number")
    with op.batch_alter_table("employees") as batch_op:
        batch_op.drop_column("phone")


def downgrade() -> None:
    # Decrypts back into plaintext columns. Needs the same SPIDY_DATA_KEY.
    op.add_column("employee_documents", sa.Column("number", sa.String(length=64), nullable=True))
    op.add_column("employees", sa.Column("phone", sa.String(length=32), nullable=True))

    from app.security.fieldcrypt import decrypt_with

    bind = op.get_bind()
    _force(False)
    companies, employees, documents = _tables()
    deks = _deks(bind, companies, create=False)
    for m in bind.execute(sa.select(employees.c.id, employees.c.company_id, employees.c.phone_enc)
                          .where(employees.c.phone_enc.isnot(None))).fetchall():
        hid = _uuid(m.company_id)
        bind.execute(employees.update().where(employees.c.id == m.id).values(
            phone=decrypt_with(deks[hid], hid, "members.phone", bytes(m.phone_enc))))
    rows = bind.execute(sa.select(documents.c.id, documents.c.number_enc, employees.c.company_id)
                        .select_from(documents.join(employees, employees.c.id == documents.c.employee_id))
                        .where(documents.c.number_enc.isnot(None))).fetchall()
    for d in rows:
        hid = _uuid(d.company_id)
        bind.execute(documents.update().where(documents.c.id == d.id).values(
            number=decrypt_with(deks[hid], hid, "documents.number", bytes(d.number_enc))))
    _force(True)

    op.drop_index(op.f("ix_employee_documents_number_hmac"), table_name="employee_documents")
    with op.batch_alter_table("employee_documents") as batch_op:
        batch_op.drop_column("number_last4")
        batch_op.drop_column("number_hmac")
        batch_op.drop_column("number_enc")
    with op.batch_alter_table("employees") as batch_op:
        batch_op.drop_column("phone_enc")
    with op.batch_alter_table("companies") as batch_op:
        batch_op.drop_column("dek_key_version")
        batch_op.drop_column("dek_wrapped")
