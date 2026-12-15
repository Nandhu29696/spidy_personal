import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IdempotencyKey(Base):
    """A side-effecting request's `Idempotency-Key` (blueprint §12.3, §14.5; ADR 0011).

    Keyed by (user, key, method, path). `request_hash` is SHA-256 of the method,
    path, query and body. While the request runs, `response_status` is NULL; a
    second request with the same key then gets 409. Only 2xx responses are kept,
    so a failed request can be retried with the same key.

    `response_body` is AES-256-GCM ciphertext (`app/core/idempotency.py`), not
    jsonb as in the §12.3 DDL: a stored response can hold a decrypted document
    number, and DC2 values are never kept in plaintext (ADR 0010).
    """

    __tablename__ = "idempotency_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    method: Mapped[str] = mapped_column(String(8), primary_key=True)
    path: Mapped[str] = mapped_column(String(512), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    response_body: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
