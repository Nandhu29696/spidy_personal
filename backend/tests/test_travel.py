"""trip_check, the Travel agent's tool (docs/programme/AGENTS_PLAN.md). Read-only
and offline: fixed rules over the family's own documents, no model and no
network. All family data is the synthetic demo family."""

import uuid
from datetime import date, timedelta

from httpx import AsyncClient

from app.compliance.service import uae_today
from app.db.models.device import Device
from app.mcp import server as mcp_server
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry
from app.tools.travel import check_documents, worst
from tests.test_agent import _override_llm
from tests.test_household import _owner

TODAY = date(2026, 12, 21)
DEPART, BACK = TODAY + timedelta(days=20), TODAY + timedelta(days=30)


def _statuses(expiries: dict[str, date], depart: date = DEPART, back: date = BACK) -> dict[str, str]:
    return {c.document: c.status for c in check_documents(expiries, depart, back, TODAY)}


def _later(days: int) -> date:
    return BACK + timedelta(days=days)


# --- the rules ----------------------------------------------------------------

def test_documents_valid_well_after_the_trip_are_ready() -> None:
    assert _statuses({"passport": _later(400), "residence_visa": _later(200), "emirates_id": _later(200)}) == {
        "passport": "ready", "residence_visa": "ready", "emirates_id": "ready"}


def test_a_passport_that_has_expired_or_runs_out_on_the_trip_blocks_it() -> None:
    expired = check_documents({"passport": TODAY - timedelta(days=3)}, DEPART, BACK, TODAY)[0]
    assert expired.status == "blocked" and expired.reason.startswith("It has already expired")
    before = check_documents({"passport": DEPART - timedelta(days=1)}, DEPART, BACK, TODAY)[0]
    assert before.status == "blocked" and "before you leave" in before.reason
    during = check_documents({"passport": BACK - timedelta(days=1)}, DEPART, BACK, TODAY)[0]
    assert during.status == "blocked" and "during the trip" in during.reason


def test_less_than_six_months_of_passport_after_the_trip_is_a_caution() -> None:
    check = check_documents({"passport": _later(179)}, DEPART, BACK, TODAY)[0]
    assert check.status == "caution" and "six months" in check.reason and "entry rules" in check.reason
    assert _statuses({"passport": _later(180)})["passport"] == "ready"


def test_the_residence_visa_must_outlast_the_trip() -> None:
    assert _statuses({"residence_visa": BACK - timedelta(days=1)})["residence_visa"] == "blocked"
    assert _statuses({"residence_visa": _later(29)})["residence_visa"] == "caution"
    assert _statuses({"residence_visa": _later(30)})["residence_visa"] == "ready"


def test_an_emirates_id_running_out_is_only_a_caution() -> None:
    assert _statuses({"emirates_id": BACK - timedelta(days=1)})["emirates_id"] == "caution"


def test_a_very_long_trip_warns_about_residence() -> None:
    back = DEPART + timedelta(days=200)
    checks = check_documents({"passport": back + timedelta(days=400), "residence_visa": back + timedelta(days=60),
                              "emirates_id": back + timedelta(days=60)}, DEPART, back, TODAY)
    long_trip = [c for c in checks if "six months" in c.reason and c.document == "residence_visa"]
    assert len(long_trip) == 1 and long_trip[0].status == "caution" and "ICP" in long_trip[0].reason


def test_missing_documents_are_flagged_not_guessed() -> None:
    assert _statuses({}) == {"passport": "check", "residence_visa": "check", "emirates_id": "check"}


def test_the_worst_status_wins() -> None:
    assert worst(["ready", "caution", "check"]) == "caution"
    assert worst(["ready", "blocked", "caution"]) == "blocked"
    assert worst([]) == "ready"


# --- the tool over the demo family -----------------------------------------

async def _ctx(client: AsyncClient, db_session, email: str):
    me = await _owner(client, email)
    device = await db_session.get(Device, uuid.UUID(me.device_id))
    return me, ToolContext(user_id=device.user_id, device_id=device.id)


def _trip(**extra) -> dict:
    today = uae_today()
    return {"destination": "London", "depart_date": (today + timedelta(days=20)).isoformat(),
            "return_date": (today + timedelta(days=30)).isoformat(), **extra}


