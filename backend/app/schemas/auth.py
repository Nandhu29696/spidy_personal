import uuid

from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    device_id: uuid.UUID | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class GoogleOAuthRequest(BaseModel):
    # The authorization `code` the client obtained by driving Google's
    # consent screen itself (system browser / custom tab) — this backend
    # exchanges it server-to-server; the Google client secret never leaves
    # the backend (app/auth/oauth_google.py).
    code: str = Field(min_length=1)
    device_id: uuid.UUID | None = None


class TokenPair(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    status: str
    locale: str
    tier: str

    model_config = {"from_attributes": True}
