import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class DeviceRegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    platform: str = Field(pattern="^(android|ios|desktop|web)$")
    model: str | None = None
    os_version: str | None = None
    identity_pubkey: str = Field(min_length=1, max_length=4096)
    confirm_pubkey: str | None = Field(default=None, max_length=4096)
    # Attestation/integrity token from Play Integrity (Android) / App Attest (iOS).
    # Verified via the pluggable IntegrityVerifier (§11.1) — see app/security/integrity.py.
    integrity_token: str | None = None


class DeviceIntegrityRequest(BaseModel):
    integrity_token: str = Field(min_length=1)


class DeviceOut(BaseModel):
    id: uuid.UUID
    name: str
    platform: str
    model: str | None
    os_version: str | None
    trust_level: str
    integrity_last_ok_at: datetime | None
    created_at: datetime
    last_seen_at: datetime | None
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


class DeviceRegisterResponse(BaseModel):
    device: DeviceOut
    refresh_token: str
    access_token: str
    token_type: str = "bearer"
    expires_in: int
