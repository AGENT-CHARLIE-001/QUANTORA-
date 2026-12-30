"""Synthetic seed. Run with the migration role: python -m app.db.seed

Reruns insert only what is missing and never update a row, so learner progress survives.
The dataset content hash covers every session and observation, and dataset rows never change. Any
content change from here on needs a new dataset ID.
Accounts are locked until local setup assigns a password: the stored hash is of a random value
that is discarded here.
"""

import hashlib
import json
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from sqlalchemy import Connection, create_engine, func, insert, select, tuple_

from app.db import models as m
from app.db.engine import URL

IST = ZoneInfo("Asia/Kolkata")
Row = dict[str, Any]

# API_CONTRACTS section 3. Decimal strings, as in RuleConfig.
RULES = {
    "max_risk": "1000.00",
    "max_projected_daily_loss": "3000.00",
    "max_entries": 5,
    "max_exposure_pct": "25.00",
    "earliest_entry_ist": "09:30",
    "require_above_sma20": False,
}
# Separate datasets: ABC trades near 1500 in Q-001 and near 200 in the simulator on the same day.
HISTORY, SIMULATOR = "fixture-v1", "simulator-v1"
QUOTES = [
    ("q7", "2026-12-15T10:00", "200.00"),
    ("q8", "2026-12-15T10:30", "205.00"),
    ("q9", "2026-12-15T15:30", "204.00"),
    ("q10", "2026-12-16T09:15", "203.00"),
    ("q11", "2026-12-16T15:30", "206.00"),
    ("q12", "2026-12-17T15:30", "207.00"),
]


def _at(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=IST)


def _sessions(dataset: str, first: date, last: date) -> list[Row]:
    """Weekdays only. The fictional calendar has no holidays in this window."""
    days = (first + timedelta(n) for n in range((last - first).days + 1))
    return [
        {
            "dataset_id": dataset,
            "session_date": day,
            "opens_at": _at(f"{day}T09:15"),
            "closes_at": _at(f"{day}T15:30"),
        }
        for day in days
        if day.weekday() < 5
    ]


SESSIONS = _sessions(HISTORY, date(2026, 11, 16), date(2026, 12, 15)) + _sessions(
    SIMULATOR, date(2026, 11, 16), date(2026, 12, 18)
)


def _observation(key: str, dataset: str, kind: str, interval: str, at: datetime, data: Row) -> Row:
    return {
        "observation_id": key,
        "dataset_id": dataset,
        "instrument_id": "sim_abc",
        "provider": "fixture-a",
        "mode": "offline_replay",
        "kind": kind,
        "interval_code": interval,
        "basis": "comparable",
        "observed_at": at,
        "available_at": at,
        "source_revision": "v1",
        "data": data,
    }


# Synthetic candles, specified in LLD "Synthetic candles for the dashboard". Whole paise throughout.
Candle = tuple[int, int, int, int, int]  # open, high, low, close, volume
Anchors = list[tuple[int, int]]  # minute after the open, price
HISTORY_DAYS: dict[str, Anchors] = {
    "2026-12-15": [(0, 149000), (60, 150000), (147, 145500), (375, 146200)],
}
SIMULATOR_DAYS: dict[str, Anchors] = {
    "2026-12-15": [(0, 20100), (45, 20000), (75, 20500), (375, 20400)],
    "2026-12-16": [(0, 20300), (375, 20600)],
    "2026-12-17": [(0, 20600), (375, 20700)],
}


def _path(anchors: Anchors, wobble: int) -> list[int]:
    """Prices from minute 0. Exact at each anchor, a line with a small wobble between them."""
    prices = [anchors[0][1]]
    for (a, start), (b, end) in pairwise(anchors):
        prices += [
            start + (end - start) * (n - a) // (b - a) + (37 * n % 11 - 5) * wobble
            for n in range(a + 1, b)
        ]
        prices.append(end)
    return prices


def _candles(prices: list[int], pad: int, volumes: list[int]) -> list[Candle]:
    """Each candle opens at the previous close."""
    return [
        (start, max(start, end) + pad, min(start, end) - pad, end, volume)
        for (start, end), volume in zip(pairwise(prices), volumes, strict=True)
    ]


