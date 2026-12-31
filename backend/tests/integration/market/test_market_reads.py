"""The market services against PostgreSQL, signed in as quantora_app."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.contracts import market as wire
from app.db.engine import session_factory
from app.modules.market import freshness, service
from tests.integration.conftest import SetupRows

EXAMPLES = Path(__file__).resolve().parents[4] / "contracts/examples"
HISTORY, SIMULATOR = "fixture-v1", "simulator-v1"
OHLCV = {"open": "10.00", "high": "11.00", "low": "9.00", "close": "10.50", "volume": 5}


def at(clock: str, day: str = "2026-12-15") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}+05:30")


NOON = at("12:00:00")


def example(name: str) -> Any:
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


@pytest_asyncio.fixture
async def session(setup_rows: SetupRows, app_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Asks for setup_rows first, so that the session closes before the added rows are removed."""
    async with session_factory(app_engine)() as session:
        yield session


async def candles(
    session: AsyncSession,
    first: str,
    last: str,
    *,
    interval: str = "1d",
    dataset: str = HISTORY,
    replay_at: datetime = NOON,
    instrument: str = "sim_abc",
    **more: str,
) -> wire.Candles:
    query = {
        "instrument_id": instrument,
        "interval": interval,
        "from_date": first,
        "to_date": last,
    }
    return await service.list_candles(
        session,
        dataset_id=dataset,
        replay_at=replay_at,
        query=wire.CandlesQuery.model_validate(query | more),
    )


async def symbols(
    session: AsyncSession, dataset: str, replay_at: datetime = NOON, prefix: str | None = None
) -> list[str]:
    found = await service.list_instruments(
        session,
        dataset_id=dataset,
        replay_at=replay_at,
        query=wire.InstrumentsQuery(symbol_prefix=prefix) if prefix else wire.InstrumentsQuery(),
    )
    return [item.symbol for item in found.items]


class Market:
    """One added dataset and instrument with rows at chosen times."""

    def __init__(self, setup: SetupRows, **dataset: str) -> None:
        self.setup, self.tag, self.count = setup, setup.tag, 0
        self.dataset = setup.add("datasets", **dataset)["dataset_id"]
        self.instrument = setup.add("instruments")["instrument_id"]

    def row(self, when: datetime, late: int = 0, **changes: Any) -> dict[str, Any]:
        self.count += 1
        return {
            "observation_id": f"o{self.count}_{self.tag}",
            "observed_at": when,
            "available_at": when + timedelta(seconds=late),
            "kind": "bar",
            "interval_code": "1d",
            "data": OHLCV,
        } | changes

    def add(self, *rows: dict[str, Any]) -> None:
        self.setup.add_many("observations", list(rows))

    def quote(self, when: datetime, price: str, late: int = 0, **changes: Any) -> dict[str, Any]:
        base = {"kind": "quote", "interval_code": "event", "data": {"price": price}}
        return self.row(when, late, **(base | changes))


@pytest.fixture
def market(setup_rows: SetupRows) -> Market:
    return Market(setup_rows)


@pytest.mark.asyncio
async def test_seeded_answers_equal_the_published_examples(session: AsyncSession) -> None:
    listing = await service.list_instruments(
        session, dataset_id=HISTORY, replay_at=NOON, query=wire.InstrumentsQuery()
    )
    assert json.loads(listing.model_dump_json()) == example("market-instruments")
    found = await candles(session, "2026-12-10", "2026-12-15")
    assert json.loads(found.model_dump_json()) == example("market-candles")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["market-candles-empty", "market-candles-unavailable"])
async def test_empty_and_unavailable_match_their_examples(
    session: AsyncSession, market: Market, name: str
) -> None:
    wanted = example(name)
    first, last = wanted["from_date"], wanted["to_date"]
    if wanted["series"] is None:
        market.add(market.quote(at("10:00:00"), "10.00"))
        found = await candles(
            session, first, last, dataset=market.dataset, instrument=market.instrument
        )
    else:
        # A weekend inside the seeded series.
        found = await candles(session, "2026-12-12", "2026-12-13")
    assert (found.series is None, found.bars) == (wanted["series"] is None, ())


