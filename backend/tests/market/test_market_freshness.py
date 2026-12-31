"""D-018 for stored data. FR numbers are the reviewed policy cases. Expected values are literal.

The live cases of that list are design values for a mode that does not exist, so nothing here
or in the code covers them.
"""

from datetime import UTC, date, datetime, timedelta
from typing import get_args

import pytest

from app.contracts.common import IST
from app.db.seed import QUOTES, SESSIONS, SIMULATOR
from app.modules.market import freshness as f

DAY = "2026-12-15"


def at(clock: str, day: str = DAY) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}+05:30")


def stamp(clock: str, day: str = DAY, available: datetime | None = None) -> f.Stamp:
    return f.Stamp(at(clock, day), available or at(clock, day))


CALENDAR = f.Calendar(
    f.Session(row["session_date"], row["opens_at"], row["closes_at"])
    for row in SESSIONS
    if row["dataset_id"] == SIMULATOR
)
Q = {
    key: f.Stamp(*[datetime.fromisoformat(when).replace(tzinfo=IST)] * 2) for key, when, _ in QUOTES
}
LAST = "2026-12-18"
CODES = {
    "UNAVAILABLE": "SOURCE_UNAVAILABLE",
    "FUTURE_DATA": "SOURCE_UNAVAILABLE",
    "MARKET_CLOSED": "OK",
    "STALE": "STALE_DATA",
    "FRESH": "OK",
}
LATE = stamp("10:00:00", available=at("10:00:50"))


def judge(
    now: datetime,
    newest: f.Stamp | None,
    interval: f.Kind = "event",
    calendar: f.Calendar = CALENDAR,
) -> f.Judgement:
    return f.judge(now, newest, calendar, kind=interval, quote_limit=f.STORED_QUOTE_LIMIT)


@pytest.mark.parametrize(
    ("now", "newest", "state"),
    [
        pytest.param(at("10:00:00"), Q["q7"], "FRESH", id="FR-40"),
        pytest.param(at("10:01:00"), Q["q7"], "FRESH", id="FR-41 60 s"),
        pytest.param(at("10:01:01"), Q["q7"], "STALE", id="FR-42 61 s"),
        pytest.param(at("10:01:00.000001"), Q["q7"], "STALE", id="just over 60 s"),
        pytest.param(at("12:00:00"), stamp("09:15:00"), "STALE", id="FR-43 S08"),
        pytest.param(at("10:00:00"), Q["q8"], "FUTURE_DATA", id="FR-44"),
        pytest.param(
            at("10:00:00"),
            stamp("10:00:00", available=at("10:00:01")),
            "FUTURE_DATA",
            id="FR-45 not yet available",
        ),
        pytest.param(at("15:30:00"), Q["q9"], "MARKET_CLOSED", id="FR-46"),
        pytest.param(at("15:29:59"), stamp("15:29:58"), "FRESH", id="last open second"),
        pytest.param(at("09:15:00", "2026-12-16"), Q["q10"], "FRESH", id="FR-47 opening"),
        pytest.param(at("09:14:59", "2026-12-16"), Q["q9"], "MARKET_CLOSED", id="before opening"),
        pytest.param(at("09:30:00"), None, "UNAVAILABLE", id="FR-48"),
        pytest.param(at("12:00:00"), Q["q8"], "STALE", id="FR-49 never NO_RECENT_TRADE"),
        # The age counts from the observation, however late the quote became available.
        pytest.param(at("10:01:00"), LATE, "FRESH", id="late quote, 60 s"),
        pytest.param(at("10:01:00.000001"), LATE, "STALE", id="late quote, over 60 s"),
        # Two states at once. The earlier one in the policy order wins.
        pytest.param(
            at("11:00:00", "2026-12-21"),
            stamp("10:00:00", "2026-12-22"),
            "UNAVAILABLE",
            id="FR-96 uncovered date and future",
        ),
        pytest.param(at("16:00:00"), Q["q10"], "FUTURE_DATA", id="FR-97 future and closed"),
        pytest.param(at("16:00:00"), Q["q8"], "MARKET_CLOSED", id="FR-98 closed and old"),
        pytest.param(at("16:00:00"), None, "UNAVAILABLE", id="nothing and closed"),
        # The session rows decide, never the weekday.
        pytest.param(
            at("11:00:00", "2026-12-12"), Q["q7"], "FUTURE_DATA", id="Saturday, future row"
        ),
        pytest.param(
            at("11:00:00", "2026-12-12"),
            stamp("15:30:00", "2026-12-11"),
            "MARKET_CLOSED",
            id="FR-100 Saturday inside the rows",
        ),
        pytest.param(at("11:00:00", "2026-12-19"), Q["q12"], "UNAVAILABLE", id="FR-101 Saturday"),
        pytest.param(at("11:00:00", "2026-12-21"), Q["q12"], "UNAVAILABLE", id="FR-102 Monday"),
        pytest.param(at("16:00:00", LAST), Q["q12"], "MARKET_CLOSED", id="FR-104"),
        # The date is the one in India. In UTC both instants fall on the last session's date.
        pytest.param(at("23:59:59", LAST), Q["q12"], "MARKET_CLOSED", id="last covered second"),
        pytest.param(at("00:00:00", "2026-12-19"), Q["q12"], "UNAVAILABLE", id="India midnight"),
        pytest.param(at("11:00:00", "2026-11-15"), Q["q7"], "UNAVAILABLE", id="before the rows"),
    ],
)
def test_stored_quote(now: datetime, newest: f.Stamp | None, state: str) -> None:
    found = judge(now, newest)
    assert (found.state, found.code) == (state, CODES[state])
    # The same instants in UTC give the same answer.
    assert judge(now.astimezone(UTC), newest).state == state


