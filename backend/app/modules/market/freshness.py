"""Freshness of stored market data under D-018, PROVIDER_ARCHITECTURE section 6.

The caller supplies the simulated clock. Nothing here reads a clock, a database or a provider.
State names are internal and never go on the wire.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from app.contracts.common import IST
from app.contracts.market import Interval

MINUTE = timedelta(minutes=1)
STORED_QUOTE_LIMIT = timedelta(seconds=60)

State = Literal["UNAVAILABLE", "FUTURE_DATA", "MARKET_CLOSED", "STALE", "FRESH"]
Phase = Literal["open", "closed", "unknown"]
# interval_code of the newest row. A quote is an event.
Kind = Literal["event"] | Interval


def require_zone(clock: datetime) -> None:
    """Without a zone, the host or the database would guess one and could show future rows."""
    if clock.utcoffset() is None:
        raise ValueError("the clock needs a time zone")


@dataclass(frozen=True, slots=True)
class Stamp:
    """When a row was observed and when a decision could first use it."""

    observed_at: datetime | None
    available_at: datetime | None


@dataclass(frozen=True, slots=True)
class Session:
    day: date
    opens_at: datetime
    closes_at: datetime


class Calendar:
    """The stored sessions of one dataset. Only their rows decide, never the weekday."""

    def __init__(self, sessions: Iterable[Session]) -> None:
        self.sessions = tuple(sorted(sessions, key=lambda session: session.day))

    def phase(self, now: datetime) -> Phase:
        """The opening instant is open and the closing instant is closed."""
        require_zone(now)
        day = now.astimezone(IST).date()
        if not self.sessions or not self.sessions[0].day <= day <= self.sessions[-1].day:
            return "unknown"
        inside = any(session.opens_at <= now < session.closes_at for session in self.sessions)
        return "open" if inside else "closed"

    def last_due(self, now: datetime, interval: Interval) -> datetime | None:
        """Close of the newest bar that must exist. A bar is due at its close."""
        require_zone(now)
        due = None
        for session in self.sessions:
            if session.closes_at <= now:
                due = session.closes_at
            elif interval == "1m" and now >= session.opens_at + MINUTE:
                due = session.opens_at + (now - session.opens_at) // MINUTE * MINUTE
        return due


@dataclass(frozen=True, slots=True)
class Judgement:
    state: State
    # Internal reason code, TOOL_PERMISSIONS section 5.
    code: Literal["OK", "STALE_DATA", "SOURCE_UNAVAILABLE"]
    reason: str
    phase: Phase


def judge(
    now: datetime,
    newest: Stamp | None,
    calendar: Calendar,
    *,
    kind: Kind,
    quote_limit: timedelta,
) -> Judgement:
    """Judge the newest row visible at now, or one row named directly such as a cached one.

    The first match wins. A bar series is never MARKET_CLOSED: it is fresh at any hour while its
    last due bar is present, and the phase stands beside it.

    At a session close the answer is always MARKET_CLOSED, so an automatic close cannot use this
    state. It reads the latest quote at closes_at and checks itself that the quote was observed in
    that session and at most STORED_QUOTE_LIMIT before its close.
    """
    phase = calendar.phase(now)
    if newest is None:
        return Judgement("UNAVAILABLE", "SOURCE_UNAVAILABLE", "no visible value", phase)
    observed, available = newest.observed_at, newest.available_at
    if observed is None or available is None:
        return Judgement("UNAVAILABLE", "SOURCE_UNAVAILABLE", "source time unknown", phase)
    if phase == "unknown":
        return Judgement("UNAVAILABLE", "SOURCE_UNAVAILABLE", "date outside the calendar", phase)
    if max(observed, available) > now:
        reason = "source time ahead of clock"
        return Judgement("FUTURE_DATA", "SOURCE_UNAVAILABLE", reason, phase)
    if kind == "event":
        if phase == "closed":
            return Judgement("MARKET_CLOSED", "OK", "outside trading hours", phase)
        if now - observed > quote_limit:
            return Judgement("STALE", "STALE_DATA", "older than the limit", phase)
        return Judgement("FRESH", "OK", "within the limit", phase)
    due = calendar.last_due(now, kind)
    if due is not None and observed < due:
        return Judgement("STALE", "STALE_DATA", "last due bar missing", phase)
    return Judgement("FRESH", "OK", "last due bar present", phase)
