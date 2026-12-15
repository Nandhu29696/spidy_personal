"""What a production server may run with, by what it is for (ADR 0053, audit F5)."""

import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings, check_deployment, get_settings
from app.db import role_check
from app.security.integrity import needs_passkey
from tests.test_api_contract import assert_problem, send
from tests.test_household import _owner
from tests.test_passkeys import SoftAuthenticator, _authorize, _register, _step_up

REPO = Path(__file__).resolve().parents[2]


def _settings(**changes) -> Settings:
    values = {"environment": "production", "demo_mode": False, "state_backend": "redis", "voice_enabled": False,
              "embeddings_provider": "off", **changes}
    return Settings(_env_file=None, **values)


def test_a_family_server_refuses_demo_settings_and_names_them_all() -> None:
    with pytest.raises(RuntimeError) as refused:
        check_deployment(_settings(demo_mode=True, state_backend="memory", voice_enabled=True,
                                   embeddings_provider="mock"))
    for name in ("SPIDY_DEPLOYMENT=judge_demo", "SPIDY_DEMO_MODE", "SPIDY_INTEGRITY_VERIFIER", "SPIDY_STATE_BACKEND",
                 "SPIDY_VOICE_ENABLED", "SPIDY_EMBEDDINGS_PROVIDER"):
        assert name in str(refused.value)


@pytest.mark.parametrize("verifier", ["dev", "play_integrity"])
def test_a_family_server_cannot_start_until_device_checks_exist(verifier) -> None:
    with pytest.raises(RuntimeError, match="SPIDY_INTEGRITY_VERIFIER"):
        check_deployment(_settings(integrity_verifier=verifier))


def test_the_judge_demo_starts_with_its_own_settings() -> None:
    demo = {"deployment": "judge_demo", "demo_mode": True, "state_backend": "memory", "integrity_verifier": "dev"}
    check_deployment(_settings(**demo))
    for wrong in ({"demo_mode": False}, {"voice_enabled": True}, {"embeddings_provider": "mock"}):
        with pytest.raises(RuntimeError, match="judge_demo"):
            check_deployment(_settings(**{**demo, **wrong}))


def test_local_work_has_no_deployment_rules() -> None:
    check_deployment(_settings(environment="dev", demo_mode=True, state_backend="memory", voice_enabled=True))


@pytest.mark.parametrize("path, demo_mode, deployment", [
    ("render.yaml", r"SPIDY_DEMO_MODE\s+value: \"true\"", r"SPIDY_DEPLOYMENT\s+value: judge_demo"),
    ("infra/terraform/main.tf", r"SPIDY_DEMO_MODE\s+= \{ value = \"true\"", r"SPIDY_DEPLOYMENT\s+= \{ value = \"judge_demo\""),
    ("deploy/hostinger/judge-demo.sh", r"^SPIDY_DEMO_MODE=true$", r"^SPIDY_DEPLOYMENT=judge_demo$"),
    ("deploy/hostinger/.env.example", r"^SPIDY_DEMO_MODE=true$", r"^SPIDY_DEPLOYMENT=judge_demo$"),
])
def test_every_demo_deployment_file_says_what_it_is(path, demo_mode, deployment) -> None:
    """The rules would stop a demo whose settings file lacks the line."""
    body = (REPO / path).read_text(encoding="utf-8")
    assert re.search(demo_mode, body, re.M) and re.search(deployment, body, re.M)


async def test_the_public_demo_takes_no_personal_accounts(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "deployment", "judge_demo")
    resp = await client.post("/api/v1/auth/signup", json={"email": "real@example.com", "password": "correct horse battery"})
    assert_problem(resp, 403, "signup_closed")
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    assert (await client.post("/api/v1/demo/start")).status_code == 201  # the demo itself still opens



async def test_a_role_that_row_level_security_does_not_bind(monkeypatch, caplog) -> None:
    async def found(_factories):
        return ["neon_owner"]

    monkeypatch.setattr(role_check, "bypassing_roles", found)
    with pytest.raises(RuntimeError, match="neon_owner"):
        await role_check.check_database_roles(_settings(), factories=[])
    await role_check.check_database_roles(_settings(deployment="judge_demo"), factories=[])
    assert "neon_owner" in caplog.text
    await role_check.check_database_roles(_settings(environment="dev"), factories=[])


async def test_a_family_server_needs_to_reach_its_database_to_check(monkeypatch) -> None:
    async def down(_factories):
        raise OSError("connection to db.internal refused")

    monkeypatch.setattr(role_check, "bypassing_roles", down)
    with pytest.raises(RuntimeError, match="could not be checked") as refused:
        await role_check.check_database_roles(_settings(), factories=[])
    assert "db.internal" not in str(refused.value)


def test_unproven_devices_need_a_passkey_above_level_1_on_a_family_server(monkeypatch) -> None:
    assert not any(needs_passkey(level, "basic") for level in range(5))  # local work and tests
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert [needs_passkey(level, "basic") for level in range(4)] == [False, False, True, True]
    assert needs_passkey(3, "unverified") and needs_passkey(3, None)
    assert not needs_passkey(3, "verified")
    monkeypatch.setattr(get_settings(), "deployment", "judge_demo")
    assert not needs_passkey(3, "basic")


async def test_an_l3_approval_on_a_family_server_runs_only_with_a_passkey(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "deploy1@example.com")
    authn = SoftAuthenticator()
    assert (await _register(me, authn)).status_code == 201
    action = (await send(me, "POST", me.h("/memories/forget-all"))).json()
    assert action["level"] == 3
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert_problem(await _authorize(me, action), 403, "step_up_required")
    pending = [a for a in (await me.get("/api/v1/compliance/actions")).json() if a["id"] == action["id"]][0]
    assert pending["status"] == "pending"  # nothing ran
    done = await _authorize(me, action, await _step_up(me, action, authn))
    assert done.status_code == 200, done.text
    assert done.json()["action"]["status"] == "executed"


async def test_sqlite_has_no_roles_to_check(db_session) -> None:
    assert await role_check.bypassing_roles([async_sessionmaker(bind=db_session.bind)]) == []
