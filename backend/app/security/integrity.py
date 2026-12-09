"""App-integrity verification at device registration (§10.6, §10.7, §11.1).

Google Play Integrity (Android) / App Attest (iOS) verdicts are NOT
implemented here — a real implementation needs a Google Cloud service
account and project setup this scaffold doesn't have. `DevIntegrityVerifier`
exists only so the auth/device flow is exercisable end-to-end in local dev;
it must never be selected outside local development (enforced in
app/main.py at startup — see `assert_safe_for_environment`).
"""

from typing import Protocol

from app.core.config import get_settings


class IntegrityResult:
    def __init__(self, *, passed: bool, trust_level: str, summary: dict) -> None:
        self.passed = passed
        self.trust_level = trust_level
        self.summary = summary


class IntegrityVerifier(Protocol):
    async def verify(self, integrity_token: str | None) -> IntegrityResult: ...


class DevIntegrityVerifier:
    """LOCAL DEV ONLY. Accepts any non-empty token and marks the device
    "basic" trust; a missing token is accepted too but leaves trust
    "unverified" (§11.1: failed/absent integrity -> device limited to Level <= 1)."""

    async def verify(self, integrity_token: str | None) -> IntegrityResult:
        if integrity_token:
            return IntegrityResult(
                passed=True,
                trust_level="basic",
                summary={"verifier": "dev", "note": "accepted without real attestation check"},
            )
        return IntegrityResult(
            passed=False,
            trust_level="unverified",
            summary={"verifier": "dev", "note": "no integrity_token provided"},
        )


class PlayIntegrityVerifier:
    """Not implemented — needs Google Cloud Play Integrity API credentials.
    Tracked as a follow-up; do not select in any non-dev environment."""

    async def verify(self, integrity_token: str | None) -> IntegrityResult:
        raise NotImplementedError(
            "Play Integrity verification is not implemented yet. "
            "Configure SPIDY_INTEGRITY_VERIFIER=dev for local development."
        )


def get_integrity_verifier() -> IntegrityVerifier:
    settings = get_settings()
    if settings.integrity_verifier == "play_integrity":
        return PlayIntegrityVerifier()
    return DevIntegrityVerifier()
