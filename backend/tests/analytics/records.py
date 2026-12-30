"""Short builders for contract records. Times are India times on 2026-12-15 unless dated."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from app.contracts.investigations import Bar, Plan, Source
from app.contracts.portfolio import Fill, RuleConfig, RuleVersion, Trade
from app.modules.analytics.behaviour import CitedTrade
from app.modules.rules.versions import CitedRule

DAY = "2026-12-15"
NOON = "2026-12-15T12:00:00+05:30"
CONFIG = {
    "max_risk": "1000.00",
    "max_projected_daily_loss": "3000.00",
    "max_entries": 5,
    "max_exposure_pct": "25.00",
    "earliest_entry_ist": "09:30",
    "require_above_sma20": False,
}


def at(time: str) -> str:
    """10:15, 10:15:30 or a dated 2026-12-14T10:15."""
    day, _, clock = time.rpartition("T")
    return f"{day or DAY}T{clock if clock.count(':') == 2 else clock + ':00'}+05:30"


def fill(
    key: str,
    side: Literal["buy", "sell"],
    quantity: int,
    price: str,
    time: str,
    *,
    order: str | None = None,
    cite: str | None = None,
    available: str | None = None,
) -> Source:
    details = Fill(
        fill_id=key,
        order_id=order or f"o-{key}",
        side=side,
        quantity=quantity,
        price=price,
        executed_at=at(time),
    )
    return Source(
        id=cite or f"S-{key}",
        ref=f"fixture/{key}",
        at=at(time),
        available_at=at(available or time),
        details=details,
    )


def plan(stop: str | None, time: str, *, version: int = 1, limit: str = "1000.00") -> Source:
    details = Plan(stop=stop, max_risk=limit, rule_version=version)
    return Source(
        id="PLAN", ref="fixture/plan", at=at(time), available_at=at(time), details=details
    )


def rule(version: int = 1, time: str = "2026-11-16T09:15", **changes: Any) -> CitedRule:
    config = RuleConfig.model_validate(CONFIG | changes)
    return CitedRule(
        source=Source(id=f"R{version}", ref=f"fixture/rule-{version}", at=at(time)),
        rule=RuleVersion(
            rule_id=f"rule-{version}", version=version, effective_at=at(time), config=config
        ),
    )


def bar(
    key: str,
    close: str,
    time: str,
    *,
    instrument: str = "sim_abc",
    available: str | None = None,
    interval: str = "1d",
    basis: str = "comparable",
) -> Source:
    details = Bar(
        exchange="NSE",
        instrument_id=instrument,
        interval=interval,
        adjustment_basis=basis,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=1,
    )
    return Source(
        id=key,
        ref=f"fixture/{key}",
        at=at(time),
        available_at=at(available or time),
        details=details,
    )


def closes(prices: list[str], first: str = "2026-11-10") -> list[Source]:
    """One daily bar per calendar day, closing at 15:30."""
    start = datetime.fromisoformat(first)
    return [
        bar(f"B{n}", price, f"{(start + timedelta(n)).date()}T15:30")
        for n, price in enumerate(prices)
    ]


def trade(
    key: str,
    opened: str,
    closed: str | None,
    gross: str = "100.00",
    *,
    value: str = "20000.00",
    segment: Literal["intraday", "delivery"] = "intraday",
) -> CitedTrade:
    """One share bought for value. Closed trades sell it for value plus gross."""
    fills = [fill(f"{key}-b", "buy", 1, value, opened).details]
    if closed:
        price = str(Decimal(value) + Decimal(gross))
        fills.append(fill(f"{key}-s", "sell", 1, price, closed).details)
    return CitedTrade(
        trade=Trade.model_validate(
            {
                "trade_id": key,
                "instrument_id": "sim_abc",
                "symbol": "ABC",
                "segment": segment,
                "state": "closed" if closed else "open",
                "opened_at": at(opened),
                "closed_at": at(closed) if closed else None,
                "gross_pnl": gross if closed else None,
                "fills": fills,
            }
        ),
        evidence=(f"T-{key}",),
    )