def test_one_quote_is_judged_at_the_clock_it_is_given() -> None:
    """DOC-F3. An investigation passes its as_of, an order the current replay clock."""
    as_of, replay_at = at("10:00:00"), at("12:00:00")
    assert judge(as_of, Q["q7"]).state == "FRESH"
    assert judge(replay_at, Q["q7"]).state == "STALE"


def test_a_weekday_without_a_row_is_closed() -> None:
    """FR-103."""
    without = f.Calendar(s for s in CALENDAR.sessions if s.day != date(2026, 12, 15))
    assert judge(at("10:00:00"), Q["q7"], calendar=without).state == "MARKET_CLOSED"


def test_a_weekend_session_is_open() -> None:
    saturday = f.Session(
        date(2026, 12, 12), at("18:00:00", "2026-12-12"), at("19:00:00", "2026-12-12")
    )
    special = f.Calendar([*CALENDAR.sessions, saturday])
    inside, closing = at("18:30:00", "2026-12-12"), at("19:00:00", "2026-12-12")
    assert judge(inside, f.Stamp(inside, inside), calendar=special).state == "FRESH"
    assert judge(closing, f.Stamp(closing, closing), calendar=special).state == "MARKET_CLOSED"


@pytest.mark.parametrize("calendar", [f.Calendar([])])
@pytest.mark.parametrize("interval", get_args(f.Kind))
def test_an_empty_calendar_covers_nothing(calendar: f.Calendar, interval: f.Kind) -> None:
    found = judge(at("10:00:00"), Q["q7"], interval, calendar)
    assert (found.state, found.phase) == ("UNAVAILABLE", "unknown")


@pytest.mark.parametrize("interval", get_args(f.Kind))
@pytest.mark.parametrize("missing", ["observed_at", "available_at"])
def test_a_missing_time_is_unknown_and_never_stale(missing: str, interval: f.Kind) -> None:
    times = {"observed_at": at("10:00:00"), "available_at": at("10:00:00")} | {missing: None}
    found = judge(at("10:00:00"), f.Stamp(**times), interval)
    assert (found.state, found.code, found.reason) == (
        "UNAVAILABLE",
        "SOURCE_UNAVAILABLE",
        "source time unknown",
    )