@pytest.mark.asyncio
async def test_q001_minutes_stop_at_the_clock(session: AsyncSession) -> None:
    found = await candles(session, "2026-12-14", "2026-12-15", interval="1m")
    assert (len(found.bars), found.bars[0].at, found.bars[-1].at) == (
        165,
        "2026-12-15T09:16:00+05:30",
        "2026-12-15T12:00:00+05:30",
    )
    closes = {bar.at[11:16]: bar.close for bar in found.bars}
    assert (closes["10:15"], closes["11:42"]) == ("1500.00", "1455.00")
    assert len((await candles(session, "2025-12-16", "2026-12-15")).bars) == 21


@pytest.mark.asyncio
async def test_a_full_range_holds_two_sessions(session: AsyncSession) -> None:
    late = at("15:30:00", "2026-12-17")
    found = await candles(
        session, "2026-12-16", "2026-12-17", interval="1m", dataset=SIMULATOR, replay_at=late
    )
    assert len(found.bars) == 750


@pytest.mark.asyncio
async def test_the_daily_bar_appears_at_its_close(session: AsyncSession) -> None:
    day = "2026-12-15"
    before = await candles(session, day, day, replay_at=at("15:29:59.999999"))
    after = await candles(session, day, day, replay_at=at("15:30:00"))
    assert (len(before.bars), len(after.bars)) == (0, 1)
    assert before.series is not None
    # An earlier as_of gives the earlier answer at any later clock.
    asked = await candles(session, day, day, replay_at=at("15:30:00"), as_of=before.as_of)
    assert asked.bars == ()


@pytest.mark.asyncio
async def test_a_closed_bar_appears_only_once_it_is_available(
    session: AsyncSession, market: Market
) -> None:
    """The bar closed at 11:59 but became available at noon."""
    ready, late = at("11:58:00"), at("11:59:00")
    market.add(market.row(ready, interval_code="1m"), market.row(late, late=60, interval_code="1m"))
    options = {
        "interval": "1m",
        "dataset": market.dataset,
        "instrument": market.instrument,
    }
    before = NOON - timedelta(microseconds=1)
    cases: list[tuple[dict[str, Any], list[datetime]]] = [
        ({"replay_at": before}, [ready]),
        ({"as_of": before.isoformat()}, [ready]),
        ({}, [ready, late]),
    ]
    for more, wanted in cases:
        found = await candles(session, "2026-12-15", "2026-12-15", **options, **more)
        assert [bar.at for bar in found.bars] == [when.isoformat() for when in wanted]


@pytest.mark.asyncio
async def test_datasets_never_mix(session: AsyncSession, market: Market) -> None:
    history = await candles(session, "2026-12-14", "2026-12-14")
    simulator = await candles(session, "2026-12-14", "2026-12-14", dataset=SIMULATOR)
    assert history.bars[0].id != simulator.bars[0].id
    market.add(market.row(at("15:30:00", "2026-12-14")))
    assert await symbols(session, HISTORY) == ["ABC"]
    assert await symbols(session, market.dataset) == [f"SYM_{market.tag}"]
    for dataset, instrument in [
        (HISTORY, market.instrument),
        (market.dataset, "sim_abc"),
        (HISTORY, "unknown"),
        ("unknown", "sim_abc"),
    ]:
        with pytest.raises(service.InstrumentNotFound):
            await candles(
                session, "2026-12-14", "2026-12-14", dataset=dataset, instrument=instrument
            )