def _bar(dataset: str, interval: str, at: datetime, candle: Candle) -> Row:
    *prices, volume = candle
    names = ("open", "high", "low", "close")
    data = {k: f"{v // 100}.{v % 100:02d}" for k, v in zip(names, prices, strict=True)}
    key = f"b-{dataset}-{interval}-{at:%Y%m%dT%H%M}"
    return _observation(key, dataset, "bar", interval, at, data | {"volume": volume})


def _bars(
    dataset: str, days: dict[str, Anchors], minute: tuple[int, int], daily: tuple[int, int, int]
) -> list[Row]:
    """Minute bars for the given days, and a daily bar for every session up to the last of them."""
    wobble, pad = minute
    base, step, daily_pad = daily
    sessions = [
        row
        for row in SESSIONS
        if row["dataset_id"] == dataset and row["session_date"].isoformat() <= max(days)
    ]
    count = range(1, len(sessions) + 1)
    closes = [base] + [base + (5 * k % 9 - 4) * step for k in count]
    summaries = _candles(closes, daily_pad, [400000 + 1000 * k for k in count])
    bars = []
    for session, summary in zip(sessions, summaries, strict=True):
        if anchors := days.get(session["session_date"].isoformat()):
            volumes = [1000 + 53 * n % 400 for n in range(1, 376)]
            minutes = _candles(_path(anchors, wobble), pad, volumes)
            for n, candle in enumerate(minutes, 1):
                bars.append(_bar(dataset, "1m", session["opens_at"] + timedelta(minutes=n), candle))
            opens, highs, lows, ends, traded = zip(*minutes, strict=True)
            summary = (opens[0], max(highs), min(lows), ends[-1], sum(traded))
        bars.append(_bar(dataset, "1d", session["closes_at"], summary))
    return bars


OBSERVATIONS = [
    _observation(key, SIMULATOR, "quote", "event", _at(at), {"price": price})
    for key, at, price in QUOTES
]
OBSERVATIONS += _bars(HISTORY, HISTORY_DAYS, (20, 50), (149000, 400, 600))
OBSERVATIONS += _bars(SIMULATOR, SIMULATOR_DAYS, (2, 5), (20000, 50, 80))


def _dataset(dataset_id: str) -> Row:
    content = [row for row in SESSIONS + OBSERVATIONS if row["dataset_id"] == dataset_id]
    canonical = json.dumps(content, default=lambda value: value.isoformat(), sort_keys=True)
    name, version = dataset_id.split("-")
    return {
        "dataset_id": dataset_id,
        "name": name,
        "version": version,
        "provenance": "synthetic",
        "content_hash": hashlib.sha256(canonical.encode()).hexdigest(),
    }


def _account(name: str, principal: str, dataset: str, opening: str, cash: str, at: str) -> Row:
    return {
        "account_id": name,
        "principal_id": principal,
        "dataset_id": dataset,
        "opening_cash": Decimal(opening),
        "cash": Decimal(cash),
        "replay_at": _at(at),
        "revision": 1,
    }


def _execution(n: int, side: str, price: str, at: str) -> tuple[Row, Row, Row]:
    order = {
        "order_id": f"o{n}",
        "account_id": "acct_a",
        "trade_id": "Q-001",
        "side": side,
        "quantity": 100,
        "origin": "seed",
        "executed_at": _at(at),
    }
    fill = {
        "fill_id": f"f{n}",
        "account_id": "acct_a",
        "order_id": f"o{n}",
        "provider": "fixture-a",
        "execution_id": f"x{n}",
        "quantity": 100,
        "price": Decimal(price),
        "executed_at": _at(at),
    }
    entry = {
        "entry_id": f"l{n}",
        "account_id": "acct_a",
        "fill_id": f"f{n}",
        "cash_delta": Decimal(price) * (-100 if side == "buy" else 100),
        "posted_at": _at(at),
    }
    return order, fill, entry


ORDERS, FILLS, LEDGER = zip(
    _execution(1, "buy", "1500.00", "2026-12-15T10:15"),
    _execution(2, "sell", "1455.00", "2026-12-15T11:42"),
    strict=True,
)

