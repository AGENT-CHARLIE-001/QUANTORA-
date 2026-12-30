"""Read-only market data for the dashboard. Stored observations only, never a provider call."""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_core import PydanticCustomError

from .common import (
    Array,
    Count,
    Day,
    Id,
    Instant,
    Omit,
    Price,
    Wire,
    require_price_range,
    session_date,
)

MAX_INSTRUMENTS = 100
# One series call returns at most this many bars (TOOL_PERMISSIONS section 3).
MAX_BARS = 1_000

Interval = Literal["1m", "1d"]
# Calendar dates in one request, counting both ends.
MAX_DAYS: dict[Interval, int] = {"1m": 2, "1d": 366}


class InstrumentsQuery(Wire):
    symbol_prefix: Omit[Annotated[Id, Field(max_length=32)]] = None


class Instrument(Wire):
    instrument_id: Id
    exchange: Literal["NSE"]
    symbol: Id
    currency: Literal["INR"]


class InstrumentList(Wire):
    dataset_id: Id
    replay_at: Instant
    items: Annotated[Array[Instrument], Field(max_length=MAX_INSTRUMENTS)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        keys = [(item.symbol, item.instrument_id) for item in self.items]
        if keys != sorted(keys) or len({item.instrument_id for item in self.items}) != len(keys):
            raise ValueError("instruments must be distinct and in symbol order")
        return self


class Window(Wire):
    """Session dates of bar closes in Asia/Kolkata, both inclusive."""

    interval: Interval
    from_date: Day
    to_date: Day

    @field_validator("to_date")
    @classmethod
    def bounded(cls, value: str, info: ValidationInfo) -> str:
        # An invalid earlier field is already reported and absent here.
        if {"interval", "from_date"} <= info.data.keys():
            days = (date.fromisoformat(value) - date.fromisoformat(info.data["from_date"])).days
            # The error types are the FieldIssue codes for to_date.
            if days < 0:
                raise PydanticCustomError("conflict", "reversed date range")
            if days >= MAX_DAYS[info.data["interval"]]:
                raise PydanticCustomError("out_of_range", "date range too long for the interval")
        return value


class CandlesQuery(Window):
    instrument_id: Id
    as_of: Omit[Instant] = None


class Series(Wire):
    """The one source of every bar in a response. No value means live."""

    provider: Id
    mode: Literal["offline_replay"]
    provenance: Literal["synthetic", "permitted"]
    adjustment_basis: Id


class Candle(Wire):
    """A closed bar. at is its close, and id is the stored observation."""

    id: Id
    at: Instant
    available_at: Instant
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Count

    @model_validator(mode="after")
    def consistent(self) -> Self:
        require_price_range(self.low, self.high, self.open, self.close)
        if datetime.fromisoformat(self.available_at) < datetime.fromisoformat(self.at):
            raise ValueError("bar requires availability at or after close")
        return self


class Candles(Window):
    """One series, ascending by close. A null series means that no bar is visible at as_of."""

    instrument: Instrument
    dataset_id: Id
    as_of: Instant
    replay_at: Instant
    series: Series | None
    bars: Annotated[Array[Candle], Field(max_length=MAX_BARS)]

    @model_validator(mode="after")
    def visible_series(self) -> Self:
        cutoff = datetime.fromisoformat(self.as_of)
        if cutoff > datetime.fromisoformat(self.replay_at):
            raise ValueError("as_of after the replay clock")
        if self.series is None and self.bars:
            raise ValueError("bars require a series")
        # available_at is never before the close, so it covers both limits.
        if any(datetime.fromisoformat(bar.available_at) > cutoff for bar in self.bars):
            raise ValueError("bar not yet visible")
        closes = [datetime.fromisoformat(bar.at) for bar in self.bars]
        days = [session_date(bar.at) for bar in self.bars]
        if any(not self.from_date <= day <= self.to_date for day in days):
            raise ValueError("bar outside the requested dates")
        if any(later <= earlier for earlier, later in zip(closes, closes[1:], strict=False)):
            raise ValueError("bars must be distinct and in time order")
        if self.interval == "1d" and len(set(days)) != len(days):
            raise ValueError("a session date has only one daily bar")
        if len({bar.id for bar in self.bars}) != len(self.bars):
            raise ValueError("duplicate observation")
        return self
