"""Owned account queries and immutable rule versions."""

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from .common import (
    MAX_RECORDS,
    Array,
    DateRange,
    ExplicitTrue,
    Id,
    Instant,
    Money,
    NonNegativeMoney,
    Omit,
    Percentage,
    Positive,
    Price,
    Segment,
    Wire,
    require_money,
)

MAX_PAGE = 100


class PortfolioQuery(Wire):
    as_of: Omit[Instant] = None


class Position(Wire):
    trade_id: Id
    instrument_id: Id
    symbol: Id
    segment: Segment
    state: Literal["open", "unresolved"]
    open_qty: Positive
    average_entry: Price
    mark: Price | None
    mark_at: Instant | None
    source: Id | None
    unrealised_gross_pnl: Money | None

    @model_validator(mode="after")
    def consistent_mark(self) -> Self:
        if (self.mark is None) != (self.unrealised_gross_pnl is None):
            raise ValueError("valuation requires mark")
        if self.mark is not None and (self.mark_at is None or self.source is None):
            raise ValueError("mark requires source and time")
        for price in (self.average_entry, self.mark):
            if price is not None:
                require_money((self.open_qty, price))
        return self


class Portfolio(Wire):
    account_id: Id
    account_revision: Positive
    dataset_id: Id
    as_of: Instant
    replay_at: Instant
    simulated: ExplicitTrue
    cash: NonNegativeMoney
    realised_gross_pnl: Money
    unrealised_gross_pnl: Money | None
    equity: Money | None
    positions: Annotated[Array[Position], Field(max_length=MAX_RECORDS)]
    missing_marks: Annotated[Array[Id], Field(max_length=MAX_RECORDS)]

    @model_validator(mode="after")
    def valuation(self) -> Self:
        cutoff = datetime.fromisoformat(self.as_of)
        if cutoff > datetime.fromisoformat(self.replay_at) or any(
            p.mark_at and datetime.fromisoformat(p.mark_at) > cutoff for p in self.positions
        ):
            raise ValueError("future valuation")
        missing = {p.instrument_id for p in self.positions if p.mark is None}
        if set(self.missing_marks) != missing or any(
            (amount is None) != bool(missing) for amount in (self.equity, self.unrealised_gross_pnl)
        ):
            raise ValueError("inconsistent missing marks")
        return self


class TradesQuery(DateRange):
    symbol: Omit[Id] = None
    segment: Omit[Segment] = None
    cursor: Omit[Id] = None
    limit: Annotated[int, Field(ge=1, le=MAX_PAGE)] = 25

    @field_validator("limit", mode="before")
    @classmethod
    def query_limit(cls, value: object) -> object:
        # HTTP query strings carry digits as text. JSON share counts remain strict.
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        return value


class Fill(Wire):
    fill_id: Id
    order_id: Id
    side: Literal["buy", "sell"]
    quantity: Positive
    price: Price
    executed_at: Instant

    @model_validator(mode="after")
    def value_fits(self) -> Self:
        require_money((self.quantity, self.price))
        return self


def require_fill_totals(fills: Iterable[Fill]) -> None:
    """Purchases and proceeds must each fit, and then so does their difference."""
    rows = list(fills)
    for side in ("buy", "sell"):
        require_money(*((f.quantity, f.price) for f in rows if f.side == side))


class Trade(Wire):
    trade_id: Id
    instrument_id: Id
    symbol: Id
    segment: Segment
    state: Literal["open", "unresolved", "closed"]
    opened_at: Instant
    closed_at: Instant | None
    gross_pnl: Money | None
    fills: Annotated[Array[Fill], Field(min_length=1, max_length=MAX_RECORDS)]

    @model_validator(mode="after")
    def closed_values(self) -> Self:
        for value in (self.closed_at, self.gross_pnl):
            if (self.state == "closed") != (value is not None):
                raise ValueError("inconsistent trade closure")
        if self.closed_at and datetime.fromisoformat(self.closed_at) < datetime.fromisoformat(
            self.opened_at
        ):
            raise ValueError("reversed trade chronology")
        require_fill_totals(self.fills)
        return self


class TradePage(Wire):
    items: Annotated[Array[Trade], Field(max_length=MAX_PAGE)]
    next_cursor: Id | None


class RuleConfig(Wire):
    max_risk: Price
    max_projected_daily_loss: Price
    max_entries: Positive
    max_exposure_pct: Percentage
    earliest_entry_ist: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    require_above_sma20: bool


class RuleCommand(Wire):
    expected_version: Positive
    effective_at: Instant
    config: RuleConfig


class RuleVersion(Wire):
    rule_id: Id
    version: Positive
    effective_at: Instant
    config: RuleConfig
