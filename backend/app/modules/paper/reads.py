"""GET /portfolio and GET /trades, and the reads behind them and the risk checks.

Every function from read_cash to read_risk_snapshot takes its time as an argument and reads no
clock. Nothing executed later counts. The state of a trade comes from its fills and the calendar at
that time, never from the stored state, which only describes the present.
"""

import hashlib
import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import TypeAdapter
from sqlalchemy import case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts import portfolio as wire
from app.contracts.common import EARLIEST, IST, Id, Positive
from app.core.clock import instant
from app.core.errors import Conflict, Invalid
from app.db import models as m
from app.modules.analytics.amounts import exact, shown
from app.modules.analytics.position import Position, executed, planned_risk, read_position
from app.modules.market.freshness import (
    STORED_QUOTE_LIMIT,
    Calendar,
    Judgement,
    require_zone,
)
from app.modules.market.freshness import judge as judge_row
from app.modules.market.service import StoredQuote, latest_quote, load_calendar
from app.modules.paper.ledger import ist
from app.modules.rules.risk import RiskSnapshot

State = Literal["open", "unresolved", "closed"]


@dataclass(frozen=True, slots=True)
class Holding:
    """One trade as its fills left it at the time of the read."""

    trade_id: str
    instrument_id: str
    symbol: str
    segment: str
    opened_at: datetime
    state: State
    position: Position

    @property
    def quantity(self) -> int:
        return self.position.bought - self.position.sold


def judge(quote: StoredQuote | None, calendar: Calendar, at: datetime) -> Judgement:
    stamp = quote.stamp if quote else None
    return judge_row(at, stamp, calendar, kind="event", quote_limit=STORED_QUOTE_LIMIT)


async def read_cash(session: AsyncSession, *, account_id: str, at: datetime) -> Decimal:
    """Opening cash and every movement executed by this time."""
    require_zone(at)
    moved = (
        select(func.coalesce(func.sum(m.LedgerEntry.cash_delta), Decimal(0)))
        .join(m.Fill, m.Fill.fill_id == m.LedgerEntry.fill_id)
        .where(m.LedgerEntry.account_id == account_id, m.Fill.executed_at <= at)
        .scalar_subquery()
    )
    found: Decimal = (
        await session.scalars(
            select(m.Account.opening_cash + moved).where(m.Account.account_id == account_id)
        )
    ).one()
    return found


async def read_fills(
    session: AsyncSession, *, account_id: str, trade_ids: Collection[str] | None, at: datetime
) -> dict[str, tuple[wire.Fill, ...]]:
    """The fills of these trades, or of all with None, in execution order.

    A trade without a fill by this time is missing from the answer.
    """
    require_zone(at)
    o, f = m.PaperOrder, m.Fill
    query = (
        select(o.trade_id, o.side, f)
        .join(o, o.order_id == f.order_id)
        .where(f.account_id == account_id, o.account_id == account_id, f.executed_at <= at)
        .order_by(f.executed_at, case((o.side == "buy", 0), else_=1), f.fill_id)
    )
    if trade_ids is not None:
        query = query.where(o.trade_id.in_(trade_ids))
    found: defaultdict[str, list[wire.Fill]] = defaultdict(list)
    for trade_id, side, fill in await session.execute(query):
        found[trade_id].append(
            wire.Fill(
                fill_id=fill.fill_id,
                order_id=fill.order_id,
                side=side,
                quantity=fill.quantity,
                price=shown(fill.price),
                executed_at=ist(fill.executed_at),
            )
        )
    return {trade_id: tuple(fills) for trade_id, fills in found.items()}


def _state(row: m.Position, position: Position, calendar: Calendar, at: datetime) -> State:
    """An intraday trade still held at the first close after its entry is unresolved."""
    if position.bought == position.sold:
        return "closed"
    close = next((s.closes_at for s in calendar.sessions if s.closes_at > row.opened_at), None)
    passed = row.segment == "intraday" and close is not None and close <= at
    return "unresolved" if passed else "open"


async def read_holdings(
    session: AsyncSession, *, account_id: str, calendar: Calendar, at: datetime
) -> tuple[Holding, ...]:
    """Every trade with a fill by this time, closed ones included."""
    # ponytail: reads every fill of the account. Sum in SQL if a history ever grows large.
    fills = await read_fills(session, account_id=account_id, trade_ids=None, at=at)
    p, i = m.Position, m.Instrument
    rows = await session.execute(
        select(p, i.symbol)
        .join(i, i.instrument_id == p.instrument_id)
        .where(p.account_id == account_id, p.trade_id.in_(fills))
        .order_by(p.opened_at, p.trade_id)
    )
    found = []
    for row, symbol in rows:
        position = read_position(fills[row.trade_id])
        found.append(
            Holding(
                trade_id=row.trade_id,
                instrument_id=row.instrument_id,
                symbol=symbol,
                segment=row.segment,
                opened_at=row.opened_at,
                state=_state(row, position, calendar, at),
                position=position,
            )
        )
    return tuple(found)