@pytest.mark.parametrize(
    ("interval", "now", "newest", "state"),
    [
        ("1m", at("12:00:00"), stamp("12:00:00"), "FRESH"),  # FR-59
        ("1m", at("12:00:59"), stamp("12:00:00"), "FRESH"),
        ("1m", at("12:00:00"), stamp("11:59:00"), "STALE"),  # FR-64 and FR-67, due at its close
        ("1m", at("11:59:59.999999"), stamp("11:59:00"), "FRESH"),
        ("1m", at("11:00:00", LAST), stamp("15:30:00", "2026-12-17"), "STALE"),  # FR-60
        ("1m", at("16:00:00"), stamp("15:30:00"), "FRESH"),  # Any hour, never MARKET_CLOSED.
        ("1m", at("16:00:00"), stamp("15:00:00"), "STALE"),
        ("1m", at("15:30:00"), stamp("15:29:00"), "STALE"),
        ("1m", at("09:15:59", "2026-12-16"), stamp("15:30:00"), "FRESH"),
        ("1m", at("09:16:00", "2026-12-16"), stamp("15:30:00"), "STALE"),
        ("1m", at("11:00:00", "2026-12-13"), stamp("15:30:00", "2026-12-11"), "FRESH"),
        ("1m", at("11:00:00", "2026-12-13"), stamp("15:29:00", "2026-12-11"), "STALE"),
        ("1m", at("11:00:00", "2026-12-19"), stamp("15:30:00", LAST), "UNAVAILABLE"),
        ("1m", at("11:00:30"), stamp("11:01:00"), "FUTURE_DATA"),
        ("1m", at("11:00:30"), stamp("11:00:00", available=at("11:01:00")), "FUTURE_DATA"),
        ("1m", at("11:00:00"), None, "UNAVAILABLE"),
        ("1d", at("12:00:00"), stamp("15:30:00", "2026-12-14"), "FRESH"),  # FR-76
        ("1d", at("15:30:00"), stamp("15:30:00"), "FRESH"),  # FR-77
        ("1d", at("15:30:00"), stamp("15:30:00", "2026-12-14"), "STALE"),  # FR-78
        ("1d", at("15:29:59"), stamp("15:30:00"), "FUTURE_DATA"),  # FR-79
        ("1d", at("11:00:00", "2026-12-13"), stamp("15:30:00", "2026-12-11"), "FRESH"),
        ("1d", at("11:00:00", "2026-12-13"), stamp("15:30:00", "2026-12-10"), "STALE"),
        ("1d", at("11:00:00", "2026-12-21"), stamp("15:30:00", LAST), "UNAVAILABLE"),
    ],
)
def test_stored_series(interval: f.Kind, now: datetime, newest: f.Stamp | None, state: str) -> None:
    found = judge(now, newest, interval)
    assert (found.state, found.code) == (state, CODES[state])


def test_a_short_session_sets_its_own_due_time() -> None:
    """No rule depends on a 15:30 close."""
    day = date(2026, 12, 15)
    short = f.Calendar(
        [
            *(s for s in CALENDAR.sessions if s.day != day),
            f.Session(day, at("10:00:00"), at("11:00:00")),
        ]
    )
    for interval in ("1m", "1d"):
        assert judge(at("15:00:00"), stamp("11:00:00"), interval, short).state == "FRESH"
        assert judge(at("15:00:00"), stamp("10:59:00"), interval, short).state == "STALE"


@pytest.mark.parametrize(
    ("now", "newest", "code", "phase"),
    [
        (at("10:00:00"), Q["q7"], "OK", "open"),
        (at("16:00:00"), Q["q9"], "OK", "closed"),
        (at("12:00:00"), Q["q8"], "STALE_DATA", "open"),
        (at("10:00:00"), Q["q8"], "SOURCE_UNAVAILABLE", "open"),
        (at("09:30:00"), None, "SOURCE_UNAVAILABLE", "open"),
        (at("11:00:00", "2026-12-21"), Q["q12"], "SOURCE_UNAVAILABLE", "unknown"),
    ],
)
def test_every_state_has_a_code_a_reason_and_the_phase(
    now: datetime, newest: f.Stamp | None, code: str, phase: str
) -> None:
    found = judge(now, newest)
    assert (found.code, found.phase) == (code, phase)
    assert found.reason


def test_the_limit_is_an_argument() -> None:
    def state(seconds: int) -> str:
        limit = timedelta(seconds=seconds)
        now = at("10:00:10")
        return f.judge(now, Q["q7"], CALENDAR, kind="event", quote_limit=limit).state

    assert (state(10), state(9)) == ("FRESH", "STALE")
    assert timedelta(seconds=60) == f.STORED_QUOTE_LIMIT


def test_a_clock_without_a_zone_is_refused() -> None:
    naive = datetime(2026, 12, 15, 10)
    for refused in (
        lambda: judge(naive, Q["q7"]),
        lambda: judge(naive, None),
        lambda: CALENDAR.phase(naive),
        lambda: f.Calendar([]).last_due(naive, "1d"),
    ):
        with pytest.raises(ValueError, match="time zone"):
            refused()


def test_no_live_state_exists() -> None:
    assert set(get_args(f.State)) == {
        "UNAVAILABLE",
        "FUTURE_DATA",
        "MARKET_CLOSED",
        "STALE",
        "FRESH",
    }
