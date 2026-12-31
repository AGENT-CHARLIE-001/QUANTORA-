"""Stored market reads for one authorised account. No provider is ever called.

The caller resolves the account from the credential, reads its dataset_id and replay_at once and
passes both here. Never take either from a request.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, NoReturn

import structlog
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import ColumnElement, Select, and_, exists, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts import market as wire
from app.contracts.common import EARLIEST, IST, Day, FieldIssue, Price, Text, Wire
from app.db import models as m

from .freshness import Calendar, Session, Stamp, require_zone


@dataclass(frozen=True, slots=True)
class Source:
    provider: str
    mode: str
    basis: str


# LLD section 2. When a second source is approved, map each dataset to one source here. Never
# choose by whichever rows exist.
SOURCE = Source("fixture-a", "offline_replay", "comparable")

_PRICE = TypeAdapter[str](Price)
_log = structlog.get_logger(__name__)


class FieldRefused(Exception):
    """422 VALIDATION_ERROR with this one field issue."""

    def __init__(self, issue: FieldIssue) -> None:
        super().__init__(f"{issue.path} {issue.code}")
        self.issue = issue


class InstrumentNotFound(Exception):
    """The generic 404. Unknown and not visible are the same answer."""


class CorruptMarketData(Exception):
    """The generic 500. The rows are never chosen between, dropped, rounded or shortened."""


class TooManyRows(Exception):
    """More rows than the caller allows. Ask for a smaller window. Nothing is ever shortened."""


@dataclass(frozen=True, slots=True)
class StoredQuote:
    observation_id: str
    price: str
    stamp: Stamp


class _ActionData(Wire):
    type: Text
    ex_date: Day
    ratio: Text | None


@dataclass(frozen=True, slots=True)
class StoredAction:
    observation_id: str
    type: str
    ex_date: date
    ratio: str | None
    provider: str
    # Also carries the identifier of the event.
    source_revision: str
    stamp: Stamp


async def list_instruments(
    session: AsyncSession, *, dataset_id: str, replay_at: datetime, query: wire.InstrumentsQuery
) -> wire.InstrumentList:
    """GET /market/instruments."""
    require_zone(replay_at)
    statement = _visible(dataset_id, replay_at)
    if query.symbol_prefix is not None:
        # Unlike LIKE, starts_with has no wildcards.
        statement = statement.where(func.starts_with(m.Instrument.symbol, query.symbol_prefix))
    statement = statement.order_by(
        m.Instrument.symbol.collate("C"), m.Instrument.instrument_id.collate("C")
    ).limit(wire.MAX_INSTRUMENTS + 1)
    found = (await session.scalars(statement)).all()
    if len(found) > wire.MAX_INSTRUMENTS:
        raise FieldRefused(FieldIssue(path="symbol_prefix", code="out_of_range"))
    try:
        return wire.InstrumentList(
            dataset_id=dataset_id,
            replay_at=_instant(replay_at),
            items=tuple(_instrument(row) for row in found),
        )
    except ValidationError:
        _corrupt(dataset_id, None)


async def list_candles(
    session: AsyncSession, *, dataset_id: str, replay_at: datetime, query: wire.CandlesQuery
) -> wire.Candles:
    """GET /market/candles."""
    require_zone(replay_at)
    as_of = replay_at if query.as_of is None else datetime.fromisoformat(query.as_of)
    if as_of > replay_at:
        raise FieldRefused(FieldIssue(path="as_of", code="out_of_range"))
    instrument = await session.scalar(
        _visible(dataset_id, replay_at).where(m.Instrument.instrument_id == query.instrument_id)
    )
    if instrument is None:
        raise InstrumentNotFound
    bars = _bars(dataset_id, query.instrument_id, query.interval, as_of)
    first = datetime.combine(date.fromisoformat(query.from_date), time.min, IST)
    last = datetime.combine(date.fromisoformat(query.to_date), time.max, IST)
    rows = await _rows(
        session,
        bars.where(
            # The first supported date begins before the first instant that UTC can hold.
            m.Observation.observed_at >= max(first, EARLIEST),
            m.Observation.observed_at <= last,
        ).limit(wire.MAX_BARS + 1),
    )
    # Without a bar in range, any visible bar of this interval still makes the series exist.
    series = None
    if rows or await _rows(session, bars.limit(1)):
        provenance = await session.scalar(
            select(m.Dataset.provenance).where(m.Dataset.dataset_id == dataset_id)
        )
        series = {
            "provider": SOURCE.provider,
            "mode": SOURCE.mode,
            "provenance": provenance,
            "adjustment_basis": SOURCE.basis,
        }
    try:
        # The model refuses row 1,001, two daily bars on one date and any value the wire cannot
        # carry.
        return wire.Candles.model_validate(
            {
                "instrument": _instrument(instrument),
                "dataset_id": dataset_id,
                "interval": query.interval,
                "from_date": query.from_date,
                "to_date": query.to_date,
                "as_of": query.as_of or _instant(replay_at),
                "replay_at": _instant(replay_at),
                "series": series,
                "bars": [_candle(row) for row in reversed(rows)],
            }
        )
    except ValidationError:
        _corrupt(dataset_id, query.instrument_id)


async def recent_bars(
    session: AsyncSession,
    *,
    dataset_id: str,
    instrument_id: str,
    interval: wire.Interval,
    cutoff: datetime,
    count: int,
) -> tuple[wire.Candle, ...]:
    """At most count bars that a decision at cutoff could use, ascending by close.

    A caller that needs 20 bars and gets 19 has an unknown result, never an older substitute.
    """
    require_zone(cutoff)
    if not 0 < count < wire.MAX_BARS:
        raise ValueError("count outside the series limit")
    statement = _bars(dataset_id, instrument_id, interval, cutoff)
    # One more row shows a second daily bar on the date of the oldest one returned.
    rows = await _rows(session, statement.limit(count + 1))
    days = [row.observed_at.astimezone(IST).date() for row in rows]
    if interval == "1d" and len(set(days)) != len(days):
        _corrupt(dataset_id, instrument_id)
    try:
        return tuple(wire.Candle.model_validate(_candle(row)) for row in reversed(rows[:count]))
    except ValidationError:
        _corrupt(dataset_id, instrument_id)


async def latest_quote(
    session: AsyncSession, *, dataset_id: str, instrument_id: str, now: datetime
) -> StoredQuote | None:
    """The newest quote visible at now, however old. Judge its stamp before using the price."""
    require_zone(now)
    o = m.Observation
    row = await session.scalar(
        select(o)
        .where(
            _sourced(dataset_id, now),
            o.instrument_id == instrument_id,
            o.kind == "quote",
            o.interval_code == "event",
        )
        .order_by(*_newest_first())
        .limit(1)
    )
    if row is None:
        return None
    try:
        price = _PRICE.validate_python(row.data.get("price"), strict=True)
    except ValidationError:
        _corrupt(dataset_id, instrument_id)
    return StoredQuote(row.observation_id, price, Stamp(row.observed_at, row.available_at))


async def list_actions(
    session: AsyncSession,
    *,
    dataset_id: str,
    instrument_id: str,
    first: date,
    last: date,
    cutoff: datetime,
    limit: int,
) -> tuple[StoredAction, ...]:
    """Every stored corporate action with an ex-date in the window, both ends included.

    An action may be announced before its ex-date, so only available_at decides whether it is
    visible. No document says how a corrected action is recognised, so every visible row is
    returned and none is chosen. Two rows may describe one event. An empty result means that no
    stored action was found, never that none happened. A correction may have moved the ex-date out
    of a narrow window, so never conclude that a returned action is the current one.
    """
    require_zone(cutoff)
    o = m.Observation
    ex_date = o.data["ex_date"].astext.collate("C")
    statement = (
        select(o)
        .where(
            o.dataset_id == dataset_id,
            o.instrument_id == instrument_id,
            # The price basis does not apply to an event, so it is not a reason to hide one.
            o.provider == SOURCE.provider,
            o.mode == SOURCE.mode,
            o.kind == "action",
            o.available_at <= cutoff,
            # A malformed or impossible date must fail below instead of looking like no action.
            # The table itself refuses a missing one.
            or_(
                and_(ex_date >= first.isoformat(), ex_date <= last.isoformat()),
                ex_date.op("!~")("^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
                not_(func.pg_input_is_valid(ex_date, "date")),
            ),
        )
        .order_by(
            ex_date,
            o.available_at,
            o.source_revision.collate("C"),
            o.observation_id.collate("C"),
        )
        .limit(limit + 1)
    )
    rows = await _rows(session, statement)
    if len(rows) > limit:
        raise TooManyRows
    try:
        return tuple(_action(row) for row in rows)
    except ValidationError:
        _corrupt(dataset_id, instrument_id)


async def load_calendar(session: AsyncSession, *, dataset_id: str) -> Calendar:
    # ponytail: reads every session of the dataset, about 250 rows a year. Bound it by date if a
    # dataset ever covers decades.
    rows = await session.scalars(
        select(m.MarketSession).where(m.MarketSession.dataset_id == dataset_id)
    )
    return Calendar(Session(row.session_date, row.opens_at, row.closes_at) for row in rows)


def _sourced(dataset_id: str, cutoff: datetime) -> ColumnElement[bool]:
    """Rows of the one approved source that were observed and available by the cut-off."""
    o = m.Observation
    return (
        (o.dataset_id == dataset_id)
        & (o.provider == SOURCE.provider)
        & (o.mode == SOURCE.mode)
        & (o.basis == SOURCE.basis)
        & (o.observed_at <= cutoff)
        & (o.available_at <= cutoff)
    )


def _newest_first() -> tuple[ColumnElement[Any], ...]:
    o = m.Observation
    return o.observed_at.desc(), o.available_at.desc(), o.source_revision.collate("C").desc()


def _visible(dataset_id: str, replay_at: datetime) -> Select[tuple[m.Instrument]]:
    o = m.Observation
    return select(m.Instrument).where(
        exists().where(
            _sourced(dataset_id, replay_at),
            o.instrument_id == m.Instrument.instrument_id,
            o.kind.in_(("bar", "quote")),
        )
    )


def _bars(
    dataset_id: str, instrument_id: str, interval: wire.Interval, cutoff: datetime
) -> Select[tuple[m.Observation]]:
    """The visible revision of each bar, newest first."""
    o = m.Observation
    return (
        select(o)
        .distinct(o.observed_at)
        .where(
            _sourced(dataset_id, cutoff),
            o.instrument_id == instrument_id,
            o.kind == "bar",
            o.interval_code == interval,
        )
        .order_by(*_newest_first())
    )


async def _rows(
    session: AsyncSession, statement: Select[tuple[m.Observation]]
) -> Sequence[m.Observation]:
    return (await session.scalars(statement)).all()


def _instant(value: datetime) -> str:
    return value.astimezone(IST).isoformat()


def _instrument(row: m.Instrument) -> wire.Instrument:
    names = ("instrument_id", "exchange", "symbol", "currency")
    return wire.Instrument.model_validate({name: getattr(row, name) for name in names})


def _candle(row: m.Observation) -> dict[str, Any]:
    values = {name: row.data.get(name) for name in ("open", "high", "low", "close", "volume")}
    return values | {
        "id": row.observation_id,
        "at": _instant(row.observed_at),
        "available_at": _instant(row.available_at),
    }


def _action(row: m.Observation) -> StoredAction:
    data = _ActionData.model_validate(
        {name: row.data.get(name) for name in ("type", "ex_date", "ratio")}
    )
    return StoredAction(
        row.observation_id,
        data.type,
        date.fromisoformat(data.ex_date),
        data.ratio,
        row.provider,
        row.source_revision,
        Stamp(row.observed_at, row.available_at),
    )


def _corrupt(dataset_id: str, instrument_id: str | None) -> NoReturn:
    """Log identifiers only. Stored values and validation text stay out."""
    _log.error("market_data_corrupt", dataset_id=dataset_id, instrument_id=instrument_id)
    raise CorruptMarketData from None
