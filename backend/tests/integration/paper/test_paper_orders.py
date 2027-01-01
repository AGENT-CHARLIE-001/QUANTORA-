"""POST /paper/orders: one preview, one effect, and the stored receipt before any refusal."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy import insert as real
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.investigations import Source
from app.core import clock
from app.db import models as m
from app.modules.analytics.amounts import RecordError
from app.modules.paper import commands
from tests.db.world import Row
from tests.integration.paper.conftest import (
    RULES,
    Desk,
    MakeDesk,
    at,
    fresh_key,
    ok,
    refused,
)

TEN, HALF_PAST = at("10:00:00"), at("10:30:00")
SECOND = timedelta(seconds=1)


def without(state: dict[str, list[Row]], *tables: str) -> dict[str, list[Row]]:
    return {name: rows for name, rows in state.items() if name not in tables}


def test_cash_goes_from_100000_to_80000_to_100500(desk: Desk) -> None:
    preview = ok(desk.preview())["preview_id"]
    bought = ok(desk.confirm(preview), 201)
    assert bought == {
        "order_id": bought["order_id"],
        "trade_id": bought["trade_id"],
        "fill_id": bought["fill_id"],
        "status": "filled",
        "simulated": True,
        "quantity": 100,
        "price": "200.00",
        "cash_after": "80000.00",
        "account_revision": 2,
    }
    trade = bought["trade_id"]
    (position,) = desk.stored("positions")
    assert (position["state"], position["open_qty"], position["original_qty"]) == ("open", 100, 100)
    assert (position["opened_at"], position["closed_at"]) == (TEN, None)
    assert position["origin"] == "simulated"
    (plan,) = desk.stored("plan_snapshots")
    assert (plan["trade_id"], plan["rule_id"], plan["decision_at"]) == (trade, desk.rule_id, TEN)
    assert (plan["stop"], plan["inputs"]) == (
        Decimal("190"),
        {"entry": "200.00", "quantity": 100, "max_risk": "1000.00"},
    )
    assert desk.unreconciled() == []

    moved = desk.move(HALF_PAST)
    assert (moved["account_revision"], moved["auto_closed_trade_ids"]) == (3, [])
    body = ok(desk.portfolio())
    assert (body["cash"], body["unrealised_gross_pnl"], body["equity"]) == (
        "80000.00",
        "500.00",
        "100500.00",
    )
    sold = ok(desk.confirm(ok(desk.exit(trade))["preview_id"]), 201)
    assert (sold["trade_id"], sold["price"], sold["cash_after"], sold["account_revision"]) == (
        trade,
        "205.00",
        "100500.00",
        4,
    )
    (position,) = desk.stored("positions")
    assert (position["state"], position["open_qty"], position["closed_at"]) == (
        "closed",
        0,
        HALF_PAST,
    )
    orders, fills = desk.stored("paper_orders"), desk.stored("fills")
    previews, ledger = desk.stored("previews"), desk.stored("ledger")
    assert [(o["side"], o["origin"], o["executed_at"]) for o in orders] == [
        ("buy", "user", TEN),
        ("sell", "user", HALF_PAST),
    ]
    assert [o["preview_id"] for o in orders] == [p["preview_id"] for p in previews]
    assert all(p["consumed_at"] is not None for p in previews)
    assert [f["order_id"] for f in fills] == [o["order_id"] for o in orders]
    assert [(e["fill_id"], e["cash_delta"], e["posted_at"]) for e in ledger] == [
        (fills[0]["fill_id"], Decimal(-20000), TEN),
        (fills[1]["fill_id"], Decimal(20500), HALF_PAST),
    ]
    (account,) = desk.stored("accounts")
    assert (account["cash"], account["revision"]) == (Decimal(100500), 4)
    (listed,) = ok(desk.trades())["items"]
    assert (listed["gross_pnl"], listed["closed_at"]) == ("500.00", "2026-12-15T10:30:00+05:30")
    body = ok(desk.portfolio())
    assert (body["cash"], body["realised_gross_pnl"]) == ("100500.00", "500.00")
    assert desk.unreconciled() == []


def test_the_stored_receipt_outlives_every_change(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    key, preview = fresh_key(), ok(desk.preview())["preview_id"]
    receipt = ok(desk.confirm(preview, key), 201)
    (stored,) = desk.stored("command_receipts")
    assert (stored["response"], stored["status_code"]) == (receipt, 201)
    assert stored["order_id"] == receipt["order_id"]
    desk.move(HALF_PAST)
    body = {"expected_version": 1, "effective_at": "2026-12-16T09:15:00+05:30", "config": RULES}
    ok(desk.call("POST", "/rules", json=body), 201)
    later = clock.now() + timedelta(days=1)
    monkeypatch.setattr(clock, "now", lambda: later)
    before = desk.state()
    assert ok(desk.confirm(preview, key), 201) == receipt
    assert desk.state() == before


def test_one_key_names_one_command(desk: Desk) -> None:
    first, second = ok(desk.preview())["preview_id"], ok(desk.preview())["preview_id"]
    key = fresh_key()
    ok(desk.confirm(first, key), 201)
    before = desk.state()
    refused(desk.confirm(second, key), 409, "IDEMPOTENCY_CONFLICT")
    refused(desk.confirm("pv_unknown", key), 409, "IDEMPOTENCY_CONFLICT")
    assert desk.state() == before


def test_a_key_belongs_to_its_principal_and_operation(desk: Desk, make_desk: MakeDesk) -> None:
    other = make_desk("b")
    other.quote(TEN, "300.00")
    key = fresh_key()
    mine = ok(desk.confirm(ok(desk.preview())["preview_id"], key), 201)
    theirs = ok(other.confirm(ok(other.preview(quantity=5, stop="299"))["preview_id"], key), 201)
    assert mine["order_id"] != theirs["order_id"] and theirs["price"] == "300.00"
    assert ok(desk.advance(HALF_PAST, 2, key))["account_revision"] == 3


def test_a_used_preview_gives_no_second_order(desk: Desk) -> None:
    preview = ok(desk.preview())["preview_id"]
    ok(desk.confirm(preview), 201)
    before = desk.state()
    key = fresh_key()
    for _ in range(2):  # A refusal keeps no receipt, so the key is free again.
        refused(desk.confirm(preview, key), 409, "PREVIEW_CONSUMED")
    assert desk.state() == before


def test_a_preview_lives_sixty_seconds_of_server_time(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = ok(desk.preview())
    end = datetime.fromisoformat(body["expires_at"])
    before = desk.state()
    monkeypatch.setattr(clock, "now", lambda: end)
    refused(desk.confirm(body["preview_id"]), 409, "PREVIEW_STALE")
    assert desk.state() == before
    monkeypatch.setattr(clock, "now", lambda: end - timedelta(microseconds=1))
    ok(desk.confirm(body["preview_id"]), 201)


@pytest.mark.parametrize("change", ["quote", "revision of the quote", "clock", "rules", "order"])
def test_what_changed_after_the_preview_makes_it_stale(make_desk: MakeDesk, change: str) -> None:
    desk = make_desk("a", cash="1000000")
    desk.quote(TEN - SECOND, "200.00")
    preview = ok(desk.preview())["preview_id"]
    if change == "quote":
        desk.quote(TEN, "200.00")
    elif change == "revision of the quote":
        desk.quote(TEN - SECOND, "200.00", late=1, source_revision="v2")
    elif change == "clock":
        desk.move(TEN + SECOND)
    elif change == "rules":
        body = {"expected_version": 1, "effective_at": "2026-12-17T09:15:00+05:30"}
        ok(desk.call("POST", "/rules", json=body | {"config": RULES}), 201)
    else:
        desk.buy(segment="delivery", quantity=1)
    before = desk.state()
    refused(desk.confirm(preview), 409, "PREVIEW_STALE")
    assert desk.state() == before


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE previews SET price = 199 WHERE account_id = :account",
        "UPDATE previews SET quote_id = :foreign WHERE account_id = :account",
        "UPDATE previews SET instrument_id = :other WHERE account_id = :account",
        "UPDATE previews SET quantity = 101 WHERE account_id = :account",
        "UPDATE previews SET quantity = 500000000000 WHERE account_id = :account",
        "UPDATE previews SET replay_at = replay_at - interval '1 second'"
        " WHERE account_id = :account",
        "UPDATE previews SET account_revision = 2 WHERE account_id = :account",
        "UPDATE accounts SET replay_at = replay_at + interval '61 seconds'"
        " WHERE account_id = :account",
    ],
)
def test_a_stored_preview_that_no_longer_holds_is_refused(
    desk: Desk, make_desk: MakeDesk, statement: str
) -> None:
    """The schema accepts each of these rows. The price must equal the quote it cites, and the
    quote must belong to the dataset of the account (W02-COMB-F4)."""
    other = make_desk("b")
    foreign = other.quote(TEN, "200.00", instrument_id=desk.instrument_id)
    other.quote(TEN, "200.00")
    preview = ok(desk.preview())["preview_id"]
    desk.sql(statement, foreign=foreign, other=other.instrument_id)
    before = desk.state()
    refused(desk.confirm(preview), 409, "PREVIEW_STALE")
    assert desk.state() == before


def test_a_rule_stored_in_the_past_makes_the_preview_stale(desk: Desk) -> None:
    """The schema accepts a backdated version. No revision shows it, so the rule is read again."""
    preview = ok(desk.preview())["preview_id"]
    desk.rule(2, TEN - SECOND)
    before = desk.state()
    refused(desk.confirm(preview), 409, "PREVIEW_STALE")
    assert desk.state() == before


def test_a_consumed_preview_without_an_order_is_refused(desk: Desk) -> None:
    preview = ok(desk.preview())["preview_id"]
    desk.sql("UPDATE previews SET consumed_at = now() WHERE account_id = :account")
    before = desk.state()
    refused(desk.confirm(preview), 409, "PREVIEW_CONSUMED")
    assert desk.state() == before


@pytest.fixture
def invested(make_desk: MakeDesk) -> Desk:
    """Ten shares bought at 200, and nothing out of balance."""
    desk = make_desk()
    desk.quote(TEN, "200.00")
    desk.buy(quantity=10)
    assert desk.unreconciled() == []
    return desk


ORDER = (
    "INSERT INTO paper_orders (order_id, account_id, trade_id, side, quantity, origin, executed_at)"
    " SELECT 'extra_' || :tag, account_id, trade_id, 'buy', 1, 'seed', opened_at"
    " FROM positions WHERE account_id = :account"
)
FILL = (
    "INSERT INTO fills (fill_id, account_id, order_id, provider, execution_id, quantity, price,"
    " executed_at) SELECT 'extra_' || :tag, account_id, order_id, 'x', order_id, {quantity}, 200,"
    " executed_at FROM paper_orders WHERE account_id = :account AND origin = '{origin}'"
)
ENTRY = (
    "INSERT INTO ledger (entry_id, account_id, fill_id, cash_delta, posted_at)"
    " SELECT 'extra_' || :tag, account_id, fill_id, -200 * quantity, executed_at"
    " FROM fills WHERE fill_id = 'extra_' || :tag"
)
RAISE = "UPDATE positions SET original_qty = 11, open_qty = 11 WHERE account_id = :account"
VIOLATIONS = {
    "cash alone": ["UPDATE accounts SET cash = cash + 1 WHERE account_id = :account"],
    "order without fill": [ORDER, RAISE],
    "second fill": [
        "UPDATE fills SET quantity = 6 WHERE account_id = :account",
        "UPDATE ledger SET cash_delta = -1200 WHERE account_id = :account",
        FILL.format(quantity=4, origin="user"),
        ENTRY,
    ],
    "fill without ledger": [ORDER, RAISE, FILL.format(quantity=1, origin="seed")],
    "open_qty raised": [RAISE],
}


@pytest.mark.parametrize("name", VIOLATIONS)
def test_no_command_builds_on_records_that_disagree(invested: Desk, name: str) -> None:
    """I-6. The schema accepts each one. Both commands then fail and store nothing."""
    desk = invested
    desk.sql(*VIOLATIONS[name])
    preview = ok(desk.preview(quantity=10, segment="delivery"))
    assert preview["status"] == "compliant"
    before = desk.state()
    refused(desk.confirm(preview["preview_id"]), 500, "INTERNAL")
    refused(desk.advance(HALF_PAST, 2), 500, "INTERNAL")
    assert desk.state() == before


class Terminate:
    """Stands in for the ledger insert and ends the database connection instead."""

    def values(self, **_: Any) -> Any:
        return select(func.pg_terminate_backend(func.pg_backend_pid()))


def test_a_connection_lost_after_the_fill_leaves_nothing(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S10."""
    key, preview = fresh_key(), ok(desk.preview())["preview_id"]
    before, reached = desk.state(), []

    def insert(model: Any) -> Any:
        if model is m.LedgerEntry:
            reached.append(model)
            return Terminate()
        return real(model)

    monkeypatch.setattr(commands, "insert", insert)
    refused(desk.confirm(preview, key), 503, "UNAVAILABLE")
    assert len(reached) == 1 and desk.state() == before
    monkeypatch.setattr(commands, "insert", real)
    ok(desk.confirm(preview, key), 201)
    assert (len(desk.stored("fills")), desk.unreconciled()) == (1, [])


