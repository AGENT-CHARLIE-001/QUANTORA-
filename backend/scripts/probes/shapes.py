"""Strict synthetic shapes. One fixed instrument, interval and basis, so Literals suffice."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, model_validator

from app.contracts.common import Array, Count, Instant, Price, Wire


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

    @model_validator(mode="after")
    def ordered(self) -> Self:
        times = [datetime.fromisoformat(bar.observed_at) for bar in self.bars]
        if any(later <= earlier for earlier, later in zip(times, times[1:], strict=False)):
            raise ValueError("duplicate or unordered bars")
        return self


def parse_series(payload: object, as_of: datetime) -> Series:
    series = Series.model_validate(payload)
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