async def read_quotes(
    session: AsyncSession, *, dataset_id: str, held: Sequence[Holding], at: datetime
) -> dict[str, StoredQuote | None]:
    """The latest quote of each instrument, however old."""
    return {
        instrument_id: await latest_quote(
            session, dataset_id=dataset_id, instrument_id=instrument_id, now=at
        )
        for instrument_id in dict.fromkeys(holding.instrument_id for holding in held)
    }


@exact
def _market_value(held: Sequence[Holding], marks: dict[str, str]) -> Decimal:
    return sum((h.quantity * Decimal(marks[h.instrument_id]) for h in held), Decimal(0))


@exact
def _unrealised(holding: Holding, mark: str) -> Decimal:
    """Against the full cost, so an earlier partial sale of a seeded trade counts here."""
    return holding.position.gross + holding.quantity * Decimal(mark)


@exact
def _total(amounts: Collection[Decimal]) -> Decimal:
    return sum(amounts, Decimal(0))


async def read_risk_snapshot(
    session: AsyncSession,
    *,
    account_id: str,
    dataset_id: str,
    instrument_id: str,
    segment: str,
    calendar: Calendar,
    at: datetime,
    evidence: tuple[str, ...],
) -> RiskSnapshot:
    """What the entry checks need to know about the account at this time.

    An amount that depends on a price without a FRESH quote is None, and so is the open risk when
    an open trade has no usable stop. Raises RecordError for contradictory fills.
    """
    holdings = await read_holdings(session, account_id=account_id, calendar=calendar, at=at)
    held = [holding for holding in holdings if holding.state != "closed"]
    quotes = await read_quotes(session, dataset_id=dataset_id, held=held, at=at)
    marks = {
        key: quote.price
        for key, quote in quotes.items()
        if quote is not None and judge(quote, calendar, at).state == "FRESH"
    }
    same = [holding for holding in held if holding.instrument_id == instrument_id]
    cash = await read_cash(session, account_id=account_id, at=at)
    p = m.PlanSnapshot
    plans = await session.execute(
        select(p.trade_id, p.stop).where(
            p.account_id == account_id,
            p.trade_id.in_([holding.trade_id for holding in held]),
            p.decision_at <= at,
        )
    )
    stops = {trade_id: stop for trade_id, stop in plans if stop is not None}
    risks = [
        planned_risk(holding.position, shown(stops[holding.trade_id]))
        for holding in held
        if holding.trade_id in stops
    ]
    known = [risk for risk in risks if isinstance(risk, Decimal)]
    today = at.astimezone(IST).date()
    closed_today = [
        holding.position.gross
        for holding in holdings
        if holding.state == "closed"
        and executed(holding.position.fills[-1]).astimezone(IST).date() == today
    ]
    entries = {
        fill.order_id
        for holding in holdings
        for fill in holding.position.buys
        if executed(fill).astimezone(IST).date() == today
    }
    active: Literal["none", "open", "unresolved"] = "none"
    for holding in same:
        if holding.segment == segment and holding.state != "closed":
            active = holding.state
    priced = all(holding.instrument_id in marks for holding in held)
    return RiskSnapshot(
        evidence=evidence,
        cash=shown(cash),
        equity=shown(_total([cash, _market_value(held, marks)])) if priced else None,
        exposure=shown(_market_value(same, marks)) if not same or instrument_id in marks else None,
        realised_today=shown(_total(closed_today)),
        open_risk=shown(_total(known)) if len(known) == len(held) else None,
        entries=len(entries),
        active_position=active,
    )


async def portfolio(
    session: AsyncSession, *, account_id: str, query: wire.PortfolioQuery
) -> wire.Portfolio:
    account = (
        await session.scalars(select(m.Account).where(m.Account.account_id == account_id))
    ).one()
    at = account.replay_at if query.as_of is None else instant(query.as_of)
    if at > account.replay_at:
        raise Invalid(fields=[("as_of", "out_of_range")])
    dataset_id = account.dataset_id
    calendar = await load_calendar(session, dataset_id=dataset_id)
    holdings = await read_holdings(session, account_id=account_id, calendar=calendar, at=at)
    held = [holding for holding in holdings if holding.state != "closed"]
    quotes = await read_quotes(session, dataset_id=dataset_id, held=held, at=at)
    cash = await read_cash(session, account_id=account_id, at=at)
    marks = {key: quote.price for key, quote in quotes.items() if quote is not None}
    missing = tuple(key for key, quote in quotes.items() if quote is None)
    positions = []
    for holding in held:
        quote = quotes[holding.instrument_id]
        observed = quote.stamp.observed_at if quote else None
        positions.append(
            wire.Position.model_validate(
                {
                    "trade_id": holding.trade_id,
                    "instrument_id": holding.instrument_id,
                    "symbol": holding.symbol,
                    "segment": holding.segment,
                    "state": holding.state,
                    "open_qty": holding.quantity,
                    "average_entry": shown(holding.position.weighted_entry),
                    "mark": quote.price if quote else None,
                    "mark_at": ist(observed) if observed else None,
                    "source": dataset_id if quote else None,
                    "unrealised_gross_pnl": shown(_unrealised(holding, quote.price))
                    if quote
                    else None,
                }
            )
        )
    realised = _total([h.position.gross for h in holdings if h.state == "closed"])
    unrealised = equity = None
    if not missing:
        # An amount that does not fit raises and becomes the generic 500 (W03-D10).
        unrealised = shown(_total([_unrealised(h, marks[h.instrument_id]) for h in held]))
        equity = shown(_total([cash, _market_value(held, marks)]))
    return wire.Portfolio(
        account_id=account_id,
        account_revision=account.revision,
        dataset_id=dataset_id,
        as_of=query.as_of or ist(at),
        replay_at=ist(account.replay_at),
        simulated=True,
        cash=shown(cash),
        realised_gross_pnl=shown(realised),
        unrealised_gross_pnl=unrealised,
        equity=equity,
        positions=tuple(positions),
        missing_marks=missing,
    )


