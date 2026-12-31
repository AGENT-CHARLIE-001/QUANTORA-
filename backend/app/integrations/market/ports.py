"""Read ports for external market sources. All are inactive and refuse in every mode.

There is no client, address or credential here, so nothing can be sent. A reviewed task that is
authorised to activate a source replaces its port, and adds timeouts and bounded retries there.
"""

from datetime import date, datetime, timedelta
from typing import Literal, NoReturn

from app.contracts.common import IST
from app.contracts.market import Interval
from app.modules.market.freshness import Calendar, require_zone


class SourceRefused(Exception):
    """Internal reason code SOURCE_UNAVAILABLE. Never retried and never replaced by a fixture."""

    code: Literal["SOURCE_UNAVAILABLE"] = "SOURCE_UNAVAILABLE"


class InactivePort:
    """Read-only by shape: history and, for Upstox, a quote. No account or order operation."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def bars(
        self, *, mode: str, instrument_id: str, interval: Interval, first: date, last: date
    ) -> NoReturn:
        self._refuse()

    async def quote(self, *, mode: str, instrument_id: str) -> NoReturn:
        self._refuse()

    def _refuse(self) -> NoReturn:
        # D-015 and D-018: no external market source in any mode that exists today.
        raise SourceRefused(f"{self.name} is not active")


UPSTOX_REST = InactivePort("upstox_rest")
NSE_BHAVCOPY = InactivePort("nse_bhavcopy")
NSE_CASH_MARKET = InactivePort("nse_cash_market")
PORTS = (UPSTOX_REST, NSE_BHAVCOPY, NSE_CASH_MARKET)


def upstox_close(start: datetime, interval: Interval, calendar: Calendar) -> datetime | None:
    """Our bar time is the close. Upstox stamps a candle with its start.

    A daily candle, stamped 00:00, takes the close of its stored session. None refuses a daily
    candle for a date without a session. The caller drops a candle that closes after its clock.
    """
    require_zone(start)
    if interval == "1m":
        return start + timedelta(minutes=1)
    day = start.astimezone(IST).date()
    return next((s.closes_at for s in calendar.sessions if s.day == day), None)
