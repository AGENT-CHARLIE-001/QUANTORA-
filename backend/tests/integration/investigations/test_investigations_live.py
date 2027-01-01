"""The investigation service from HTTP to PostgreSQL and back, signed in as quantora_app."""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from secrets import token_hex
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import Engine, delete, event, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.orm import Session

from app.contracts.common import Error
from app.contracts.investigations import InvestigationCommand, Report
from app.contracts.routes import PREFIX
from app.core import limits
from app.core.errors import NotFound
from app.core.http import Account, build_app
from app.core.settings import Settings
from app.db import models as m
from app.db.engine import session_factory
from app.db.seed import RULES
from app.modules.access.router import resources
from app.modules.access.service import digest
from app.modules.investigations import records, service, store
from app.modules.investigations.router import router
from tests.db.world import Row
from tests.integration.conftest import TABLES, SetupRows

Reply = Any  # The test client has its own response class.
EXAMPLES = Path(__file__).resolve().parents[4] / "contracts/examples"
SCOPES = ["investigations:run", "investigations:read", "portfolio:read"]
CANARY = "canary-5b1e"
J = m.Investigation


def at(clock: str, day: str = "2026-12-15") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}+05:30")


NOON = at("12:00:00")
BUY = ("buy", 100, "1500.00", "10:15:00")
SELL = ("sell", 100, "1455.00", "11:42:00")


def example(name: str) -> Any:
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


class Desk:
    """One added learner with an account, a rule version and a key. Trades as Q-001 by default."""

    def __init__(
        self,
        setup: SetupRows,
        name: str = "a",
        *,
        rules: bool = True,
        scopes: list[str] = SCOPES,
        account: bool = True,
        **config: Any,
    ) -> None:
        self.setup, self.tag = setup, f"{name}-{setup.tag}"
        self.account_id, self.rule_id = f"acct-{self.tag}", f"rule-{self.tag}"
        owner = setup.add("principals", principal_id=f"pr-{self.tag}", login=f"{self.tag}")
        self.principal_id = owner["principal_id"]
        key = f"qk_{self.tag}"
        setup.add(
            "api_keys",
            key_id=f"key-{self.tag}",
            principal_id=self.principal_id,
            digest=digest(key),
            scopes=scopes,
        )
        self.headers = {"X-API-Key": key}
        if account:
            self.row = setup.add(
                "accounts",
                account_id=self.account_id,
                principal_id=self.principal_id,
                dataset_id="fixture-v1",
                replay_at=NOON,
            )
        if account and rules:
            self.rule(1, at("09:15:00", "2026-11-16"), **config)

    def rule(self, version: int, effective_at: datetime, **config: Any) -> str:
        rule_id = self.rule_id if version == 1 else f"{self.rule_id}-{version}"
        self.setup.add(
            "rule_versions",
            rule_id=rule_id,
            account_id=self.account_id,
            version=version,
            effective_at=effective_at,
            config=RULES | config,
        )
        return rule_id

    def trade(
        self,
        name: str = "t",
        *fills: tuple[str, int, str, str],
        day: str = "2026-12-15",
        stop: str | None = "1480.00",
        plan: str | None = "10:10:00",
        closed: bool | None = None,
        opened: str | None = None,
    ) -> str:
        fills = fills or (BUY, SELL)
        trade_id = f"{name}-{self.tag}"
        bought = sum(quantity for side, quantity, *_ in fills if side == "buy")
        left = bought - sum(quantity for side, quantity, *_ in fills if side == "sell")
        done = left == 0 if closed is None else closed
        self.setup.add(
            "positions",
            trade_id=trade_id,
            account_id=self.account_id,
            instrument_id="sim_abc",
            segment="delivery",
            state="closed" if done else "open",
            original_qty=bought,
            open_qty=0 if done else left or bought,
            opened_at=at(opened or fills[0][3], day),
            closed_at=at(fills[-1][3], day) if done else None,
            origin="historical",
        )
        for n, fill in enumerate(fills):
            self.fill(trade_id, n, *fill, day=day)
        if plan:
            self.plan(trade_id, at(plan, day), stop)
        return trade_id

    def fill(
        self, trade_id: str, n: int, side: str, quantity: int, price: str, clock: str, *, day: str
    ) -> None:
        common = {"account_id": self.account_id, "order_id": f"o{n}-{trade_id}"}
        when = {"quantity": quantity, "executed_at": at(clock, day)}
        self.setup.add(
            "paper_orders",
            **common,
            **when,
            trade_id=trade_id,
            side=side,
            origin="seed",
            preview_id=None,
        )
        self.setup.add(
            "fills",
            **common,
            **when,
            fill_id=f"f{n}-{trade_id}",
            execution_id=f"x{n}-{trade_id}",
            price=Decimal(price),
        )

    def plan(self, trade_id: str, when: datetime, stop: str | None, **more: Any) -> None:
        values = {
            "plan_id": f"plan-{trade_id}",
            "account_id": self.account_id,
            "trade_id": trade_id,
            "rule_id": self.rule_id,
            "decision_at": when,
            "stop": None if stop is None else Decimal(stop),
            "inputs": {"max_risk": "1000.00"},
        }
        self.setup.add("plan_snapshots", **(values | more))

    def job(self, name: str = "j", /, **changes: Any) -> store.Job:
        """A stored job, running and with time left unless the changes say otherwise."""
        job = store.Job(
            investigation_id=f"inv-{name}-{self.tag}",
            thread_id=f"th-{name}-{self.tag}",
            trace_id=f"tr-{name}-{self.tag}",
            account_id=self.account_id,
            dataset_id="fixture-v1",
            as_of=NOON,
        )
        own = {"account_id": self.account_id, "thread_id": job.thread_id}
        self.setup.add("threads", **own)
        until = datetime.now(UTC) + timedelta(seconds=60)
        values: Row = {
            **own,
            "investigation_id": job.investigation_id,
            "trace_id": job.trace_id,
            "dataset_id": job.dataset_id,
            "as_of": NOON,
            "deadline_at": until,
            "lease_until": until,
            "lease_owner": "me",
        }
        self.setup.add("investigations", **(values | changes))
        return job

    @property
    def caller(self) -> Account:
        return Account(self.principal_id, frozenset(SCOPES), self.account_id, "fixture-v1", NOON)


