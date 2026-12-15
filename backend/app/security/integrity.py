"""App-integrity verification at device registration (§10.6, §10.7, §11.1).

Google Play Integrity (Android) / App Attest (iOS) verdicts are NOT
implemented here — a real implementation needs a Google Cloud service
account and project setup this scaffold doesn't have. `DevIntegrityVerifier`
proves nothing: the app sends it a fixed word. It is for local work and the
public judge demo, which holds synthetic data only.

A server for real families (`SPIDY_DEPLOYMENT=family`) does not start with
either verifier (`check_deployment` in app/core/config.py; ADR 0053). Should
one run with a device that is not proven, `needs_passkey` asks for a passkey
check for anything above Level 1.
"""

from typing import Protocol

from app.core.config import get_settings


# Trust levels that a real attestation check may give. No verifier here gives
# one: "basic" (DevIntegrityVerifier) and "unverified" prove nothing.
PROVEN_TRUST = frozenset({"verified"})


def needs_passkey(level: int, trust_level: str | None) -> bool:
    """On a family server, an action above Level 1 from a device whose integrity
    is not proven needs a passkey check: in a browser there is nothing else to
    prove the person is there (§11.1; ADR 0053). Level 4 always needs one,
    whatever this says (ADR 0016)."""
    return get_settings().is_family_server and level > 1 and trust_level not in PROVEN_TRUST


class IntegrityResult:
    def __init__(self, *, passed: bool, trust_level: str, summary: dict) -> None:
        self.passed = passed
        self.trust_level = trust_level
        self.summary = summary


class IntegrityVerifier(Protocol):
    async def verify(self, integrity_token: str | None) -> IntegrityResult: ...


class DevIntegrityVerifier:
    """For local work and the judge demo. Accepts any non-empty token and marks the device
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