async def test_the_demo_family_trip_finds_the_expired_passport_and_the_visa(client: AsyncClient, db_session) -> None:
    _, ctx = await _ctx(client, db_session, "trip1@example.com")
    result = await build_default_registry().invoke("trip_check", _trip(), ctx, db_session)
    assert result.ok, result.data
    data = result.data
    assert data["verdict"] == "blocked" and data["synthetic_data"] is True
    assert data["nights"] == 10 and data["forecast_available"] is False
    by_name = {t["name"]: t for t in data["travellers"]}
    assert set(by_name) == {"Omar Haddad", "Lina Haddad", "Adam Haddad"}
    adam = {c["document"]: c for c in by_name["Adam Haddad"]["checks"]}
    assert adam["passport"]["status"] == "blocked" and "already expired" in adam["passport"]["reason"]
    omar = {c["document"]: c for c in by_name["Omar Haddad"]["checks"]}
    assert omar["residence_visa"]["status"] == "blocked"  # 26 days left, back in 30
    assert by_name["Lina Haddad"]["verdict"] == "ready"
    assert "not official" in data["rules"]
    assert "Adam Haddad" in result.spoken_hint and "Omar Haddad" in result.spoken_hint


async def test_only_the_named_travellers_are_checked(client: AsyncClient, db_session) -> None:
    _, ctx = await _ctx(client, db_session, "trip2@example.com")
    result = await build_default_registry().invoke("trip_check", _trip(travellers=["Lina", "lina"]), ctx, db_session)
    assert result.ok and [t["name"] for t in result.data["travellers"]] == ["Lina Haddad"]
    assert result.data["verdict"] == "ready"


async def test_a_soon_trip_says_the_forecast_is_out(client: AsyncClient, db_session) -> None:
    _, ctx = await _ctx(client, db_session, "trip3@example.com")
    today = uae_today()
    result = await build_default_registry().invoke("trip_check", {
        "destination": "Muscat", "depart_date": (today + timedelta(days=3)).isoformat(),
        "return_date": (today + timedelta(days=5)).isoformat(), "travellers": ["Lina"]}, ctx, db_session)
    assert result.ok and result.data["forecast_available"] is True


async def test_unknown_travellers_and_bad_dates_are_refused(client: AsyncClient, db_session) -> None:
    _, ctx = await _ctx(client, db_session, "trip4@example.com")
    registry = build_default_registry()
    today = uae_today()

    async def error(args: dict) -> str:
        result = await registry.invoke("trip_check", args, ctx, db_session)
        assert not result.ok
        return result.data["error"]

    assert await error(_trip(travellers=["Zed"])) == "member_not_found"
    assert await error(_trip(destination="  ")) == "missing_destination"
    assert await error({"destination": "London", "depart_date": "soon", "return_date": "later"}) == "missing_dates"
    assert await error(_trip(return_date=today.isoformat())) == "return_before_departure"
    assert await error({"destination": "London", "depart_date": (today - timedelta(days=1)).isoformat(),
                        "return_date": (today + timedelta(days=3)).isoformat()}) == "departure_in_the_past"
    assert await error({"destination": "London", "depart_date": today.isoformat(),
                        "return_date": (today + timedelta(days=400)).isoformat()}) == "dates_out_of_range"


async def test_without_a_household_there_is_nothing_to_check(db_session) -> None:
    ctx = ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4())
    result = await build_default_registry().invoke("trip_check", _trip(), ctx, db_session)
    assert not result.ok and result.data["error"] == "no_household"


def test_trip_check_is_read_only_and_belongs_to_the_travel_agent() -> None:
    spec = build_default_registry().get("trip_check")
    assert spec.risk_level == 0 and spec.agent == "travel" and spec.exposed_to_model
    assert "trip_check" not in mcp_server._EXPOSED  # MCP keeps its own short list


async def test_an_agent_turn_runs_the_travel_agent(client: AsyncClient) -> None:
    me = await _owner(client, "trip5@example.com")
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="t1", name="trip_check", args=_trip())]),
        LLMResponse(text="Not yet: Adam's passport has expired and Omar's visa ends during the trip.", tool_calls=[]),
    ])
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "We're going to London. Are our documents ready?"})
    assert turn.status_code == 200, turn.text
    steps = [s for s in turn.json()["trace"] if s["kind"] == "tool_result"]
    assert steps[0]["agent"] == "travel" and steps[0]["title"] == "trip_check: ok"