PAST = datetime(2026, 12, 31, tzinfo=UTC)
QUEUED: Row = {"status": "queued", "lease_owner": None, "lease_until": None, "lease_epoch": 0}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with resources(app, Settings.load()):
        yield


@pytest.fixture
def client(setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """After setup_rows, so that every connection is closed before the rows are removed."""
    monkeypatch.setenv("JWT_SIGNING_KEY", token_hex(32))
    with TestClient(build_app(Settings.load().allowed_origin, [router], lifespan)) as client:
        yield client


@pytest.fixture
def desk(setup_rows: SetupRows) -> Desk:
    return Desk(setup_rows)


def ask(client: TestClient, desk: Desk, **command: Any) -> Reply:
    return client.post(f"{PREFIX}/investigations", json=command, headers=desk.headers)


def get(client: TestClient, desk: Desk, investigation_id: str) -> Reply:
    return client.get(f"{PREFIX}/investigations/{investigation_id}", headers=desk.headers)


def outcome(client: TestClient, desk: Desk, **command: Any) -> Any:
    """The final answer."""
    accepted = ask(client, desk, **command)
    assert accepted.status_code == 202, accepted.text
    for _ in range(200):
        reply = get(client, desk, accepted.json()["investigation_id"])
        assert reply.status_code == 200, reply.text
        if reply.json()["status"] not in ("queued", "running"):
            return reply.json()
        time.sleep(0.05)
    raise AssertionError("the job did not finish")


def refused(reply: Reply, status: int, code: str) -> Row:
    assert reply.status_code == status, reply.text
    return Error.model_validate_json(reply.content).model_dump(exclude={"trace_id"})


def stored(engine: Engine, desk: Desk, table: type[m.Base] = J) -> list[Row]:
    with engine.connect() as connection:
        rows = connection.execute(
            select(table.__table__).where(table.__table__.c.account_id == desk.account_id)
        )
        return [dict(row._mapping) for row in rows]


@pytest.fixture
def learner(setup_rows: SetupRows, setup_engine: Engine) -> Iterator[Desk]:
    """A key for the seeded learner-a, whose account holds Q-001. Removes the jobs it stored."""
    desk = Desk(setup_rows, "learner", account=False)
    key = f"qk_seeded-{setup_rows.tag}"
    setup_rows.add(
        "api_keys",
        key_id=f"key-seeded-{setup_rows.tag}",
        principal_id="learner-a",
        digest=digest(key),
        scopes=SCOPES,
    )
    desk.headers, desk.account_id = {"X-API-Key": key}, "acct_a"
    yield desk
    own = ("investigation_events", "reports", "evidence", "investigations", "threads")
    with setup_engine.begin() as connection:
        for name in own:
            table = TABLES[name]
            connection.execute(delete(table).where(table.c.account_id == "acct_a"))


def comparable(answer: Any) -> Any:
    """Without generated IDs, refs and plan owners, and with the empty lists the examples omit."""
    report = Report.model_validate(answer).model_dump(mode="json")
    for name in ("investigation_id", "thread_id", "trace_id", "limitations"):
        del report[name]
    for source in report["sources"]:
        del source["ref"]
        source["details"].pop("trade_id", None)
    return report


def test_q001_from_the_database_equals_the_published_example(
    client: TestClient, learner: Desk, setup_engine: Engine
) -> None:
    wanted = example("q-001-completed")
    command = {name: wanted[name] for name in ("workflows", "as_of")}
    found = outcome(client, learner, trade_ids=["Q-001"], question="Why?", **command)
    amounts = {finding["kind"]: finding["inr"] for finding in found["findings"]}
    assert amounts == {
        "gross_pnl": "-4500.00",
        "planned_risk": "2000.00",
        "limit_excess": "1000.00",
        "loss_beyond_plan": "2500.00",
    }
    assert found["limitations"] == wanted["limitations"]
    # The example leaves out the time rule and the rule version that it cites (P203-N1).
    (assessment,) = found["workflow_results"]["F02"]["assessments"]
    extra = assessment["rules"].pop()
    assert (extra["rule"], extra["state"], extra["evidence"]) == (
        "earliest_entry_ist",
        "pass",
        ["E1", "E4"],
    )
    rule = found["sources"].pop()
    assert (rule["id"], rule["ref"]) == ("E4", "fixture-v1/rules/rule_acct_a_v1")
    assert found["sources"][2]["details"]["trade_id"] == "Q-001"
    assert comparable(found) == comparable(wanted)
    evidence = {row["evidence_id"]: row for row in stored(setup_engine, learner, m.Evidence)}
    assert sorted(evidence) == ["E1", "E2", "E3", "E4"]
    assert evidence["E2"]["source_at"] == at("11:42:00")
    events = stored(setup_engine, learner, m.InvestigationEvent)
    assert [(e["seq"], e["kind"]) for e in sorted(events, key=lambda e: e["seq"])] == [
        (1, "queued"),
        (2, "terminal"),
    ]


def test_investigations_q001_fills_are_available_at_executed_at(
    client: TestClient, learner: Desk, setup_engine: Engine
) -> None:
    """DD-F1. The rows were created long after as_of, so created_at would hide every fill."""
    with setup_engine.connect() as connection:
        rows = connection.execute(
            select(m.Fill.fill_id, m.Fill.executed_at, m.Fill.created_at).where(
                m.Fill.account_id == "acct_a"
            )
        ).all()
    assert len(rows) == 2 and all(row.created_at > NOON for row in rows)
    found = outcome(client, learner, workflows=["F01"], trade_ids=["Q-001"], as_of=NOON.isoformat())
    times = {
        source["details"]["fill_id"]: (source["at"], source["available_at"])
        for source in found["sources"]
        if "fill_id" in source["details"]
    }
    for row in rows:
        executed = row.executed_at.astimezone(NOON.tzinfo).isoformat()
        assert times[row.fill_id] == (executed, executed)


def test_a_missing_stop_keeps_the_gross_amount(client: TestClient, desk: Desk) -> None:
    trade = desk.trade(stop=None)
    found = outcome(client, desk, workflows=["F01", "F02"], trade_ids=[trade])
    wanted = example("q-001-missing-stop")
    assert (found["status"], found["findings"]) == ("completed", wanted["findings"])
    review = found["workflow_results"]["F01"]
    assert review == wanted["workflow_results"]["F01"] | {"trade_id": trade, "failed_work": []}
    checked = found["workflow_results"]["F02"]
    assert checked["coverage"] == {"numerator": 0, "denominator": 1}
    assert checked["compliance"]["state"] == "unavailable"
    assert checked["assessments"][0]["state"] == "unknown"
    assert any("No recorded stop" in line for line in found["limitations"])


def test_a_later_fill_or_plan_changes_nothing(client: TestClient, desk: Desk) -> None:
    sold = desk.trade("sold")
    unplanned = desk.trade("unplanned", plan=None)
    command = {"workflows": ["F02"], "trade_ids": [sold, unplanned], "as_of": NOON.isoformat()}
    alone = {"workflows": ["F01"], "trade_ids": [sold], "as_of": NOON.isoformat()}
    before = [outcome(client, desk, **command), outcome(client, desk, **alone)]
    desk.fill(sold, 8, "buy", 50, "9999.00", "12:30:00", day="2026-12-15")
    desk.plan(unplanned, at("12:30:00"), "1400.00")
    desk.rule(2, at("12:30:00"), max_risk="1.00")
    desk.setup.update("accounts", desk.row, replay_at=at("15:00:00"))
    after = [outcome(client, desk, **command), outcome(client, desk, **alone)]
    for report in before + after:
        for name in ("investigation_id", "thread_id", "trace_id"):
            del report[name]
    assert after == before


def test_an_open_trade_is_named_in_words(client: TestClient, desk: Desk) -> None:
    trade = desk.trade()
    early = at("11:00:00").isoformat()
    found = outcome(client, desk, workflows=["F01", "F02"], trade_ids=[trade], as_of=early)
    assert found["status"] == "partial"
    assert found["workflow_results"]["F01"]["open_quantity"] == 100
    (missing,) = found["workflow_results"]["F02"]["unassessed"]
    assert missing["outcome"] == "lookup_failed"
    assert f"The trade was still open at {early}." in missing["reason"]
    assert any(f"{trade} was still open at {early}" in line for line in found["limitations"])


def test_every_selected_trade_has_exactly_one_outcome(client: TestClient, desk: Desk) -> None:
    """Near-identical IDs, each with its own plan, next to trades that cannot be assessed."""
    first, second = desk.trade("t1"), desk.trade("t11", stop="1490.00")
    unknown = desk.trade("unknown", stop=None)
    unruled = desk.trade("unruled", day="2026-11-10", plan=None)
    sold = desk.trade("sold", closed=False)
    later = desk.trade("later", ("buy", 1, "10.00", "13:00:00"), ("sell", 1, "10.00", "13:01:00"))
    chosen = [first, second, unknown, unruled, sold, later]
    found = outcome(client, desk, workflows=["F02"], trade_ids=chosen)
    checked = found["workflow_results"]["F02"]
    states = {item["trade_id"]: item["state"] for item in checked["assessments"]}
    assert states == {first: "violation", second: "pass", unknown: "unknown"}
    assert {item["trade_id"]: item["outcome"] for item in checked["unassessed"]} == {
        unruled: "no_applicable_rule",
        sold: "lookup_failed",
    }
    assert checked["coverage"] == {"numerator": 2, "denominator": 5}
    assert found["status"] == "partial"
    assert any(later in line and "not begun" in line for line in found["limitations"])
    assert found["findings"] == []  # Two trades were assessed, and a finding names none.
    plans = {s["id"]: s["details"] for s in found["sources"] if "stop" in s.get("details", {})}
    assert sorted(plan["trade_id"] for plan in plans.values()) == sorted([first, second, unknown])
    for item in checked["assessments"]:
        cited = {ref for rule in item["rules"] for ref in rule["evidence"]} & set(plans)
        assert [plans[ref]["trade_id"] for ref in cited] == [item["trade_id"]]


def test_a_range_selects_by_the_india_date_of_entry(client: TestClient, desk: Desk) -> None:
    hours = (("buy", 1, "10.00", "00:00:00"), ("sell", 1, "10.00", "23:59:00"))
    days = {day: desk.trade(f"d{day}", *hours, day=f"2026-12-{day}", plan=None) for day in
            ("09", "10", "11", "12")}  # fmt: skip

    def chosen(**asked: Any) -> set[str]:
        found = outcome(client, desk, workflows=["F02"], inputs={"F02": asked})
        checked = found["workflow_results"]["F02"]
        assert {k: v for k, v in checked.items() if k.endswith("_date")} == asked
        return {item["trade_id"] for item in checked["assessments"]}

    assert chosen(from_date="2026-12-10", to_date="2026-12-11") == {days["10"], days["11"]}
    assert chosen(to_date="2026-12-09") == {days["09"]}
    assert chosen() == set(days.values())
    named = outcome(
        client,
        desk,
        workflows=["F02"],
        trade_ids=[days["09"], days["10"]],
        inputs={"F02": {"from_date": "2026-12-10"}},
    )
    (only,) = named["workflow_results"]["F02"]["assessments"]
    assert only["trade_id"] == days["10"]
    assert any(days["09"] in line and "outside" in line for line in named["limitations"])


def test_more_than_100_trades_are_never_cut(client: TestClient, desk: Desk) -> None:
    desk.setup.add_many(
        "positions",
        [
            {
                "trade_id": f"n{n}-{desk.tag}",
                "account_id": desk.account_id,
                "instrument_id": "sim_abc",
                "state": "closed",
                "open_qty": 0,
                "opened_at": at("10:00:00"),
                "closed_at": at("11:00:00"),
            }
            for n in range(101)
        ],
    )
    found = outcome(client, desk, workflows=["F02"], inputs={"F02": {}})
    assert (found["status"], found["error"]["code"]) == ("failed", "SELECTION_REQUIRED")


def test_sma20_cites_the_stored_closes(
    client: TestClient, setup_rows: SetupRows, setup_engine: Engine
) -> None:
    desk = Desk(setup_rows, require_above_sma20=True)
    found = outcome(client, desk, workflows=["F02"], trade_ids=[desk.trade()])
    (assessment,) = found["workflow_results"]["F02"]["assessments"]
    rule = next(rule for rule in assessment["rules"] if rule["rule"] == "above_sma20")
    assert rule["state"] in ("pass", "violation") and len(rule["evidence"]) == 22
    bars = [r for r in stored(setup_engine, desk, m.Evidence) if r["observation_id"]]
    assert len(bars) == 20
    assert all(row["observation_id"].startswith("b-fixture-v1-1d-") for row in bars)
    assert all(row["available_at"] <= at("10:15:00") for row in bars)


def test_an_unreadable_rule_is_not_passed_over(client: TestClient, desk: Desk) -> None:
    desk.rule(2, at("09:00:00"), max_risk=CANARY)
    planned, unplanned = desk.trade("planned"), desk.trade("unplanned", plan=None)
    found = outcome(client, desk, workflows=["F02"], trade_ids=[planned, unplanned])
    checked = found["workflow_results"]["F02"]
    assert [item["trade_id"] for item in checked["assessments"]] == [planned]
    assert [item["trade_id"] for item in checked["unassessed"]] == [unplanned]
    assert CANARY not in json.dumps(found)
    # The review of the trade itself needs no rule.
    alone = outcome(client, desk, workflows=["F01"], trade_ids=[unplanned])
    assert alone["status"] == "completed"


@pytest.mark.parametrize("kind", ["trade", "thread", "investigation"])
def test_a_foreign_id_is_the_same_as_an_unknown_one(
    client: TestClient, desk: Desk, setup_rows: SetupRows, kind: str
) -> None:
    other = Desk(setup_rows, "b")
    job = other.job("theirs", **QUEUED)
    own = desk.trade()
    foreign = {
        "trade": other.trade(),
        "thread": job.thread_id,
        "investigation": job.investigation_id,
    }[kind]
    answers = []
    for name in (foreign, f"unknown-{desk.tag}"):
        if kind == "trade":
            reply = ask(client, desk, workflows=["F02"], trade_ids=[own, name])
        elif kind == "thread":
            reply = ask(client, desk, workflows=["F01"], trade_ids=[own], thread_id=name)
        else:
            reply = get(client, desk, name)
        answers.append(refused(reply, 404, "NOT_FOUND"))
    assert answers[0] == answers[1]
    assert get(client, other, job.investigation_id).status_code == 200


def test_an_own_thread_is_continued(client: TestClient, desk: Desk, setup_engine: Engine) -> None:
    trade = desk.trade()
    first = outcome(client, desk, workflows=["F01"], trade_ids=[trade])
    again = outcome(
        client, desk, workflows=["F01"], trade_ids=[trade], thread_id=first["thread_id"]
    )
    assert again["thread_id"] == first["thread_id"]
    assert len(stored(setup_engine, desk, m.Thread)) == 1
    # A thread alone selects no trade.
    found = outcome(client, desk, workflows=["F02"], thread_id=first["thread_id"])
    assert found["error"]["code"] == "SELECTION_REQUIRED"


@pytest.mark.asyncio
async def test_a_job_and_a_trade_belong_to_one_dataset(
    desk: Desk, app_engine: AsyncEngine, setup_rows: SetupRows
) -> None:
    setup_rows.add("datasets")
    sessions = session_factory(app_engine)
    elsewhere = replace(desk.caller, dataset_id=f"ds_{setup_rows.tag}")
    job = desk.job(**QUEUED)
    trade = desk.trade()
    assert (await service.read(sessions, desk.caller, job.investigation_id)).root.status == "queued"
    with pytest.raises(NotFound):
        await service.read(sessions, elsewhere, job.investigation_id)
    command = InvestigationCommand(workflows=("F01",), trade_ids=(trade,))
    with pytest.raises(NotFound):
        await service.start(sessions, Free(), elsewhere, command)
    async with sessions() as session:
        found = await records.load(
            session,
            account_id=desk.account_id,
            dataset_id=elsewhere.dataset_id,
            as_of=NOON,
            wanted=records.Selection((trade,)),
        )
    assert found.trades == ()


class Free(limits.Limits):
    """No quota."""

    def __init__(self) -> None: ...

    async def investigation(self, principal_id: str) -> None: ...


@pytest.mark.parametrize("workflow", ["F01", "F02", "F03", "F05"])
def test_without_portfolio_read_nothing_is_counted_or_stored(
    client: TestClient, setup_rows: SetupRows, setup_engine: Engine, workflow: str
) -> None:
    desk = Desk(setup_rows, scopes=SCOPES[:2])
    guard = {"instrument_id": "sim_abc", "entry": "10.00", "quantity": 1, "segment": "delivery",
             "stop": "9.00"}  # fmt: skip
    command: Row = {"workflows": [workflow, "F04"], "question": "Why?"}
    if workflow == "F05":
        command["inputs"] = {"F05": guard}
    for trades in ({}, {"trade_ids": ["unknown"]}):
        for _ in range(6):  # More than the quota in all, so a count would give 429.
            refused(ask(client, desk, **command, **trades), 403, "FORBIDDEN")
    assert stored(setup_engine, desk) == []
    # F04 and a plain question read no portfolio, so they pass and then fail as unsupported.
    assert outcome(client, desk, workflows=["F04"], question="Why?")["status"] == "failed"


def test_refused_commands_store_nothing(
    client: TestClient, desk: Desk, setup_rows: SetupRows, setup_engine: Engine
) -> None:
    trade = desk.trade()
    no_account = Desk(setup_rows, "none", account=False)
    command = {"workflows": ["F01"], "trade_ids": [trade]}
    refused(ask(client, no_account, **command), 403, "FORBIDDEN")
    late = (NOON + timedelta(microseconds=1)).isoformat()
    body = refused(ask(client, desk, **command, as_of=late), 422, "VALIDATION_ERROR")
    assert body["fields"] == ({"path": "as_of", "code": "out_of_range"},)
    body = refused(ask(client, desk, **command, instrument_id="other"), 422, "VALIDATION_ERROR")
    assert body["fields"] == ({"path": "instrument_id", "code": "conflict"},)
    guard = {"entry": "99999999999999.00", "quantity": 2, "segment": "delivery", "stop": "1.00"}
    body = refused(
        ask(client, desk, workflows=["F05"], instrument_id="sim_abc", inputs={"F05": guard}),
        422,
        "VALIDATION_ERROR",
    )
    assert stored(setup_engine, desk) == []


def test_an_extreme_offset_reaches_the_database_as_an_instant(
    client: TestClient, desk: Desk, setup_engine: Engine
) -> None:
    """P102-C05-F1. PostgreSQL refuses this text."""
    trade = desk.trade()
    found = outcome(
        client, desk, workflows=["F01"], trade_ids=[trade], as_of="2026-12-16T06:29:00+23:59"
    )
    assert (found["status"], found["as_of"]) == ("completed", NOON.isoformat())
    assert stored(setup_engine, desk)[0]["as_of"] == NOON


def test_an_investigation_counter_lasts_its_whole_window(client: TestClient, desk: Desk) -> None:
    """P205A-F2. A counter gone before its minute ends would allow more investigations."""
    if (left := 60 - time.time() % 60) < 20:
        time.sleep(left)
    settings = Settings.load()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    for _ in range(2):
        before = time.monotonic()
        assert ask(client, desk, question="Why?").status_code == 202
        (key,) = redis.scan_iter(f"{settings.redis_prefix}q:v1:limit:{desk.principal_id}:*")
        # The time that passed is measured, so a slow computer cannot fail this.
        assert redis.pttl(key) / 1000 + time.monotonic() - before >= limits.WINDOW


def test_the_eleventh_investigation_is_refused_and_not_stored(
    client: TestClient, desk: Desk, setup_engine: Engine
) -> None:
    if (left := 60 - time.time() % 60) < 20:
        time.sleep(left)
    for _ in range(limits.INVESTIGATIONS):
        assert ask(client, desk, question="Why?").status_code == 202
    refused(ask(client, desk, question="Why?"), 429, "RATE_LIMITED")
    assert len(stored(setup_engine, desk)) == limits.INVESTIGATIONS


@pytest.mark.parametrize(
    "command",
    [
        {"question": "Did I break my rules?"},
        {"workflows": ["F03"]},
        {"workflows": ["F04"], "question": "ABC rose."},
        {
            "workflows": ["F05"],
            "instrument_id": "sim_abc",
            "inputs": {
                "F05": {"entry": "9.00", "quantity": 1, "segment": "delivery", "stop": "8.00"}
            },
        },
    ],
    ids=["question", "F03", "F04", "F05"],
)
def test_unsupported_work_alone_is_a_failed_job(
    client: TestClient, desk: Desk, command: Row
) -> None:
    found = outcome(client, desk, **command)
    assert (found["status"], found["error"]["code"]) == ("failed", "WORKFLOW_UNAVAILABLE")
    assert found["error"]["trace_id"] == found["trace_id"]
    assert found["workflows"] == command.get("workflows", [])


def test_unsupported_work_beside_a_review_is_named(client: TestClient, desk: Desk) -> None:
    found = outcome(client, desk, workflows=["F03", "F01"], trade_ids=[desk.trade()])
    assert found["status"] == "partial"
    assert found["workflow_results"]["F03"]["status"] == "failed"
    assert found["workflow_results"]["F01"]["gross_pnl"] == "-4500.00"
    assert any("F03 is not available" in line for line in found["limitations"])


def test_f02_with_only_failed_trades_is_a_failed_job(client: TestClient, desk: Desk) -> None:
    """P203-N4."""
    oversold = (("buy", 1, "9.00", "10:15:00"), ("sell", 2, "9.00", "10:16:00"))
    trades = [desk.trade("a", closed=False), desk.trade("b", *oversold, closed=True)]
    # A stored fill worth more than an amount can hold.
    huge = "99999999999999.00"
    trades.append(desk.trade("c", ("buy", 2, huge, "10:15:00"), ("sell", 2, huge, "10:16:00")))
    found = outcome(client, desk, workflows=["F02"], trade_ids=trades)
    assert (found["status"], found["error"]["code"]) == ("failed", "NO_VERIFIED_RESULT")


# Transitions


def running(app_engine: AsyncEngine) -> service.Sessions:
    return session_factory(app_engine)


async def status(sessions: service.Sessions, job: store.Job) -> tuple[str, int, int]:
    """Status, revision and the number of terminal events."""
    async with sessions() as session:
        row = (
            await session.execute(
                select(J.status, J.revision).where(J.investigation_id == job.investigation_id)
            )
        ).one()
        ends = await session.scalar(
            select(func.count())
            .select_from(m.InvestigationEvent)
            .where(
                m.InvestigationEvent.investigation_id == job.investigation_id,
                m.InvestigationEvent.kind == "terminal",
            )
        )
    return row.status, row.revision, ends or 0


async def report_for(sessions: service.Sessions, desk: Desk, job: store.Job) -> Report:
    command = InvestigationCommand(workflows=("F01",), trade_ids=(desk.trade(),))
    found = await service._investigate(sessions, job, command)
    assert isinstance(found, Report)
    return found


async def waiting(sessions: service.Sessions, count: int) -> None:
    """Until this many statements of the application wait for a lock."""
    for _ in range(200):
        async with sessions() as session:
            found = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                    " AND usename = current_user AND wait_event_type = 'Lock'"
                )
            )
        if found == count:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("nobody waited")


