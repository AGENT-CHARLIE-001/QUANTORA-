"""Owned account queries and immutable rule versions."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from .common import (
    Array,
    DateRange,
    ExplicitTrue,
    Id,
    Instant,
    Money,
    Positive,
    Price,
    Segment,
    Wire,
)


class PortfolioQuery(Wire):
    as_of: Instant | None = None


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
        return self


class Portfolio(Wire):
    account_id: Id
    account_revision: Positive
    dataset_id: Id
    as_of: Instant
    replay_at: Instant
    simulated: ExplicitTrue
    cash: Money
    realised_gross_pnl: Money
    unrealised_gross_pnl: Money | None
    equity: Money | None
    positions: Array[Position]
    missing_marks: Array[Id]

    @model_validator(mode="after")
    def valuation(self) -> Self:
        if Decimal(self.cash) < 0:
            raise ValueError("invalid simulated account")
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
    symbol: Id | None = None
    segment: Segment | None = None
    cursor: Id | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 25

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


class Trade(Wire):
    trade_id: Id
    instrument_id: Id
    symbol: Id
    segment: Segment
    state: Literal["open", "unresolved", "closed"]
    opened_at: Instant
    closed_at: Instant | None
    gross_pnl: Money | None
    fills: Annotated[Array[Fill], Field(min_length=1)]

    @model_validator(mode="after")
    def closed_values(self) -> Self:
        for value in (self.closed_at, self.gross_pnl):
            if (self.state == "closed") != (value is not None):
                raise ValueError("inconsistent trade closure")
        if self.closed_at and datetime.fromisoformat(self.closed_at) < datetime.fromisoformat(
            self.opened_at
        ):
            raise ValueError("reversed trade chronology")
        return self


class TradePage(Wire):
    items: Array[Trade]
    next_cursor: Id | None


class RuleConfig(Wire):
    max_risk: Price
    max_projected_daily_loss: Price
    max_entries: Positive
    max_exposure_pct: Price
    earliest_entry_ist: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    require_above_sma20: bool

    @model_validator(mode="after")
    def exposure_bound(self) -> Self:
        if Decimal(self.max_exposure_pct) > 100:
            raise ValueError("exposure percentage above 100")
        return self


class RuleCommand(Wire):
    expected_version: Positive
    effective_at: Instant
    config: RuleConfig


class RuleVersion(Wire):
    rule_id: Id
    version: Positive
    effective_at: Instant
    config: RuleConfig