@pytest.mark.asyncio
async def test_visibility_needs_a_bar_or_quote_from_the_source_by_the_clock(
    session: AsyncSession, market: Market
) -> None:
    action = {"type": "split", "ex_date": "2026-12-14", "ratio": "2:1"}
    past = at("15:30:00", "2026-12-14")
    market.add(
        market.row(past, kind="action", interval_code="event", data=action),
        market.row(past, basis="incompatible"),
        market.row(past, provider="fixture-b"),
        market.row(past, mode="connected_evaluation"),
        market.row(at("11:59:59"), late=2, interval_code="1m"),
    )
    assert await symbols(session, market.dataset) == []
    options = {"dataset": market.dataset, "instrument": market.instrument}
    with pytest.raises(service.InstrumentNotFound):
        await candles(session, "2026-12-14", "2026-12-14", **options)
    # One second later the last row is available. The other rows still never appear.
    later = at("12:00:01")
    assert len(await symbols(session, market.dataset, later)) == 1
    found = await candles(session, "2026-12-14", "2026-12-14", replay_at=later, **options)
    assert (found.series, found.bars) == (None, ())


@pytest.mark.asyncio
async def test_prefix_is_literal_and_case_sensitive(
    session: AsyncSession, setup_rows: SetupRows
) -> None:
    market = Market(setup_rows)
    tag = market.tag
    names = ["A%B", "A_B", "AXB", "aXB", "A\\B", "M&M"]
    added = [
        {"instrument_id": f"i{n}_{tag}", "symbol": f"{name}{tag}"} for n, name in enumerate(names)
    ]
    setup_rows.add_many("instruments", added)
    market.add(*(market.quote(NOON, "1", instrument_id=row["instrument_id"]) for row in added))
    for prefix, wanted in {
        "A%": ["A%B"],
        "A_": ["A_B"],
        "A\\": ["A\\B"],
        "%": [],
        "_": [],
        "a": ["aXB"],
        "A": ["A%B", "AXB", "A\\B", "A_B"],  # Code point order.
    }.items():
        found = await symbols(session, market.dataset, prefix=prefix)
        assert found == [name + tag for name in wanted], prefix


@pytest.mark.asyncio
async def test_one_hundred_instruments_fit_and_one_more_is_refused(
    session: AsyncSession, setup_rows: SetupRows
) -> None:
    market = Market(setup_rows)
    added = [
        {"instrument_id": f"i{n:03}_{market.tag}", "symbol": f"S{n:03}_{market.tag}"}
        for n in range(101)
    ]
    setup_rows.add_many("instruments", added)
    quotes = [market.quote(NOON, "1", instrument_id=row["instrument_id"]) for row in added]
    market.add(*quotes[:100])
    assert await symbols(session, market.dataset) == [row["symbol"] for row in added[:100]]
    market.add(quotes[100])
    for prefix in (None, "S"):
        with pytest.raises(service.FieldRefused) as refused:
            await symbols(session, market.dataset, prefix=prefix)
        assert (refused.value.issue.path, refused.value.issue.code) == (
            "symbol_prefix",
            "out_of_range",
        )
    assert len(await symbols(session, market.dataset, prefix="S10")) == 1


@pytest.mark.asyncio
async def test_the_visible_revision_wins(session: AsyncSession, market: Market) -> None:
    """The pinned image sorts like "C" by default. So neither this test nor the prefix test can
    show that the explicit "C" ordering was lost."""
    close = at("15:30:00", "2026-12-14")
    market.add(
        # Greatest name but first available, so availability has to decide.
        market.row(close, source_revision="z1", data=OHLCV | {"close": "10.00"}),
        market.row(close, late=60, source_revision="v2", data=OHLCV | {"close": "10.20"}),
        # Same availability. "v3" is after "V9" in code points, but not in most languages.
        market.row(close, late=120, source_revision="V9", data=OHLCV | {"close": "10.90"}),
        market.row(close, late=120, source_revision="v3", data=OHLCV | {"close": "10.30"}),
    )
    for seconds, wanted in {
        0: "10.00",
        59: "10.00",
        60: "10.20",
        119: "10.20",
        120: "10.30",
    }.items():
        cutoff = close + timedelta(seconds=seconds)
        found = await candles(
            session,
            "2026-12-14",
            "2026-12-14",
            dataset=market.dataset,
            instrument=market.instrument,
            as_of=cutoff.isoformat(),
        )
        assert [bar.close for bar in found.bars] == [wanted]
        recent = await service.recent_bars(
            session,
            dataset_id=market.dataset,
            instrument_id=market.instrument,
            interval="1d",
            cutoff=cutoff,
            count=5,
        )
        assert recent == found.bars


