"""Hosting readiness: DB URL normalization, production secret check, AI rate cap."""

from types import SimpleNamespace

import pytest
from starlette.exceptions import HTTPException  # ProblemException derives from it

from app.core.config import Settings, check_production_settings, normalize_database_url
from app.core import rate_limit


def test_neon_style_url_is_converted_for_asyncpg():
    url = normalize_database_url("postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require")
    assert url == "postgresql+asyncpg://u:p@ep-x.neon.tech/db?ssl=require"


def test_heroku_style_scheme_and_sqlite_untouched():
    assert normalize_database_url("postgres://u:p@h/db").startswith("postgresql+asyncpg://u:p@h/db")
    assert normalize_database_url("sqlite+aiosqlite:///./x.db") == "sqlite+aiosqlite:///./x.db"


def test_production_refuses_placeholder_jwt_secret():
    with pytest.raises(RuntimeError):
        check_production_settings(Settings(environment="production", _env_file=None))
    check_production_settings(Settings(environment="production", jwt_secret="x" * 40, _env_file=None))
    check_production_settings(Settings(_env_file=None))  # dev is allowed


class _User:
    def __init__(self, uid):
        self.id = uid


def _request():
    return SimpleNamespace(state=SimpleNamespace())


async def test_ai_rate_limit_caps_per_user(monkeypatch):
    rate_limit.reset_rate_limits()
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(ai_requests_per_hour=2, _env_file=None))
    await rate_limit.ai_rate_limit(_request(), _User("a"))
    await rate_limit.ai_rate_limit(_request(), _User("a"))
    with pytest.raises(HTTPException) as exc:
        await rate_limit.ai_rate_limit(_request(), _User("a"))
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"]
    await rate_limit.ai_rate_limit(_request(), _User("b"))  # other users unaffected
    rate_limit.reset_rate_limits()


def test_cors_origin_list_parsing():
    s = Settings(cors_origins=" http://localhost:8081/, https://a.example ,", _env_file=None)
    assert s.cors_origin_list == ["http://localhost:8081", "https://a.example"]
    assert Settings(_env_file=None).cors_origin_list == []


def test_web_dist_served_at_root_without_shadowing_api(tmp_path, monkeypatch):
    import importlib

    from fastapi.testclient import TestClient

    from app.core.config import get_settings

    (tmp_path / "index.html").write_text("<html>SPIDY web</html>")
    monkeypatch.setenv("SPIDY_WEB_DIST", str(tmp_path))
    get_settings.cache_clear()
    import app.main as main_module

    try:
        reloaded = importlib.reload(main_module)
        client = TestClient(reloaded.app)
        assert "SPIDY web" in client.get("/").text
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/api/v1/compliance/overview").status_code == 401  # API still wins
    finally:
        monkeypatch.delenv("SPIDY_WEB_DIST")
        get_settings.cache_clear()
        importlib.reload(main_module)
