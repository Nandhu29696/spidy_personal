"""The four device columns sign-in needs (blueprint §12.7; ADR 0020).

The separate sign-in role may read only `id`, `user_id`, `identity_pubkey`
and `revoked_at` from `devices`, so every lookup that runs as that role (the
device-signature check, login and refresh) selects just these columns instead
of loading the whole row. Signed routes get a `DeviceKey`, not the ORM row;
they use only its `id` and `user_id`.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.device import Device


@dataclass(frozen=True)
class DeviceKey:
    id: uuid.UUID
    user_id: uuid.UUID
    identity_pubkey: str
    revoked_at: datetime | None

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None


async def device_key(db: AsyncSession, device_id: uuid.UUID) -> DeviceKey | None:
    row = (await db.execute(
        select(Device.id, Device.user_id, Device.identity_pubkey, Device.revoked_at).where(Device.id == device_id)
    )).first()
    return DeviceKey(*row) if row else None
