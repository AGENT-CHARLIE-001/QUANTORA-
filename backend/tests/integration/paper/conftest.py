"""One added simulation account per desk, driven through the real HTTP stack as quantora_app."""

import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from secrets import token_hex
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from app.contracts.common import Error
from app.contracts.routes import PREFIX
from app.core.http import build_app
from app.core.settings import Settings
from app.modules.access.router import resources
from app.modules.access.service import digest
from app.modules.paper.router import router
from tests.db.world import TABLES, UNRECONCILED, Row
from tests.integration.conftest import SetupRows

Reply = Any  # The test client has its own response class.
DAY = "2026-12-15"
RULES: Row = {
    "max_risk": "1000.00",
    "max_projected_daily_loss": "3000.00",
    "max_entries": 5,
    "max_exposure_pct": "25.00",
    "earliest_entry_ist": "09:30",
    "require_above_sma20": False,
}
SCOPES = ["portfolio:read", "rules:write", "paper:preview", "paper:confirm", "paper:advance"]


def at(clock: str, day: str = DAY) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}+05:30")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with resources(app, Settings.load()):
        yield


@pytest.fixture
def client(setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """After setup_rows, so that every connection is closed before the rows are removed."""
    monkeypatch.setenv("JWT_SIGNING_KEY", token_hex(32))
    app = build_app(Settings.load().allowed_origin, [router], _lifespan)
    with TestClient(app) as client:
        yield client


class Desk:
    """Sessions from Monday 14 to Friday 18 December, rule version 1 and a clock at 10:00."""

    def __init__(
        self,
        setup: SetupRows,
        client: TestClient,
        engine: Engine,
        name: str,
        *,
        cash: str = "100000",
        clock: datetime | None = None,
        days: tuple[int, ...] = (14, 15, 16, 17, 18),
        closes: str = "15:30:00",
        config: Row | None = None,
        instrument: str | None = None,
        ruled: bool = True,
    ) -> None:
        self.setup, self.client, self.engine = setup, client, engine
        self.tag = tag = f"{name}_{setup.tag}"
        self.account_id, self.principal_id = f"acct_{tag}", f"pr_{tag}"
        self.dataset_id, self.rule_id = f"ds_{tag}", f"rule_{tag}"
        setup.add("principals", principal_id=self.principal_id, login=f"{name}-{setup.tag}")
        setup.add("datasets", dataset_id=self.dataset_id, name=self.dataset_id)
        setup.add_many(
            "sessions",
            [
                {
                    "dataset_id": self.dataset_id,
                    "session_date": at("09:15:00", f"2026-12-{day}").date(),
                    "opens_at": at("09:15:00", f"2026-12-{day}"),
                    "closes_at": at(closes, f"2026-12-{day}"),
                }
                for day in days
            ],
        )
        self.symbol = f"S_{tag}"
        self.instrument_id = instrument or self.listed("ins", self.symbol)
        self.clock = clock or at("10:00:00")
        self.cash = Decimal(cash)
        self.account = setup.add(
            "accounts",
            account_id=self.account_id,
            principal_id=self.principal_id,
            dataset_id=self.dataset_id,
            opening_cash=Decimal(cash),
            cash=Decimal(cash),
            replay_at=self.clock,
            revision=1,
        )
        if ruled:
            self.rule(1, at("09:15:00", "2026-11-16"), **(config or {}))
        self.key = self.credential("all", SCOPES)
        self.count = 0

    def rule(self, version: int, effective_at: datetime, **config: Any) -> None:
        """Stored directly, past the service."""
        self.setup.add(
            "rule_versions",
            rule_id=self.rule_id if version == 1 else f"rule{version}_{self.tag}",
            account_id=self.account_id,
            version=version,
            effective_at=effective_at,
            config=RULES | config,
        )

    def listed(self, name: str, symbol: str) -> str:
        key = f"{name}_{self.tag}"
        self.setup.add("instruments", instrument_id=key, symbol=symbol)
        return key

    def credential(self, name: str, scopes: list[str]) -> str:
        key = f"qk_{name}-{self.tag}"
        self.setup.add(
            "api_keys",
            key_id=f"{name}_{self.tag}",
            principal_id=self.principal_id,
            digest=digest(key),
            scopes=scopes,
        )
        return key

    def quote(self, when: datetime, price: str, late: int = 0, **more: Any) -> str:
        self.count += 1
        own = {
            "observation_id": f"q{self.count}_{self.tag}",
            "dataset_id": self.dataset_id,
            "instrument_id": self.instrument_id,
            "observed_at": when,
            "available_at": when + timedelta(seconds=late),
            "data": {"price": price},
        }
        return str(self.setup.add("observations", **(own | more))["observation_id"])

    def trade(
        self,
        name: str,
        *executions: tuple[str, int, str, datetime],
        segment: str = "intraday",
        instrument: str | None = None,
        stop: str | None = "1",
        state: str | None = None,
        ledger: bool = True,
    ) -> str:
        """A stored trade with its orders, fills, ledger and plan, and the cash that they moved."""
        add, own = self.setup.add, {"account_id": self.account_id}
        trade_id = f"{name}_{self.tag}"
        signed = [q if side == "buy" else -q for side, q, _, _ in executions]
        held = sum(signed)
        add(
            "positions",
            trade_id=trade_id,
            **own,
            instrument_id=instrument or self.instrument_id,
            segment=segment,
            state=state or ("open" if held else "closed"),
            original_qty=sum(q for q in signed if q > 0),
            open_qty=held,
            opened_at=executions[0][3],
            closed_at=None if held else executions[-1][3],
        )
        if stop is not None:
            add(
                "plan_snapshots",
                plan_id=f"plan_{trade_id}",
                **own,
                trade_id=trade_id,
                rule_id=self.rule_id,
                decision_at=executions[0][3],
                stop=Decimal(stop),
            )
        for n, (side, quantity, price, when) in enumerate(executions, 1):
            key = f"{n}_{trade_id}"
            add(
                "paper_orders",
                order_id=f"ord{key}",
                **own,
                trade_id=trade_id,
                preview_id=None,
                side=side,
                quantity=quantity,
                origin="seed",
                executed_at=when,
            )
            add(
                "fills",
                fill_id=f"fill{key}",
                **own,
                order_id=f"ord{key}",
                execution_id=f"x{key}",
                quantity=quantity,
                price=Decimal(price),
                executed_at=when,
            )
            if ledger:
                delta = Decimal(price) * (-quantity if side == "buy" else quantity)
                add(
                    "ledger",
                    entry_id=f"led{key}",
                    **own,
                    fill_id=f"fill{key}",
                    cash_delta=delta,
                    posted_at=when,
                )
                self.cash += delta
        self.setup.update("accounts", self.account, cash=self.cash)
        return trade_id

    def call(self, method: str, path: str, *, key: str | None = None, **more: Any) -> Reply:
        headers = {"X-API-Key": self.key} | more.pop("headers", {})
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.client.request(method, PREFIX + path, headers=headers, **more)

    def preview(self, **change: Any) -> Reply:
        body = {
            "instrument_id": self.instrument_id,
            "segment": "intraday",
            "side": "buy",
            "quantity": 100,
            "stop": "190.00",
        } | change
        return self.call("POST", "/paper/previews", json=body)

    def exit(self, trade_id: str, **change: Any) -> Reply:
        body = {
            "instrument_id": self.instrument_id,
            "segment": "intraday",
            "side": "sell",
            "quantity": 100,
            "trade_id": trade_id,
        } | change
        return self.call("POST", "/paper/previews", json=body)

    def confirm(self, preview_id: str, key: str | None = None) -> Reply:
        body = {"preview_id": preview_id, "confirmed": True}
        return self.call("POST", "/paper/orders", key=key or fresh_key(), json=body)

    def advance(self, to: datetime, revision: int, key: str | None = None) -> Reply:
        body = {"expected_revision": revision, "to": to.isoformat()}
        return self.call("POST", "/paper/advance", key=key or fresh_key(), json=body)

    def buy(self, **change: Any) -> Row:
        """A confirmed entry and its receipt."""
        return ok(self.confirm(ok(self.preview(**change))["preview_id"]), 201)

    def move(self, to: datetime) -> Row:
        return ok(self.advance(to, self.stored("accounts")[0]["revision"]))

    def portfolio(self, **query: str) -> Reply:
        return self.call("GET", "/portfolio", params=query)

    def trades(self, **query: Any) -> Reply:
        return self.call("GET", "/trades", params=query)

    def stored(self, table: str) -> list[Row]:
        """The rows of this account, read with the setup role."""
        target = TABLES[table]
        query = select(target).where(target.c.account_id == self.account_id)
        query = query.order_by(target.c.created_at, *target.primary_key)
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(query).mappings()]

    def state(self) -> dict[str, list[Row]]:
        """Everything a paper or rule command could change."""
        names = [
            "accounts",
            "rule_versions",
            "positions",
            "plan_snapshots",
            "previews",
            "paper_orders",
            "fills",
            "ledger",
            "command_receipts",
        ]
        return {name: self.stored(name) for name in names}

    def sql(self, *statements: str, **values: Any) -> None:
        """Change stored rows behind the service, as the setup role. One transaction."""
        names = {"account": self.account_id, "tag": self.tag} | values
        with self.engine.begin() as connection:
            for statement in statements:
                used = {k: v for k, v in names.items() if f":{k}" in statement}
                assert connection.execute(text(statement), used).rowcount == 1, statement

    def unreconciled(self) -> list[tuple[str, str]]:
        """Judged by the database tests' own query, not by the service."""
        mine = {self.account_id}
        mine |= {row["order_id"] for row in self.stored("paper_orders")}
        mine |= {row["trade_id"] for row in self.stored("positions")}
        with self.engine.connect() as connection:
            found = connection.execute(UNRECONCILED).all()
        return [(row.total, row.id) for row in found if row.id in mine]