# Last trade ID, account revision, digest of the principal and the filters.
_CURSOR = TypeAdapter[tuple[str, int, str]](tuple[Id, Positive, str])


def _filters(principal_id: str, query: wire.TradesQuery) -> str:
    chosen = [principal_id, query.symbol, query.segment, query.from_date, query.to_date]
    return hashlib.sha256(json.dumps(chosen).encode()).hexdigest()


async def read_trades(
    session: AsyncSession,
    *,
    account_id: str,
    calendar: Calendar,
    at: datetime,
    query: wire.TradesQuery,
    after: tuple[datetime, str] | None,
    limit: int,
) -> tuple[wire.Trade, ...]:
    """Trades opened by this time, newest first, with their fills and state at this time."""
    require_zone(at)
    p, i = m.Position, m.Instrument
    page = (
        select(p, i.symbol)
        .join(i, i.instrument_id == p.instrument_id)
        .where(p.account_id == account_id, p.opened_at <= at)
        .order_by(p.opened_at.desc(), p.trade_id.desc())
        .limit(limit)
    )
    if query.symbol is not None:
        page = page.where(i.symbol == query.symbol)
    if query.segment is not None:
        page = page.where(p.segment == query.segment)
    if query.from_date is not None:
        first = datetime.combine(date.fromisoformat(query.from_date), time.min, IST)
        # The first supported date begins before the first instant that UTC can hold.
        page = page.where(p.opened_at >= max(first, EARLIEST))
    if query.to_date is not None:
        last = datetime.combine(date.fromisoformat(query.to_date), time.max, IST)
        page = page.where(p.opened_at <= last)
    if after is not None:
        page = page.where(tuple_(p.opened_at, p.trade_id) < after)
    rows = (await session.execute(page)).all()
    fills = await read_fills(
        session, account_id=account_id, trade_ids=[row.trade_id for row, _ in rows], at=at
    )
    found = []
    for row, symbol in rows:
        # Without a fill the records contradict each other. That is a 500, not a shorter list.
        position = read_position(fills.get(row.trade_id, ()))
        state = _state(row, position, calendar, at)
        found.append(
            wire.Trade.model_validate(
                {
                    "trade_id": row.trade_id,
                    "instrument_id": row.instrument_id,
                    "symbol": symbol,
                    "segment": row.segment,
                    "state": state,
                    "opened_at": ist(row.opened_at),
                    "closed_at": position.fills[-1].executed_at if state == "closed" else None,
                    "gross_pnl": shown(position.gross) if state == "closed" else None,
                    "fills": position.fills,
                }
            )
        )
    return tuple(found)


async def trades(
    session: AsyncSession, *, account_id: str, principal_id: str, query: wire.TradesQuery
) -> wire.TradePage:
    account = (
        await session.scalars(select(m.Account).where(m.Account.account_id == account_id))
    ).one()
    filters = _filters(principal_id, query)
    after = None
    if query.cursor is not None:
        unusable = Invalid(fields=[("cursor", "invalid")])
        try:
            last, revision, bound = _CURSOR.validate_json(
                urlsafe_b64decode(query.cursor), strict=True
            )
        except ValueError:
            raise unusable from None
        if bound != filters:
            raise unusable
        if revision != account.revision:
            raise Conflict(
                "The account changed. Start again from the first page.", code="CURSOR_STALE"
            )
        opened = await session.scalar(
            select(m.Position.opened_at).where(
                m.Position.account_id == account_id, m.Position.trade_id == last
            )
        )
        if opened is None:
            raise unusable
        after = (opened, last)
    found = await read_trades(
        session,
        account_id=account_id,
        calendar=await load_calendar(session, dataset_id=account.dataset_id),
        at=account.replay_at,
        query=query,
        after=after,
        limit=query.limit + 1,
    )
    items, more = found[: query.limit], len(found) > query.limit
    cursor = None
    if more:
        content = json.dumps([items[-1].trade_id, account.revision, filters])
        cursor = urlsafe_b64encode(content.encode()).decode()
    return wire.TradePage(items=items, next_cursor=cursor)