@pytest.mark.asyncio
async def test_two_runners_cannot_start_one_job(desk: Desk, app_engine: AsyncEngine) -> None:
    sessions = running(app_engine)
    job = desk.job(**QUEUED)

    async def start(owner: str) -> bool:
        async with sessions.begin() as session:
            return await store.start(session, job, owner)

    async with sessions.begin() as holder:
        await holder.execute(
            select(J).where(J.investigation_id == job.investigation_id).with_for_update()
        )
        both = [asyncio.create_task(start(name)) for name in ("one", "two")]
        await waiting(sessions, 2)
    assert sorted([await task for task in both]) == [False, True]
    assert await status(sessions, job) == ("running", 2, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["start", "finish"])
async def test_a_step_that_waited_past_the_deadline_loses(
    desk: Desk, app_engine: AsyncEngine, step: str
) -> None:
    """The holder changes nothing, so PostgreSQL does not check the waiting UPDATE again."""
    sessions = running(app_engine)
    job = desk.job(**(QUEUED if step == "start" else {}))
    report = await report_for(sessions, desk, job)
    async with sessions.begin() as session:  # Shorter than the 3 s a statement waits for a lock.
        soon = await session.scalar(
            update(J)
            .where(J.investigation_id == job.investigation_id)
            .values(deadline_at=func.clock_timestamp() + timedelta(seconds=2))
            .returning(J.deadline_at)
        )

    async def late() -> bool:
        async with sessions.begin() as session:
            if step == "start":
                return await store.start(session, job, "me")
            return await store.finish(session, job, "me", report)

    async with sessions.begin() as holder:
        await holder.execute(
            select(J).where(J.investigation_id == job.investigation_id).with_for_update()
        )
        task = asyncio.create_task(late())
        await waiting(sessions, 1)
        assert await holder.scalar(select(func.clock_timestamp() < soon))
        await holder.execute(select(func.pg_sleep_until(soon)))
    assert await task is False
    # Nothing was written for it, and the next read ends the job.
    async with sessions() as session:
        assert await session.get(m.Report, job.investigation_id) is None
    found = await service.read(sessions, desk.caller, job.investigation_id)
    assert found.root.status == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["finish", "expire"])
