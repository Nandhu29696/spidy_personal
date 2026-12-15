"""SPIDY Personal must not speak like the old Business edition (DIS-03).

Scans every string literal (including docstrings) in the modules that
produce what the family sees or hears, or what the model and MCP clients
read, and fails on Business words. Python identifiers are not strings; the
old `Employee` and `Company` table classes were renamed in Phase 1 (DIS-01,
ADR 0019).
Also checks the live JSON the app reads, so a renamed key cannot creep back.
"""

import ast
import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.compliance.guard import check_request
from tests.test_agent import _post_signed, _signup_login_and_register_device

APP = Path(__file__).resolve().parents[1] / "app"
FAMILY_FACING = [
    *sorted((APP / "compliance").glob("*.py")),
    APP / "tools" / "compliance.py",
    APP / "agent" / "service.py",
    APP / "mcp" / "server.py",
    APP / "actions" / "service.py",
    *sorted((APP / "household").glob("*.py")),
    APP / "tools" / "household.py",
]
BUSINESS = re.compile(
    r"\b(employees?|employer|company|companies|PRO|HR|staff|workforce|payroll|labour card|compliance desk|business)\b",
    re.IGNORECASE,
)
# "PRO" must match only as the upper-case acronym; "pro" is fine inside other words anyway.
CASE_SENSITIVE = {"pro", "hr"}


def _business_hits(text: str) -> list[str]:
    hits = []
    for m in BUSINESS.finditer(text):
        word = m.group(0)
        if word.lower() in CASE_SENSITIVE and word != word.upper():
            continue
        hits.append(word)
    return hits


def _string_literals(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value


@pytest.mark.parametrize("path", FAMILY_FACING, ids=lambda p: str(p.relative_to(APP)))
def test_no_business_words_in_family_facing_strings(path: Path) -> None:
    found = [f"{path.name}:{line}: {_business_hits(text)} in {text[:80]!r}"
             for line, text in _string_literals(path) if _business_hits(text)]
    assert not found, "\n".join(found)


def test_detector_catches_business_words() -> None:
    assert _business_hits("Ask your PRO to submit it")
    assert _business_hits("delete employee records")
    assert _business_hits("Set up a company first")
    assert not _business_hits("Promise to protect the family; through the holder's embassy")


def test_guardian_refusals_speak_to_a_family() -> None:
    for text in ("Pay the visa fine", "submit the visa application", "delete all records"):
        decision = check_request(text)
        assert decision.blocked, text
        assert not _business_hits(decision.reply), decision.reply


async def test_api_responses_use_household_keys(client: AsyncClient, monkeypatch) -> None:
    token, key, device_id = await _signup_login_and_register_device(client, "wording@example.com")
    seed = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    auth = {"Authorization": f"Bearer {token}"}
    overview = (await client.get("/api/v1/compliance/overview", headers=auth)).json()
    briefing = (await client.get("/api/v1/compliance/briefing", headers=auth)).json()
    assert "household_id" in seed.json()
    assert {"household", "members"} <= overview.keys()
    assert all("name" in m for m in overview["members"])
    for label, payload in (("seed", seed.json()), ("overview", overview), ("briefing", briefing)):
        keys = re.findall(r'"([a-z_]+)":', json.dumps(payload))
        bad = [k for k in keys if _business_hits(k.replace("_", " "))]
        assert not bad, f"{label} has Business keys {bad}"
        assert not _business_hits(briefing["sentence"])
