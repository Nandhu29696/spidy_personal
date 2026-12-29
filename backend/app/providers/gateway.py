"""The SPIDY Model Gateway: metering and the monthly AI allowance (blueprint
§7.5, §12.3 `core.usage_records`, §21.3, §14.6; ADR 0030).

Every model call made for a user goes through `Metered`, which writes one
`usage_records` row: the model that answered, tokens in and out, the cost in
USD at that model's list price on the day, and the latency. An **AI action**
is one agent turn or one document read: every row with the same
`execution_id` (the run id).

Before an AI action starts, `check_allowance` compares this month's use
(Asia/Dubai calendar month) with the allowance: `SPIDY_AI_MONTHLY_ACTIONS`
actions and `SPIDY_AI_MONTHLY_BUDGET_USD` of model cost per household, or per
account before it has a household. Past either, the answer is Problem Details
429 `quota_exceeded` with `renews_on` and `Retry-After`. Viewing and deleting
the user's own data are never limited (§21.3 entitlement rule).

Reading a reply aloud (kind `speech`) adds its cost but is not another action.
`SPIDY_AI_DAILY_BUDGET_USD`, when set, also caps the whole server's model cost
per Dubai day: 429 `daily_budget_reached` until midnight there (ADR 0069).

The check runs before the action, not between model calls: an action that
starts within the allowance finishes, so the cost can pass the cap by at most
one action's worth.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, case, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import UAE_TZ
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.usage import AiSpend, UsageRecord
from app.providers.llm import ConversationTurn, LLMResponse, ToolDeclaration

logger = logging.getLogger("spidy.gateway")

_MILLION = Decimal(1_000_000)
_CENT_FRACTION = Decimal("0.000001")


@dataclass(frozen=True)
class Price:
    """List price in USD per 1M tokens, input and output (thinking tokens are output)."""
    model: str
    usd_in: Decimal
    usd_out: Decimal
    since: date | None = None
    until: date | None = None


def _p(model: str, usd_in: str, usd_out: str, since: date | None = None, until: date | None = None) -> Price:
    return Price(model, Decimal(usd_in), Decimal(usd_out), since, until)


# Standard list prices as the blueprint records them (§7, model and provider
# table, "as listed on 9 Dec 2026"). Prices are Assumptions until checked
# against the provider's page on the day they are used for billing.
PRICES: tuple[Price, ...] = (
    _p("gemini-3.5-flash-lite", "0.30", "2.50"),
    _p("gemini-3-flash-preview", "0.50", "3.00"),
    _p("gemini-3.8-flash", "0.75", "3.75", until=date(2026, 12, 31)),
    _p("gemini-3.8-flash", "1.50", "7.50", since=date(2027, 1, 1)),
    _p("claude-haiku-5-5", "0.10", "0.50"),  # the blueprint says "from"; not routed yet (W45)
    _p("claude-sonnet-5-5", "2.00", "10.00"),
    # Embeddings: the OpenAI list price as a proxy (blueprint §21.4); the Azure
    # UAE North price is unverified. Embeddings have no output tokens.
    _p("text-embedding-3-small", "0.02", "0"),
    # Gemini embeddings (ADR 0046): Google's paid-tier list price as last
    # recorded here, an Assumption to check on the day; tokens are estimated.
    _p("gemini-embedding-001", "0.15", "0"),
)
# Models that draw (ADR 0070), as Google listed them on 29 Dec 2026: a picture is 1,120 output tokens. Kept apart so
# their high price is not the one used for an unknown text model.
PICTURE_PRICES: tuple[Price, ...] = (
    _p("gemini-3.1-flash-lite-image", "0.25", "30.00"),
    _p("gemini-2.5-flash-image", "0.30", "30.00"),
    _p("gemini-3.1-flash-image", "0.50", "60.00"),
)
# A model missing from the table is charged at the highest listed prices, so a
# new or renamed model can only make the meter cautious, never blind.
_HIGHEST = (max(p.usd_in for p in PRICES), max(p.usd_out for p in PRICES))


def price_for(model: str, on: date) -> tuple[Decimal, Decimal, bool]:
    for p in (*PRICES, *PICTURE_PRICES):
        if p.model == model and (p.since is None or on >= p.since) and (p.until is None or on <= p.until):
            return p.usd_in, p.usd_out, True
    return _HIGHEST[0], _HIGHEST[1], False


def cost_usd(model: str, tokens_in: int, tokens_out: int, on: date) -> tuple[Decimal, bool]:
    usd_in, usd_out, known = price_for(model, on)
    cost = (Decimal(tokens_in) * usd_in + Decimal(tokens_out) * usd_out) / _MILLION
    return cost.quantize(_CENT_FRACTION, rounding=ROUND_HALF_UP), known


# ---------------------------------------------------------------- metering
class Metered:
    """Wraps a model provider for one AI action and meters each call.

    Rows are added to the request's session and committed with the action's
    own trace steps. A call that fails is not metered: providers do not bill
    failed calls."""

    def __init__(self, inner: Any, db: AsyncSession, *, user_id: uuid.UUID, kind: str,
                 execution_id: uuid.UUID) -> None:
        self._inner = inner
        self._db = db
        self._user_id = user_id
        self._kind = kind
        self.execution_id = execution_id

    def _record(self, usage: dict | None, started: float, *, free: bool = False) -> None:
        usage = usage or {}
        model = str(usage.get("model") or "unknown")
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("output_tokens") or 0)
        now = utcnow()
        cost, known = cost_usd(model, tokens_in, tokens_out, now.astimezone(UAE_TZ).date())
        if free:
            cost, known = Decimal(0), True
        if not known:
            logger.warning("no list price for model %r: metered at the highest listed price", model)
        self._db.add(UsageRecord(
            tenant_id=_tenant(self._db), user_id=self._user_id, execution_id=self.execution_id, kind=self._kind,
            model_id=model[:64], tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost, price_known=known,
            latency_ms=int((time.perf_counter() - started) * 1000), occurred_at=now,
        ))
        if get_settings().ai_daily_budget_usd > 0:
            # A row each, not one running total: parallel turns must not wait on each other's lock.
            self._db.add(AiSpend(day=now.astimezone(UAE_TZ).date(), cost_usd=cost))

    def record(self, usage: dict | None, started: float, *, free: bool = False) -> None:
        """Meter usage reported outside a provider call, e.g. by a Gemini Live
        session (ADR 0056), under this action. `free`: Google charges nothing
        for it (ADR 0071), so its tokens are kept and its cost is 0."""
        self._record(usage, started, free=free)

    async def complete(self, *, system_prompt: str, history: list[ConversationTurn],
                       tools: list[ToolDeclaration]) -> LLMResponse:
        started = time.perf_counter()
        response = await self._inner.complete(system_prompt=system_prompt, history=history, tools=tools)
        self._record(response.usage, started)
        return response

    async def extract_json(self, *, prompt: str, image: bytes, mime_type: str, schema: dict) -> dict:
        started = time.perf_counter()
        with_usage = getattr(self._inner, "extract_json_with_usage", None)
        if with_usage is not None:
            data, usage = await with_usage(prompt=prompt, image=image, mime_type=mime_type, schema=schema)
        else:  # a provider that reports no usage is still counted as an action
            data, usage = await self._inner.extract_json(prompt=prompt, image=image, mime_type=mime_type,
                                                         schema=schema), None
        self._record(usage, started)
        return data

    async def speech(self, *, text: str, voice: str, model: str) -> tuple[bytes, str, dict]:
        """Text to speech (ADR 0055), metered under the same action."""
        started = time.perf_counter()
        audio, mime, usage = await self._inner.speech(text=text, voice=voice, model=model)
        self._record(usage, started)
        return audio, mime, usage

    async def count_file_tokens(self, files: list) -> int | None:
        count = getattr(self._inner, "count_file_tokens", None)  # free, so not metered
        return await count(files) if count is not None else None

    async def picture(self, *, prompt: str, model: str) -> tuple[bytes | None, str]:
        """A drawn picture (ADR 0070), metered under the same action."""
        started = time.perf_counter()
        data, mime, usage = await self._inner.picture(prompt=prompt, model=model)
        self._record(usage, started)
        return data, mime

    @property
    def can_research(self) -> bool:
        return getattr(self._inner, "research", None) is not None

    async def research(self, *, question: str, instruction: str) -> tuple[str | None, list[dict], dict]:
        """Web research with Google Search grounding (the `web_research` tool),
        metered under the same action: its tokens add cost, not a second action."""
        started = time.perf_counter()
        answer, sources, usage = await self._inner.research(question=question, instruction=instruction)
        self._record(usage, started)
        return answer, sources, usage

    # Embeddings (ADR 0036): metered as kind "embedding" under the same action,
    # so they add cost but never count as a second AI action.
    @property
    def model(self) -> str:
        return self._inner.model

    @property
    def dims(self) -> int:
        return self._inner.dims

    @property
    def metered(self) -> bool:
        return bool(getattr(self._inner, "metered", True))

    async def embed(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        started = time.perf_counter()
        vectors, usage = await self._inner.embed(texts)
        if self.metered:  # a provider that runs on this server is never billed
            self._record(usage, started)
        return vectors, usage


def _tenant(db: AsyncSession) -> uuid.UUID | None:
    tenant = db.info.get("app.tenant_id") or ""
    return uuid.UUID(tenant) if tenant else None


# ---------------------------------------------------------------- allowance
def month_of(now: datetime) -> tuple[datetime, date, date]:
    """(start of this month in UTC, first day of this month, first day of the next), in Asia/Dubai."""
    local = now.astimezone(UAE_TZ)
    first = local.date().replace(day=1)
    renews = (first + timedelta(days=32)).replace(day=1)
    start = datetime(first.year, first.month, 1, tzinfo=UAE_TZ)
    return start, first, renews


@dataclass(frozen=True)
class Allowance:
    period_start: date
    renews_on: date
    ai_actions: int
    agent_turns: int
    document_reads: int
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    action_limit: int  # 0 = no limit
    budget_usd: Decimal  # 0 = no limit

    @property
    def exhausted(self) -> str | None:
        if self.action_limit and self.ai_actions >= self.action_limit:
            return "actions"
        if self.budget_usd and self.cost_usd >= self.budget_usd:
            return "budget"
        return None

    def as_dict(self) -> dict:
        return {
            "period": {"start": self.period_start.isoformat(), "renews_on": self.renews_on.isoformat(),
                       "time_zone": "Asia/Dubai"},
            "ai_actions": self.ai_actions, "agent_turns": self.agent_turns, "document_reads": self.document_reads,
            "tokens_in": self.tokens_in, "tokens_out": self.tokens_out, "cost_usd": str(self.cost_usd),
            "limits": {"ai_actions": self.action_limit or None,
                       "cost_usd": str(self.budget_usd) if self.budget_usd else None},
            "exhausted": self.exhausted,
        }


async def allowance(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID | None,
                    now: datetime | None = None) -> Allowance:
    now = now or utcnow()
    start, first, renews = month_of(now)
    whose = (UsageRecord.tenant_id == tenant_id) if tenant_id is not None else and_(
        UsageRecord.tenant_id.is_(None), UsageRecord.user_id == user_id)
    this_month = and_(whose, UsageRecord.occurred_at >= start)

    total = (await db.execute(select(
        # Reading a reply aloud costs money but is part of the question it answers (ADR 0069).
        func.count(distinct(case((UsageRecord.kind != "speech", UsageRecord.execution_id)))),
        func.coalesce(func.sum(UsageRecord.tokens_in), 0), func.coalesce(func.sum(UsageRecord.tokens_out), 0),
        func.coalesce(func.sum(UsageRecord.cost_usd), 0),
    ).where(this_month))).one()
    by_kind = dict((await db.execute(
        select(UsageRecord.kind, func.count(distinct(UsageRecord.execution_id)))
        .where(this_month).group_by(UsageRecord.kind))).all())
    settings = get_settings()
    return Allowance(
        period_start=first, renews_on=renews, ai_actions=total[0] or 0, agent_turns=by_kind.get("agent_turn", 0),
        document_reads=by_kind.get("document_read", 0), tokens_in=int(total[1]), tokens_out=int(total[2]),
        cost_usd=Decimal(str(total[3])).quantize(_CENT_FRACTION),
        action_limit=max(0, settings.ai_monthly_actions),
        budget_usd=Decimal(str(max(0.0, settings.ai_monthly_budget_usd))).quantize(Decimal("0.01")),
    )


async def _check_daily_budget(db: AsyncSession, now: datetime) -> None:
    """The whole server's model cost today (ADR 0069). Raises 429 `daily_budget_reached`."""
    budget = get_settings().ai_daily_budget_usd
    if budget <= 0:
        return
    local = now.astimezone(UAE_TZ)
    spent = await db.scalar(select(func.coalesce(func.sum(AiSpend.cost_usd), 0)).where(AiSpend.day == local.date()))
    if Decimal(str(spent)) < Decimal(str(budget)):
        return
    midnight = datetime(local.year, local.month, local.day, tzinfo=UAE_TZ) + timedelta(days=1)
    logger.warning("daily AI budget reached: no AI actions until midnight in Dubai")
    raise ProblemException(
        429, "SPIDY has used today's AI budget for everyone. It is back at midnight, UAE time. "
             "Everything else still works.",
        code="daily_budget_reached", headers={"Retry-After": str(max(1, int((midnight - now).total_seconds())))})


async def check_allowance(db: AsyncSession, user_id: uuid.UUID) -> Allowance:
    """The entitlement check before an AI action (§21.3). Raises 429 `quota_exceeded`, or
    `daily_budget_reached` when the whole server's day is used up."""
    now = utcnow()
    tenant_id = _tenant(db)
    left = await allowance(db, user_id, tenant_id, now)
    if left.exhausted is None:
        await _check_daily_budget(db, now)
        return left
    whose = "This household has" if tenant_id is not None else "This account has"
    what = (f"{left.action_limit} AI actions" if left.exhausted == "actions"
            else "its AI budget")
    renews = left.renews_on
    seconds = int((datetime(renews.year, renews.month, renews.day, tzinfo=UAE_TZ) - now).total_seconds())
    raise ProblemException(
        429, f"{whose} used this month's AI allowance ({what}). It renews on {renews.day} {renews:%B}.",
        code="quota_exceeded", headers={"Retry-After": str(max(1, seconds))},
        extra={"renews_on": renews.isoformat(), "limit": left.exhausted})