# Parents first.
ROWS: list[tuple[type[m.Base], list[Row]]] = [
    (m.Dataset, [_dataset(HISTORY), _dataset(SIMULATOR)]),
    (
        m.Instrument,
        [{"instrument_id": "sim_abc", "exchange": "NSE", "symbol": "ABC", "currency": "INR"}],
    ),
    (m.MarketSession, SESSIONS),
    (m.Observation, OBSERVATIONS),
    (
        m.Principal,
        [
            {
                "principal_id": login,
                "login": login,
                "role": "learner",
                "active": True,
                "token_version": 1,
            }
            for login in ("learner-a", "demo-learner")
        ],
    ),
    (
        m.Account,
        [
            # Opening cash keeps Q-001 exposure at 15%, so planned risk is its only violation.
            _account("acct_a", "learner-a", HISTORY, "1000000.00", "995500.00", "2026-12-15T12:00"),
            _account(
                "acct_demo", "demo-learner", SIMULATOR, "100000.00", "100000.00", "2026-12-15T10:00"
            ),
        ],
    ),
    (
        m.RuleVersion,
        [
            {
                "rule_id": f"rule_{account}_v1",
                "account_id": account,
                "version": 1,
                "effective_at": _at("2026-11-16T09:15"),
                "config": RULES,
            }
            for account in ("acct_a", "acct_demo")
        ],
    ),
    (
        m.Position,
        [
            {
                "trade_id": "Q-001",
                "account_id": "acct_a",
                "instrument_id": "sim_abc",
                "segment": "intraday",
                "state": "closed",
                "original_qty": 100,
                "open_qty": 0,
                "opened_at": _at("2026-12-15T10:15"),
                "closed_at": _at("2026-12-15T11:42"),
                "origin": "historical",
            }
        ],
    ),
    (
        m.PlanSnapshot,
        [
            {
                "plan_id": "plan_q001",
                "account_id": "acct_a",
                "trade_id": "Q-001",
                "rule_id": "rule_acct_a_v1",
                "decision_at": _at("2026-12-15T10:10"),
                "stop": Decimal("1480.00"),
                "inputs": {"entry": "1500.00", "quantity": 100, "max_risk": "1000.00"},
            }
        ],
    ),
    (m.PaperOrder, list(ORDERS)),
    (m.Fill, list(FILLS)),
    (m.LedgerEntry, list(LEDGER)),
]
# Credentials and account progress may legitimately differ from the seed after first use.
MUTABLE = (m.Principal, m.Account)
LOCK = 0x5EED


def _differs(found: Any, wanted: Any) -> bool:
    """Python calls 5 and 5.0 equal, and False and 0. In stored JSON they are different values."""
    if isinstance(wanted, dict):
        return json.dumps(found, sort_keys=True) != json.dumps(wanted, sort_keys=True)
    return bool(found != wanted)


def seed(connection: Connection) -> None:
    """Insert missing rows in the caller's transaction. Fail if an immutable row differs."""
    # Two concurrent seeds would otherwise conflict on secondary unique keys.
    connection.execute(select(func.pg_advisory_xact_lock(LOCK)))
    for model, rows in ROWS:
        table = model.metadata.tables[model.__tablename__]
        # One read and one insert per table. Row by row, the bars take seconds.
        names = [column.name for column in table.primary_key]
        wanted = {tuple(row[name] for name in names): row for row in rows}
        query = select(table).where(tuple_(*table.primary_key).in_(wanted))
        for found in connection.execute(query).mappings():
            row = wanted.pop(tuple(found[name] for name in names))
            if model not in MUTABLE and any(_differs(found[key], row[key]) for key in row):
                raise RuntimeError(f"seeded {table.name} row differs from this seed revision")
        missing = list(wanted.values())
        if model is m.Principal:
            missing = [
                row | {"password_hash": PasswordHasher().hash(secrets.token_urlsafe(32))}
                for row in missing
            ]
        if missing:
            connection.execute(insert(table), missing)


def main() -> None:
    engine = create_engine(URL, hide_parameters=True)
    with engine.begin() as connection:
        seed(connection)
    engine.dispose()


if __name__ == "__main__":
    main()