@pytest.mark.asyncio
async def test_two_daily_closes_on_one_date_are_an_error(
    session: AsyncSession, market: Market
) -> None:
    close = at("15:30:00", "2026-12-14")
    market.add(market.row(close), market.row(close + timedelta(minutes=5)))
    options = {"dataset": market.dataset, "instrument": market.instrument}
    with pytest.raises(service.CorruptMarketData):
        await candles(session, "2026-12-14", "2026-12-14", **options)
    # The second close is seen even when only one bar is asked for.
    with pytest.raises(service.CorruptMarketData):
        await service.recent_bars(
            session,
            dataset_id=market.dataset,
            instrument_id=market.instrument,
            interval="1d",
            cutoff=NOON,
            count=1,
        )


@pytest.mark.asyncio
async def test_row_1001_is_an_error(session: AsyncSession, market: Market) -> None:
    start = at("00:00:00", "2026-12-14")
    rows = [market.row(start + timedelta(minutes=n), interval_code="1m") for n in range(1001)]
    options = {"interval": "1m", "dataset": market.dataset, "instrument": market.instrument}
    market.add(*rows[:1000])
    found = await candles(session, "2026-12-14", "2026-12-15", **options)
    assert len(found.bars) == 1000
    market.add(rows[1000])
    with pytest.raises(service.CorruptMarketData):
        await candles(session, "2026-12-14", "2026-12-15", **options)


@pytest.mark.asyncio
async def test_dates_are_india_dates_whatever_the_connection_zone(
    session: AsyncSession, market: Market
) -> None:
    midnight = datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
    market.add(
        market.row(midnight - timedelta(seconds=1), interval_code="1m"),
        market.row(midnight, interval_code="1m"),
    )
    options = {"interval": "1m", "dataset": market.dataset, "instrument": market.instrument}
    for zone in ("UTC", "America/New_York", "Asia/Kolkata"):
        await session.execute(text(f"SET TIME ZONE '{zone}'"))
        for day, wanted in {
            "2026-12-14": ["2026-12-14T23:59:59+05:30"],
            "2026-12-15": ["2026-12-15T00:00:00+05:30"],
        }.items():
            found = await candles(session, day, day, **options)
            assert [bar.at for bar in found.bars] == wanted


@pytest.mark.asyncio
async def test_as_of_before_the_first_bar_is_unavailable_and_not_a_404(
    session: AsyncSession,
) -> None:
    """Visibility follows the replay clock. Only the series follows as_of."""
    found = await candles(session, "2026-12-14", "2026-12-14", as_of="2026-01-01T00:00:00Z")
    assert (found.series, found.bars) == (None, ())


@pytest.mark.asyncio
@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
async def test_extreme_dates_are_empty_and_not_a_failure(session: AsyncSession, day: str) -> None:
    found = await candles(session, day, day)
    assert found.series is not None and found.bars == ()


@pytest.mark.asyncio
async def test_an_offset_that_postgresql_refuses_as_text_still_works(session: AsyncSession) -> None:
    sent = "2026-12-16T06:29:00+23:59"  # The same instant as 12:00 in India.
    found = await candles(session, "2026-12-10", "2026-12-15", as_of=sent)
    assert (found.as_of, len(found.bars)) == (sent, 3)