MakeDesk = Callable[..., Desk]


@pytest.fixture
def make_desk(setup_rows: SetupRows, client: TestClient, setup_engine: Engine) -> MakeDesk:
    def make(name: str = "a", **options: Any) -> Desk:
        return Desk(setup_rows, client, setup_engine, name, **options)

    return make


@pytest.fixture
def desk(make_desk: MakeDesk) -> Desk:
    """The documented example: 200 at 10:00, 205 at 10:30."""
    desk = make_desk()
    desk.quote(at("10:00:00"), "200.00")
    desk.quote(at("10:30:00"), "205.00")
    return desk


@contextmanager
def overlapping(desk: Desk, waiting: int) -> Iterator[None]:
    """Hold the account until this many commands wait for a lock, so that they really overlap.

    Use inside a thread pool: submit the commands in the block and read their answers after it.
    """
    lock = text("SELECT 1 FROM accounts WHERE account_id = :id FOR NO KEY UPDATE")
    count = text(
        "SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted"
        " AND pid IN (SELECT pid FROM pg_stat_activity WHERE datname = current_database())"
    )
    with desk.engine.connect() as holder, desk.engine.connect() as watcher:
        holder.execute(lock, {"id": desk.account_id})
        yield
        end = time.monotonic() + 2.5  # Below the 3 s lock timeout of the application.
        while (found := watcher.scalar(count)) != waiting:
            assert time.monotonic() < end, f"{found} of {waiting} commands wait"
            watcher.rollback()
            time.sleep(0.02)
        holder.rollback()


def fresh_key() -> str:
    return token_hex(16)


def ok(reply: Reply, status: int = 200) -> Row:
    assert reply.status_code == status, reply.text
    body: Row = reply.json()
    return body


def refused(
    reply: Reply, status: int, code: str, fields: list[tuple[str, str]] | None = None
) -> None:
    assert reply.status_code == status, reply.text
    body = Error.model_validate_json(reply.content)
    assert (body.code, body.trace_id) == (code, reply.headers["X-Request-ID"])
    assert [(f.path, f.code) for f in body.fields or ()] == (fields or [])


def states(preview: Row) -> dict[str, str]:
    return {check["rule"]: check["state"] for check in preview["checks"]}