async def test_finish_and_expire_have_one_winner(
    desk: Desk, app_engine: AsyncEngine, first: str
) -> None:
    sessions = running(app_engine)
    job = desk.job()
    report = await report_for(sessions, desk, job)

    async def step(name: str, session: Any) -> bool:
        if name == "finish":
            return await store.finish(session, job, "me", report)
        # As if the deadline had passed for this reader.
        return await store._end(session, job, (J.status == "running",), "failed", "INTERNAL")

    async def second() -> bool:
        async with sessions.begin() as session:
            return await step("expire" if first == "finish" else "finish", session)

    async with sessions.begin() as session:
        assert await step(first, session)
        task = asyncio.create_task(second())
        await waiting(sessions, 1)
    assert await task is False
    wanted = "completed" if first == "finish" else "failed"
    assert await status(sessions, job) == (wanted, 2, 1)
    async with sessions() as session:
        saved = await session.get(m.Report, job.investigation_id)
    assert (saved is not None) == (first == "finish")


@pytest.mark.asyncio
async def test_a_former_owner_cannot_write(desk: Desk, app_engine: AsyncEngine) -> None:
    sessions = running(app_engine)
    job = desk.job(lease_owner="other")
    report = await report_for(sessions, desk, job)
    async with sessions.begin() as session:
        assert not await store.finish(session, job, "me", report)
        assert not await store.fail(session, job, "me", "INTERNAL")
        assert not await store.expire(session, job)
    assert await status(sessions, job) == ("running", 1, 0)