@pytest.mark.asyncio
async def test_s07_a_late_bar_is_not_replaced(session: AsyncSession, market: Market) -> None:
    """Twenty bars closed before the entry at 10:15, but the last arrived at 10:16."""
    last = at("10:14:00")
    rows = [
        market.row(last - timedelta(minutes=n), late=120 if n == 0 else 0, interval_code="1m")
        for n in range(20)
    ]
    market.add(*rows)

    async def eligible(cutoff: datetime) -> tuple[wire.Candle, ...]:
        return await service.recent_bars(
            session,
            dataset_id=market.dataset,
            instrument_id=market.instrument,
            interval="1m",
            cutoff=cutoff,
            count=20,
        )

    for _ in ("cold", "warm"):
        found = await eligible(at("10:15:00"))
        assert (len(found), found[-1].at) == (19, "2026-12-15T10:13:00+05:30")
    assert len(await eligible(at("10:16:00"))) == 20


@pytest.mark.asyncio
async def test_f04_inputs_are_completed_sessions_of_one_basis(session: AsyncSession) -> None:
    found = await service.recent_bars(
        session, dataset_id=HISTORY, instrument_id="sim_abc", interval="1d", cutoff=NOON, count=21
    )
    # 14 December and the 20 sessions before it, which a 20-session volume average needs.
    assert (len(found), found[-1].at) == (21, "2026-12-14T15:30:00+05:30")
    assert [bar.at for bar in found] == sorted(bar.at for bar in found)
    fewer = await service.recent_bars(
        session, dataset_id=HISTORY, instrument_id="sim_abc", interval="1d", cutoff=NOON, count=5
    )
    assert fewer == found[-5:]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("clock", "quote", "state"),
    [
        (at("09:30:00"), None, "UNAVAILABLE"),
        (at("10:00:00"), "q7", "FRESH"),
        (at("10:01:00"), "q7", "FRESH"),
        (at("10:01:01"), "q7", "STALE"),
        (NOON, "q8", "STALE"),
        (at("15:30:00"), "q9", "MARKET_CLOSED"),
        (at("09:15:00", "2026-12-16"), "q10", "FRESH"),
        (at("11:00:00", "2026-12-12"), None, "UNAVAILABLE"),
        (at("11:00:00", "2026-12-19"), "q12", "UNAVAILABLE"),
    ],
)
async def test_f05_price_is_the_visible_quote_with_its_state(
    session: AsyncSession, clock: datetime, quote: str | None, state: str
) -> None:
    """Bars tie with several quotes, so this also shows that a bar is never taken as a price."""
    found = await service.latest_quote(
        session, dataset_id=SIMULATOR, instrument_id="sim_abc", now=clock
    )
    calendar = await service.load_calendar(session, dataset_id=SIMULATOR)
    judged = freshness.judge(
        clock,
        found.stamp if found else None,
        calendar,
        kind="event",
        quote_limit=freshness.STORED_QUOTE_LIMIT,
    )
    assert (found and found.observation_id, judged.state) == (quote, state)


@pytest.mark.asyncio
@pytest.mark.parametrize(("dataset", "phase"), [(HISTORY, "unknown"), (SIMULATOR, "open")])
async def test_a_calendar_holds_only_its_own_dataset(
    session: AsyncSession, dataset: str, phase: str
) -> None:
    """Only the simulator has a session on 16 December."""
    calendar = await service.load_calendar(session, dataset_id=dataset)
    assert calendar.phase(at("10:00:00", "2026-12-16")) == phase