def lose_answers(patch: pytest.MonkeyPatch) -> None:
    """Every command commits, and then its answer is lost."""
    real = async_sessionmaker.begin

    @asynccontextmanager
    async def begin(self: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
        async with real(self) as session:
            yield session
        raise TimeoutError

    patch.setattr(async_sessionmaker, "begin", begin)


def test_an_answer_lost_after_the_commit_is_found_again(desk: Desk) -> None:
    """A 503 never proves that nothing was stored."""
    key, preview = fresh_key(), ok(desk.preview())["preview_id"]
    with pytest.MonkeyPatch.context() as patch:
        lose_answers(patch)
        refused(desk.confirm(preview, key), 503, "UNAVAILABLE")
    before = desk.state()
    assert len(before["fills"]) == 1
    receipt = ok(desk.confirm(preview, key), 201)
    assert (receipt["cash_after"], receipt["account_revision"]) == ("80000.00", 2)
    assert desk.state() == before


def test_foreign_and_unknown_previews_give_the_same_404(desk: Desk, make_desk: MakeDesk) -> None:
    other = make_desk("b")
    other.quote(TEN, "200.00")
    foreign = ok(other.preview())["preview_id"]
    before = desk.state(), other.state()
    for preview in (foreign, "pv_unknown"):
        refused(desk.confirm(preview), 404, "NOT_FOUND")
    assert (desk.state(), other.state()) == before
    ok(other.confirm(foreign), 201)


def test_contradictory_records_make_a_confirmation_stale(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    preview = ok(desk.preview())["preview_id"]
    before = desk.state()

    def fail(*_: Any, **__: Any) -> Any:
        raise RecordError("canary-record")

    monkeypatch.setattr(commands, "evaluate_risk", fail)
    refused(desk.confirm(preview), 409, "PREVIEW_STALE")
    assert desk.state() == before
    logged = "".join(capfd.readouterr())
    assert "paper_records_refused" in logged and "canary-record" not in logged


def test_a_database_error_reaches_no_answer_or_log(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    preview = ok(desk.preview())["preview_id"]
    before = desk.state()

    async def fail(session: AsyncSession, _: str) -> None:
        await session.execute(text("SELECT CAST(:value AS integer)"), {"value": "canary-value"})

    with monkeypatch.context() as patch:
        patch.setattr(commands, "require_reconciled", fail)
        reply = desk.confirm(preview)
    refused(reply, 500, "INTERNAL")
    assert desk.state() == before
    body = {"preview_id": "pv_x", "confirmed": True, "canary-name": "canary-text"}
    refused_body = desk.call("POST", "/paper/orders", key=fresh_key(), json=body)
    refused(refused_body, 422, "VALIDATION_ERROR", [("body", "unexpected_field")])
    logged = "".join(capfd.readouterr())
    assert '"sqlstate": "22P02"' in logged
    for place in (logged, reply.text, refused_body.text):
        assert "canary" not in place


def test_every_created_id_can_be_cited(desk: Desk) -> None:
    """Source.ref allows letters, digits, _ and - only. A report cites these IDs."""
    body = {"expected_version": 1, "effective_at": "2026-12-17T09:15:00+05:30", "config": RULES}
    ok(desk.call("POST", "/rules", json=body), 201)
    first = desk.buy()["trade_id"]
    ok(desk.confirm(ok(desk.exit(first))["preview_id"]), 201)
    desk.buy()
    desk.quote(at("15:30:00"), "210.00")
    assert len(desk.move(at("15:30:00"))["auto_closed_trade_ids"]) == 1
    keys = {
        "rule_versions": ("rule_id", 2),
        "previews": ("preview_id", 3),
        "positions": ("trade_id", 2),
        "plan_snapshots": ("plan_id", 2),
        "paper_orders": ("order_id", 4),
        "fills": ("fill_id", 4),
        "ledger": ("entry_id", 4),
    }
    for table, (column, count) in keys.items():
        found = {row[column] for row in desk.stored(table)}
        assert len(found) == count, table
        for value in found:
            assert "/" not in value
            Source(id=value, ref=value, at="2026-12-15T10:00:00+05:30")
