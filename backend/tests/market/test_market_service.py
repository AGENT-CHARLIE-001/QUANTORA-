"""Checks that need no database: a refused clock costs no query, and corrupt rows never pass.

tests/integration/market runs the same functions against PostgreSQL.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, cast

import pytest
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts import market as wire
from app.db import models as m
from app.modules.market import service
from tests.market.test_market_freshness import at

NOW = at("12:00:00")
QUERY = {
    "instrument_id": "sim_abc",
    "interval": "1d",
    "from_date": "2026-12-10",
    "to_date": "2026-12-15",
}
ABC = m.Instrument(instrument_id="sim_abc", exchange="NSE", symbol="ABC", currency="INR")
GOOD = {"open": "10.00", "high": "11.00", "low": "9.00", "close": "10.50", "volume": 5}


class Answers:
    """Returns prepared results in order. Any further query is an error."""

    def __init__(self, *results: Any) -> None:
        self.results = list(results)

    async def scalar(self, _: object) -> Any:
        return self.results.pop(0)

    async def scalars(self, _: object) -> "Answers":
        return self

    def all(self) -> Any:
        return self.results.pop(0)


def fake(*results: Any) -> AsyncSession:
    return cast(AsyncSession, Answers(*results))


def bar(when: datetime, **changes: Any) -> m.Observation:
    return m.Observation(
        observation_id=f"b{when:%Y%m%dT%H%M}",
        observed_at=when,
        available_at=when,
        data=GOOD | changes,
    )


def candles(session: AsyncSession, **changes: str) -> Any:
    query = wire.CandlesQuery.model_validate(QUERY | changes)
    return service.list_candles(session, dataset_id="d", replay_at=NOW, query=query)


@pytest.mark.asyncio
@pytest.mark.parametrize("as_of", ["2026-12-15T12:00:00.000001+05:30", "2026-12-15T06:30:01Z"])
async def test_a_future_as_of_is_refused_before_any_query(as_of: str) -> None:
    """So a 422 never tells whether the instrument exists."""
    with pytest.raises(service.FieldRefused) as refused:
        await candles(fake(), as_of=as_of)
    assert (refused.value.issue.path, refused.value.issue.code) == ("as_of", "out_of_range")


@pytest.mark.asyncio
async def test_as_of_is_returned_as_sent_and_compared_as_an_instant() -> None:
    sent = "2026-12-15T06:30:00.0Z"
    found = await candles(fake(ABC, [], []), as_of=sent)
    assert found.as_of == sent
    assert found.replay_at == "2026-12-15T12:00:00+05:30"
    assert (await candles(fake(ABC, [], []))).as_of == found.replay_at


@pytest.mark.asyncio
async def test_an_unknown_instrument_is_not_found() -> None:
    with pytest.raises(service.InstrumentNotFound):
        await candles(fake(None))


FRIDAY = at("15:30:00", "2026-12-11")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([bar(FRIDAY), bar(FRIDAY - timedelta(minutes=5))], id="two daily closes"),
        pytest.param([bar(FRIDAY, close=10.5)], id="float price"),
        pytest.param([bar(FRIDAY, close="10.1234567")], id="seven decimals"),
        pytest.param([bar(FRIDAY, close="12.00")], id="close above high"),
        pytest.param([bar(FRIDAY, volume="5")], id="text volume"),
        pytest.param([bar(FRIDAY, volume=2**53)], id="unsafe volume"),
        pytest.param([bar(FRIDAY, close=None)], id="missing price"),
    ],
)
async def test_corrupt_bars_are_an_error_and_never_dropped(rows: Iterable[m.Observation]) -> None:
    rows = list(rows)
    with structlog.testing.capture_logs() as logs, pytest.raises(service.CorruptMarketData) as bad:
        await candles(fake(ABC, rows, "synthetic"))
    assert bad.value.__cause__ is None and bad.value.__suppress_context__
    assert logs == [
        {
            "event": "market_data_corrupt",
            "log_level": "error",
            "dataset_id": "d",
            "instrument_id": "sim_abc",
        }
    ]
    with pytest.raises(service.CorruptMarketData):
        await service.recent_bars(
            fake(rows),
            dataset_id="d",
            instrument_id="sim_abc",
            interval="1d",
            cutoff=NOW,
            count=20,
        )


@pytest.mark.asyncio
async def test_more_than_the_bar_limit_is_an_error() -> None:
    start = at("00:00:00", "2026-12-14")
    rows = [bar(start + timedelta(minutes=n)) for n in range(1001)][::-1]
    days = {"interval": "1m", "from_date": "2026-12-14"}
    found = await candles(fake(ABC, rows[1:], "synthetic"), **days)
    assert len(found.bars) == 1000
    with pytest.raises(service.CorruptMarketData):
        await candles(fake(ABC, rows, "synthetic"), **days)


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [200.0, 200, "0", "-1", "1e3", "NaN", None, "1.1234567"])
async def test_a_quote_price_must_be_a_wire_price(price: object) -> None:
    row = m.Observation(
        observation_id="q", observed_at=NOW, available_at=NOW, data={"price": price}
    )
    with pytest.raises(service.CorruptMarketData):
        await service.latest_quote(fake(row), dataset_id="d", instrument_id="sim_abc", now=NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [{"ex_date": "2026-02-30"}, {"ex_date": "14/12/2026"}, {"type": " "}, {"ratio": 2}],
)
async def test_a_malformed_action_is_an_error_and_never_hidden(change: dict[str, Any]) -> None:
    data = {"type": "split", "ex_date": "2026-12-14", "ratio": "2:1"} | change
    row = m.Observation(
        observation_id="a",
        provider="fixture-a",
        source_revision="v1",
        observed_at=NOW,
        available_at=NOW,
        data=data,
    )
    day = NOW.date()
    with pytest.raises(service.CorruptMarketData):
        await service.list_actions(
            fake([row]),
            dataset_id="d",
            instrument_id="sim_abc",
            first=day,
            last=day,
            cutoff=NOW,
            limit=5,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, -1, 1000])
async def test_recent_bars_has_a_bounded_count(count: int) -> None:
    with pytest.raises(ValueError, match="count"):
        await service.recent_bars(
            fake(), dataset_id="d", instrument_id="i", interval="1d", cutoff=NOW, count=count
        )