@pytest.mark.asyncio
async def test_reads_return_only_the_instrument_asked_for(
    session: AsyncSession, market: Market
) -> None:
    other = market.setup.add("instruments", instrument_id=f"x_{market.tag}", symbol=market.tag)
    mine, newer = at("10:00:00"), at("10:01:00")
    split = {"type": "split", "ex_date": "2026-12-14", "ratio": "2:1"}

    def rows(when: datetime, **more: Any) -> list[dict[str, Any]]:
        action = market.row(when, kind="action", interval_code="event", data=split, **more)
        return [
            market.row(when, interval_code="1m", **more),
            market.quote(when, "1", **more),
            action,
        ]

    own = rows(mine)
    market.add(*own, *rows(newer, instrument_id=other["instrument_id"]))
    scope = {"dataset_id": market.dataset, "instrument_id": market.instrument}
    listed = await candles(
        session,
        "2026-12-15",
        "2026-12-15",
        interval="1m",
        dataset=market.dataset,
        instrument=market.instrument,
    )
    recent = await service.recent_bars(session, **scope, interval="1m", cutoff=NOON, count=5)
    quote = await service.latest_quote(session, **scope, now=NOON)
    day = date(2026, 12, 14)
    found = await service.list_actions(session, **scope, first=day, last=day, cutoff=NOON, limit=5)
    bar_id, quote_id, action_id = (row["observation_id"] for row in own)
    assert [bar.id for bar in listed.bars] == [bar.id for bar in recent] == [bar_id]
    assert quote is not None and quote.observation_id == quote_id
    assert [action.observation_id for action in found] == [action_id]


@pytest.mark.asyncio
async def test_recorded_data_is_never_called_synthetic(
    session: AsyncSession, setup_rows: SetupRows
) -> None:
    market = Market(setup_rows, provenance="permitted")
    market.add(market.row(at("15:30:00", "2026-12-14")))
    found = await candles(
        session, "2026-12-14", "2026-12-14", dataset=market.dataset, instrument=market.instrument
    )
    assert found.series is not None and found.series.provenance == "permitted"


@pytest.mark.asyncio
async def test_quote_revisions_and_other_bases(session: AsyncSession, market: Market) -> None:
    ten = at("10:00:00")
    market.add(
        market.quote(ten, "200.00", source_revision="v1"),
        market.quote(ten, "201.00", late=30, source_revision="v2"),
        market.quote(ten + timedelta(seconds=5), "999.00", basis="incompatible"),
    )
    for seconds, price in {29: "200.00", 30: "201.00"}.items():
        found = await service.latest_quote(
            session,
            dataset_id=market.dataset,
            instrument_id=market.instrument,
            now=ten + timedelta(seconds=seconds),
        )
        assert found is not None and found.price == price


class Actions:
    """Actions of one added instrument, with ex-dates in December 2026."""

    def __init__(self, session: AsyncSession, market: Market) -> None:
        self.session, self.market = session, market

    def event(self, key: str, ex_date: str, announced: datetime, **more: Any) -> dict[str, Any]:
        data = {"type": "split", "ex_date": ex_date, "ratio": "2:1"} | more.pop("data", {})
        opening = {
            "kind": "action",
            "interval_code": "event",
            "available_at": announced,
            "source_revision": key,
            "data": data,
        }
        # The effective time of an action may lie after its announcement and after the clock.
        when = datetime.fromisoformat(f"{ex_date}T09:15:00+05:30")
        return self.market.row(when, **(opening | more))

    async def read(
        self,
        cutoff: datetime = NOON,
        first: int = 1,
        last: int = 31,
        dataset: str | None = None,
        limit: int = 10,
    ) -> list[str]:
        found = await self.rows(cutoff, first, last, dataset, limit)
        return [action.source_revision for action in found]

    async def rows(
        self, cutoff: datetime, first: int, last: int, dataset: str | None, limit: int
    ) -> tuple[service.StoredAction, ...]:
        return await service.list_actions(
            self.session,
            dataset_id=dataset or self.market.dataset,
            instrument_id=self.market.instrument,
            first=date(2026, 12, first),
            last=date(2026, 12, last),
            cutoff=cutoff,
            limit=limit,
        )


@pytest.fixture
def actions(session: AsyncSession, market: Market) -> Actions:
    return Actions(session, market)