@pytest.mark.parametrize("changes", [QUEUED, {}], ids=["queued", "running"])
def test_a_read_after_the_deadline_fails_the_job(
    client: TestClient, desk: Desk, setup_engine: Engine, changes: Row
) -> None:
    """Also after a crash or restart: nothing in this process knows the job."""
    job = desk.job(**(changes | {"deadline_at": PAST}))
    answers = [get(client, desk, job.investigation_id) for _ in range(2)]
    assert answers[0].json() == answers[1].json()
    found = answers[0].json()
    assert (found["status"], found["error"]["code"]) == ("failed", "DEADLINE_EXCEEDED")
    (row,) = stored(setup_engine, desk)
    assert row["finished_at"] and row["lease_owner"] is None
    assert len(stored(setup_engine, desk, m.InvestigationEvent)) == 1


@pytest.mark.asyncio
async def test_two_readers_at_the_deadline_agree(desk: Desk, app_engine: AsyncEngine) -> None:
    sessions = running(app_engine)
    job = desk.job(deadline_at=PAST)
    async with sessions.begin() as holder:
        await holder.execute(
            select(J).where(J.investigation_id == job.investigation_id).with_for_update()
        )
        both = [
            asyncio.create_task(service.read(sessions, desk.caller, job.investigation_id))
            for _ in range(2)
        ]
        await waiting(sessions, 2)
    one, two = [await task for task in both]
    assert one == two and one.root.status == "failed"
    assert await status(sessions, job) == ("failed", 2, 1)


