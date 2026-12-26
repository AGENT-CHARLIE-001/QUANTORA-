"""Strict synthetic shapes. One fixed instrument, interval and basis, so Literals suffice."""

import json
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, model_validator

from app.contracts.common import Array, Count, Instant, Price, Wire

# Synthetic, not NSE facts. The window W1 is 12 to 17 November 2026, one bar per session at the
# 15:30 Asia/Kolkata close. The 13th is an invented holiday, the 14th and 15th a weekend. The
# age limit only exercises the check. P2-02 owns the real calendar and staleness policy.
SESSIONS = [
    datetime.fromisoformat(close)
    for close in (
        "2026-11-12T15:30:00+05:30",
        "2026-11-16T15:30:00+05:30",
        "2026-11-17T15:30:00+05:30",
    )
]
MAX_AGE = timedelta(days=3)


class Stale(ValueError):
    """Well formed but too old."""


class ReadBars(Wire):
    """Argument shape from TOOL_PERMISSIONS section 3, limited to the synthetic handles."""

    instrument_ref: Literal["I1"]
    interval_code: Literal["1d"]
    window_ref: Literal["W1"]
    basis: Literal["unadjusted"]


class ReadActions(Wire):
    instrument_ref: Literal["I1"]
    window_ref: Literal["W1"]


def _exact(value: object) -> object:
    # A float has already lost precision and stays invalid under strict validation.
    return str(value) if type(value) in (int, Decimal) else value


ExactPrice = Annotated[Price, BeforeValidator(_exact)]


class Bar(Wire):
    observed_at: Instant
    available_at: Instant
    open: ExactPrice
    high: ExactPrice
    low: ExactPrice
    close: ExactPrice
    volume: Count

    @model_validator(mode="after")
    def possible(self) -> Self:
        low, high = Decimal(self.low), Decimal(self.high)
        if not all(low <= Decimal(p) <= high for p in (self.open, self.close)):
            raise ValueError("impossible candle")
        if datetime.fromisoformat(self.available_at) < datetime.fromisoformat(self.observed_at):
            raise ValueError("available before observed")
        return self


class Series(Wire):
    instrument_id: Literal["I1"]
    symbol: Literal["SYNTH"]
    exchange: Literal["NSE"]
    interval: Literal["1d"]
    currency: Literal["INR"]
    adjustment_basis: Literal["unadjusted"]
    bars: Annotated[Array[Bar], Field(min_length=1, max_length=1000)]


def parse_series(payload: object, as_of: datetime) -> Series:
    series = Series.model_validate(payload)
    times = [datetime.fromisoformat(bar.observed_at) for bar in series.bars]
    if as_of - max(times) > MAX_AGE:
        raise Stale
    # Equality also rejects gaps, duplicates, disorder, wrong spacing and out-of-window bars.
    if times != SESSIONS:
        raise ValueError("not the requested sessions")
    # observed_at <= available_at already holds, so this also rejects future bars.
    if any(datetime.fromisoformat(bar.available_at) > as_of for bar in series.bars):
        raise ValueError("not available at the cut-off")
    return series


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len(result := dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _reject(_: str) -> object:
    raise ValueError("not a JSON number")


def loads(raw: bytes | str) -> object:
    return json.loads(raw, parse_float=Decimal, parse_constant=_reject, object_pairs_hook=_unique)