@pytest.mark.asyncio
async def test_an_action_is_visible_from_its_announcement(actions: Actions) -> None:
    announced = at("18:00:00", "2026-12-10")
    actions.market.add(actions.event("split-1", "2026-12-21", announced))
    assert await actions.read(announced - timedelta(microseconds=1)) == []
    (found,) = await actions.rows(announced, 1, 31, None, 1)
    assert found == service.StoredAction(
        observation_id=f"o1_{actions.market.tag}",
        type="split",
        ex_date=date(2026, 12, 21),
        ratio="2:1",
        provider="fixture-a",
        source_revision="split-1",
        stamp=freshness.Stamp(at("09:15:00", "2026-12-21"), announced),
    )


@pytest.mark.asyncio
async def test_the_window_includes_both_ex_dates(actions: Actions) -> None:
    announced = at("18:00:00", "2026-12-01")
    days = ("2026-12-09", "2026-12-10", "2026-12-14", "2026-12-15", "2028-02-29")
    actions.market.add(*(actions.event(day, day, announced) for day in days))
    assert await actions.read(first=10, last=14) == ["2026-12-10", "2026-12-14"]
    assert await actions.read(first=11, last=13) == []


@pytest.mark.asyncio
async def test_corrections_and_second_events_all_remain(actions: Actions) -> None:
    """Nothing identifies a correction, so none is chosen and no event hides another."""
    day, early, late = "2026-12-14", at("18:00:00", "2026-12-10"), at("18:00:00", "2026-12-11")
    dividend = {"data": {"type": "dividend", "ratio": None}}
    actions.market.add(
        actions.event("a-correction", day, late, data={"ratio": "3:1"}),
        actions.event("split-1", day, early),
        actions.event("dividend-1", day, early, **dividend),
    )
    assert await actions.read(early) == ["dividend-1", "split-1"]
    found = await actions.rows(NOON, 1, 31, None, 3)
    assert [(a.source_revision, a.ratio) for a in found] == [
        ("dividend-1", None),
        ("split-1", "2:1"),
        ("a-correction", "3:1"),
    ]
    with pytest.raises(service.TooManyRows):
        await actions.read(limit=2)


@pytest.mark.asyncio
async def test_actions_stay_in_their_dataset_and_source(actions: Actions) -> None:
    announced = at("18:00:00", "2026-12-10")
    actions.market.add(
        actions.event("other-provider", "2026-12-14", announced, provider="fixture-b"),
        actions.event("other-mode", "2026-12-14", announced, mode="connected_evaluation"),
        actions.event("other-basis", "2026-12-14", announced, basis="unadjusted"),
        # A quote that happens to carry the fields of an action is still not one.
        actions.event("a-quote", "2026-12-09", announced, kind="quote", data={"price": "10.00"}),
    )
    assert await actions.read() == ["other-basis"]
    assert await actions.read(dataset=HISTORY) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ex_date",
    ["soon", "", "infinity", 20261214, "0000-01-01"]
    + ["2026-13-01", "2026-12-32", "2026-00-10", "2026-02-30"],
)
async def test_an_unreadable_ex_date_is_an_error_and_not_an_empty_answer(
    actions: Actions, ex_date: object
) -> None:
    announced = at("18:00:00", "2026-12-10")
    actions.market.add(actions.event("x", "2026-12-14", announced, data={"ex_date": ex_date}))
    windows = {
        date(2026, 12, 14): date(2026, 12, 14),
        date(2026, 12, 1): date(2026, 12, 31),
        date(2026, 1, 1): date(2026, 12, 31),
    }
    for first, last in windows.items():
        with pytest.raises(service.CorruptMarketData):
            await service.list_actions(
                actions.session,
                dataset_id=actions.market.dataset,
                instrument_id=actions.market.instrument,
                first=first,
                last=last,
                cutoff=NOON,
                limit=10,
            )


@pytest.mark.parametrize("data", [{"type": "split", "ex_date": None}, {"type": "split"}])
def test_an_action_without_an_ex_date_cannot_be_stored(market: Market, data: Any) -> None:
    """So no read has to look for one."""
    row = market.row(NOON, kind="action", interval_code="event", data=data)
    with pytest.raises(IntegrityError, match="ck_observations_data"):
        market.add(row)