def test_a_job_that_cannot_be_ended_is_503_and_not_its_old_status(
    client: TestClient, desk: Desk, setup_engine: Engine
) -> None:
    job = desk.job(deadline_at=PAST)
    with setup_engine.begin() as holder:
        holder.execute(
            select(J).where(J.investigation_id == job.investigation_id).with_for_update()
        )
        refused(get(client, desk, job.investigation_id), 503, "UNAVAILABLE")
    assert get(client, desk, job.investigation_id).json()["status"] == "failed"


@pytest.mark.asyncio
async def test_a_request_cut_off_after_the_commit_leaves_a_job_that_expires(
    desk: Desk, app_engine: AsyncEngine, setup_engine: Engine
) -> None:
    sessions = running(app_engine)
    command = InvestigationCommand(workflows=("F01",), trade_ids=(desk.trade(),))

    def cut(_: Session) -> None:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()

    event.listen(Session, "after_commit", cut)
    try:
        request = asyncio.create_task(service.start(sessions, Free(), desk.caller, command))
        with pytest.raises(asyncio.CancelledError):
            await request
    finally:
        event.remove(Session, "after_commit", cut)
    assert not service._running
    (row,) = stored(setup_engine, desk)
    assert row["status"] == "queued"
    found = await service.read(sessions, desk.caller, row["investigation_id"])
    assert found.root.status == "queued"  # Before the deadline that is still true.
    async with sessions.begin() as session:
        await session.execute(
            update(J).where(J.investigation_id == row["investigation_id"]).values(deadline_at=PAST)
        )
    ended = await service.read(sessions, desk.caller, row["investigation_id"])
    assert ended.root.status == "failed"
    (row,) = stored(setup_engine, desk)
    assert (row["status"], row["lease_epoch"], row["error"]["code"]) == (
        "failed",
        0,
        "DEADLINE_EXCEEDED",
    )


