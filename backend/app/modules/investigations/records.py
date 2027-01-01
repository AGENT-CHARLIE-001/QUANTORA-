"""One account's trades, fills, plans, rules and daily closes as they were known at one time.

load takes as_of as an argument and is the only place that cuts at it. Nothing later reads a clock.
The caller gives one REPEATABLE READ transaction, so that all queries see the same state.

The tables hold no time of recording. A fill counts as available when it was executed, a plan when
it was decided and a rule version when it took effect. A row added later with an earlier time cannot
be told apart.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.common import IST, session_date
from app.contracts.investigations import Bar, Plan, Source
from app.contracts.portfolio import Fill, RuleVersion
from app.db import models as m
from app.modules.analytics.amounts import shown
from app.modules.analytics.strategy import PERIOD
from app.modules.market.service import SOURCE, CorruptMarketData, recent_bars
from app.modules.rules.versions import CitedRule

LIMIT = 100
UNUSABLE = "The stored records of this trade could not be used."


class TooManyTrades(Exception):
    """The range holds more than LIMIT trades."""


@dataclass(frozen=True, slots=True)
class Selection:
    """Named trades, or with trade_ids None every trade opened in the range."""

    trade_ids: tuple[str, ...] | None
    first: date | None = None
    last: date | None = None
    instrument_id: str | None = None
    closes: bool = False  # F02 may need daily closes.


@dataclass(frozen=True, slots=True)
class Trade:
    trade_id: str
    instrument_id: str
    opened_at: datetime
    fills: tuple[Source, ...] = ()
    plan: Source | None = None
    bars: tuple[Source, ...] = ()
    problem: str | None = None  # Why no workflow can use this trade.
    rule_problem: str | None = None  # Why F02 cannot check its rules.

    @property
    def buys(self) -> tuple[Fill, ...]:
        found = [s.details for s in self.fills if isinstance(s.details, Fill)]
        return tuple(fill for fill in found if fill.side == "buy")

    @property
    def left(self) -> int:
        found = [s.details for s in self.fills if isinstance(s.details, Fill)]
        return sum(f.quantity if f.side == "buy" else -f.quantity for f in found)


@dataclass(frozen=True, slots=True)
class Records:
    trades: tuple[Trade, ...]
    rules: tuple[CitedRule, ...]
    later: tuple[str, ...]  # Named trades that had not begun by as_of.


def india(value: datetime) -> str:
    return value.astimezone(IST).isoformat()


async def load(
    session: AsyncSession, *, account_id: str, dataset_id: str, as_of: datetime, wanted: Selection
) -> Records:
    positions = await _positions(session, account_id, dataset_id, as_of, wanted)
    ids = [position.trade_id for position in positions]
    fills: dict[str, list[Any]] = defaultdict(list)
    for row in await session.execute(
        select(m.PaperOrder.trade_id, m.PaperOrder.side, m.Fill)
        .join(m.Fill, m.Fill.order_id == m.PaperOrder.order_id)
        .where(
            m.PaperOrder.account_id == account_id,
            m.Fill.account_id == account_id,
            m.PaperOrder.trade_id.in_(ids),
            m.Fill.executed_at <= as_of,
        )
        # At one instant the purchase comes first, as in analytics.
        .order_by(m.Fill.executed_at, m.PaperOrder.side, m.Fill.fill_id)
    ):
        fills[row.trade_id].append(row)
    plans = {
        row.PlanSnapshot.trade_id: row
        for row in await session.execute(
            select(m.PlanSnapshot, m.RuleVersion)
            .join(m.RuleVersion, m.RuleVersion.rule_id == m.PlanSnapshot.rule_id)
            .where(
                m.PlanSnapshot.account_id == account_id,
                m.RuleVersion.account_id == account_id,
                m.PlanSnapshot.trade_id.in_(ids),
                m.PlanSnapshot.decision_at <= as_of,
            )
        )
    }
    versions = await session.scalars(
        select(m.RuleVersion)
        .where(m.RuleVersion.account_id == account_id, m.RuleVersion.effective_at <= as_of)
        .order_by(m.RuleVersion.version)
    )

    cite = _Sources(dataset_id)
    trades = [
        _trade(cite, position, fills[position.trade_id], plans.get(position.trade_id), as_of)
        for position in positions
    ]
    rules: list[CitedRule] = []
    effective: dict[datetime, bool] = {}  # Whether the version of this time could be read.
    for version in versions:
        try:
            rules.append(_rule(cite, version))
            effective[version.effective_at] = True
        except ValidationError:
            effective[version.effective_at] = False
    trades = [_checked(trade, effective) for trade in trades]
    if wanted.closes and any(cited.rule.config.require_above_sma20 for cited in rules):
        trades = [await _with_bars(session, cite, dataset_id, trade) for trade in trades]
    later = [] if wanted.trade_ids is None else [t for t in wanted.trade_ids if t not in ids]
    return Records(tuple(trades), tuple(rules), tuple(later))


async def _positions(
    session: AsyncSession, account_id: str, dataset_id: str, as_of: datetime, wanted: Selection
) -> list[m.Position]:
    p = m.Position
    query = (
        select(p)
        .join(m.Account, m.Account.account_id == p.account_id)
        .where(
            p.account_id == account_id,
            m.Account.dataset_id == dataset_id,
            p.opened_at <= as_of,
        )
        .order_by(p.opened_at, p.trade_id)
        .limit(LIMIT + 1)
    )
    if wanted.trade_ids is not None:
        query = query.where(p.trade_id.in_(wanted.trade_ids))
    else:
        opened = cast(func.timezone("Asia/Kolkata", p.opened_at), Date)
        if wanted.first:
            query = query.where(opened >= wanted.first)
        if wanted.last:
            query = query.where(opened <= wanted.last)
        if wanted.instrument_id:
            query = query.where(p.instrument_id == wanted.instrument_id)
    found = list(await session.scalars(query))
    if len(found) > LIMIT:
        raise TooManyTrades
    return found


class _Sources:
    """Numbers the sources in the order they are read."""

    def __init__(self, dataset_id: str) -> None:
        self.dataset_id, self.count = dataset_id, 0

    def __call__(self, group: str, record: str, at: datetime, **more: Any) -> Source:
        self.count += 1
        values: dict[str, Any] = {"available_at": india(at), "purpose": "decision"} | more
        return Source(
            id=f"E{self.count}",
            ref=f"{self.dataset_id}/{group}/{record}",
            at=india(at),
            **values,
        )


def _trade(
    cite: _Sources, position: m.Position, rows: Iterable[Any], planned: Any, as_of: datetime
) -> Trade:
    found = Trade(position.trade_id, position.instrument_id, position.opened_at)
    try:
        fills = tuple(
            cite(
                position.trade_id,
                row.Fill.fill_id,
                row.Fill.executed_at,
                purpose="decision" if row.side == "buy" else "outcome",
                details=Fill(
                    fill_id=row.Fill.fill_id,
                    order_id=row.Fill.order_id,
                    side=row.side,
                    quantity=row.Fill.quantity,
                    price=shown(row.Fill.price),
                    executed_at=india(row.Fill.executed_at),
                ),
            )
            for row in rows
        )
        plan = _plan(cite, planned.PlanSnapshot, planned.RuleVersion) if planned else None
    except (ValidationError, ArithmeticError, _Contradiction):
        return replace(found, problem=UNUSABLE)
    found = replace(found, fills=fills, plan=plan)
    # The state column describes today, not as_of, so it is never read.
    closed = position.closed_at is not None and position.closed_at <= as_of
    if found.buys and session_date(found.buys[0].executed_at) != session_date(
        india(position.opened_at)
    ):
        return replace(found, problem="The first purchase and the opening date do not match.")
    if fills and found.left == 0 and not closed:
        return replace(found, problem="The trade is sold out but not recorded as closed.")
    if fills and found.left and closed:
        return replace(found, problem="The trade is recorded as closed but not sold out.")
    return found


class _Contradiction(Exception):
    pass


def _plan(cite: _Sources, plan: m.PlanSnapshot, rule: m.RuleVersion) -> Source:
    """The limit comes from the immutable rule version that the plan refers to."""
    limit = RuleVersion.model_validate(_version(rule)).config.max_risk
    frozen = plan.inputs.get("max_risk", limit)
    if not isinstance(frozen, str) or frozen != limit and Decimal(frozen) != Decimal(limit):
        raise _Contradiction
    return cite(
        plan.trade_id,
        plan.plan_id,
        plan.decision_at,
        details=Plan(
            trade_id=plan.trade_id,
            stop=None if plan.stop is None else shown(plan.stop),
            max_risk=limit,
            rule_version=rule.version,
        ),
    )


def _version(row: m.RuleVersion) -> dict[str, Any]:
    return {
        "rule_id": row.rule_id,
        "version": row.version,
        "effective_at": india(row.effective_at),
        "config": row.config,
    }


def _rule(cite: _Sources, row: m.RuleVersion) -> CitedRule:
    return CitedRule(
        rule=RuleVersion.model_validate(_version(row)),
        source=cite("rules", row.rule_id, row.effective_at),
    )


def _checked(trade: Trade, effective: dict[datetime, bool]) -> Trade:
    """Without a plan the latest rule at entry counts. An unreadable one must not be passed over."""
    if trade.problem or not trade.buys:
        return trade
    entry = datetime.fromisoformat(trade.buys[0].executed_at)
    planned = trade.plan is not None and datetime.fromisoformat(trade.plan.at) <= entry
    latest = max((time for time in effective if time <= entry), default=None)
    if planned or latest is None or effective[latest]:
        return trade
    return replace(trade, rule_problem="The rule version in force at entry could not be read.")


async def _with_bars(session: AsyncSession, cite: _Sources, dataset_id: str, trade: Trade) -> Trade:
    if trade.problem or trade.rule_problem or not trade.buys:
        return trade
    entry = datetime.fromisoformat(trade.buys[0].executed_at)
    try:
        candles = await recent_bars(
            session,
            dataset_id=dataset_id,
            instrument_id=trade.instrument_id,
            interval="1d",
            cutoff=entry,
            count=PERIOD,
        )
        bars = tuple(
            cite(
                "bars",
                candle.id,
                datetime.fromisoformat(candle.at),
                available_at=candle.available_at,
                details=Bar(
                    exchange="NSE",
                    instrument_id=trade.instrument_id,
                    interval="1d",
                    adjustment_basis=SOURCE.basis,
                    **candle.model_dump(include={"open", "high", "low", "close", "volume"}),
                ),
            )
            for candle in candles
        )
    except (CorruptMarketData, ValidationError):
        return replace(trade, rule_problem="The daily closes before entry could not be read.")
    return replace(trade, bars=bars)