def test_a_run_that_takes_too_long_is_failed_at_once(
    client: TestClient, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hangs(session: Any, **_: Any) -> Any:
        await session.execute(text("SELECT pg_sleep(9)"))

    monkeypatch.setattr(service, "WORK", 1)
    monkeypatch.setattr(records, "load", hangs)
    found = outcome(client, desk, workflows=["F01"], trade_ids=[desk.trade()])
    assert (found["status"], found["error"]["code"]) == ("failed", "DEADLINE_EXCEEDED")


@pytest.mark.parametrize("place", ["reading", "storing"])
def test_a_database_error_reveals_nothing(
    client: TestClient,
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    place: str,
) -> None:
    """P105-C02-F1. PostgreSQL puts the value into both messages."""

    async def breaks(session: Any, **_: Any) -> Any:
        await session.execute(text(f"SELECT CAST('{CANARY}' AS int)"))

    if place == "reading":
        monkeypatch.setattr(records, "load", breaks)
    else:
        monkeypatch.setattr(store, "MODE", CANARY)
        # The job itself is stored with the right mode.
        real: Callable[..., Any] = store.create

        async def create(*args: Any, **more: Any) -> None:
            monkeypatch.setattr(store, "MODE", "offline_replay")
            await real(*args, **more)
            monkeypatch.setattr(store, "MODE", CANARY)

        monkeypatch.setattr(store, "create", create)
    found = outcome(client, desk, workflows=["F01"], trade_ids=[desk.trade()])
    code, state = {
        "reading": ("SOURCE_UNAVAILABLE", "22P02"),
        "storing": ("INTERNAL", "23514"),
    }[place]
    assert found["error"] == {
        "code": code,
        "message": store.FAILURES[code][0],
        "retryable": store.FAILURES[code][1],
        "trace_id": found["trace_id"],
    }
    printed = capsys.readouterr()
    output = printed.out + printed.err
    (line,) = [line for line in output.splitlines() if "investigation_failed" in line]
    assert json.loads(line)["sqlstate"] == state
    assert ("constraint" in json.loads(line)) == (place == "storing")
    assert CANARY not in output + json.dumps(found)
