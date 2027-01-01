"""Commands that really overlap on PostgreSQL. Each waits for the same account lock."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import text

from tests.db.world import Row
from tests.integration.paper.conftest import (
    RULES,
    Desk,
    MakeDesk,
    at,
    fresh_key,
    ok,
    overlapping,
    refused,
)

TEN, HALF_PAST, CLOSE = at("10:00:00"), at("10:30:00"), at("15:30:00")
Reply = Any


def together(desk: Desk, *commands: Any) -> list[Reply]:
    with ThreadPoolExecutor(len(commands)) as pool:
        with overlapping(desk, len(commands)):
            running = [pool.submit(command) for command in commands]
        return [one.result() for one in running]


def split(replies: list[Reply]) -> tuple[list[Row], list[str]]:
    """The bodies of the winners and the codes of the losers."""
    won = [reply.json() for reply in replies if reply.status_code < 300]
    lost = [reply.json()["code"] for reply in replies if reply.status_code == 409]
    assert len(won) + len(lost) == len(replies), [reply.text for reply in replies]
    return won, lost


def test_many_keys_on_one_preview_give_one_fill(desk: Desk) -> None:
    """S09 and P105-F1: a conflict, never a deadlock."""
    preview = ok(desk.preview())["preview_id"]
    won, lost = split(together(desk, *[lambda: desk.confirm(preview)] * 4))
    assert (len(won), lost) == (1, ["PREVIEW_CONSUMED"] * 3)
    for table in ("paper_orders", "fills", "ledger", "positions", "command_receipts"):
        assert len(desk.stored(table)) == 1, table
    assert desk.unreconciled() == []


def test_one_key_sent_many_times_gives_one_receipt(desk: Desk) -> None:
    key, preview = fresh_key(), ok(desk.preview())["preview_id"]
    won, lost = split(together(desk, *[lambda: desk.confirm(preview, key)] * 4))
    assert (lost, len(won), won.count(won[0])) == ([], 4, 4)
    assert len(desk.stored("fills")) == 1
    assert desk.stored("accounts")[0]["revision"] == 2


def test_two_previews_cannot_spend_the_same_cash(make_desk: MakeDesk) -> None:
    desk = make_desk("a", cash="30000", config={"max_exposure_pct": "100"})
    desk.quote(TEN, "200.00")
    first = ok(desk.preview())["preview_id"]
    second = ok(desk.preview(segment="delivery"))["preview_id"]
    won, lost = split(together(desk, lambda: desk.confirm(first), lambda: desk.confirm(second)))
    assert ([receipt["cash_after"] for receipt in won], lost) == (["10000.00"], ["PREVIEW_STALE"])
    assert (len(desk.stored("fills")), desk.unreconciled()) == (1, [])


def test_a_confirmation_and_a_clock_move_cannot_both_win(desk: Desk) -> None:
    preview = ok(desk.preview())["preview_id"]
    order, move = together(desk, lambda: desk.confirm(preview), lambda: desk.advance(HALF_PAST, 1))
    (account,) = desk.stored("accounts")
    assert account["revision"] == 2
    if order.status_code == 201:
        refused(move, 409, "CONFLICT")
        assert (account["replay_at"], len(desk.stored("fills"))) == (TEN, 1)
    else:
        refused(order, 409, "PREVIEW_STALE")
        assert ok(move)["account_revision"] == 2
        assert (account["replay_at"], desk.stored("fills")) == (HALF_PAST, [])
    assert desk.unreconciled() == []


def test_a_user_exit_and_the_session_close_sell_once(desk: Desk) -> None:
    trade = desk.buy()["trade_id"]
    desk.quote(CLOSE, "210.00")
    leave = ok(desk.exit(trade))["preview_id"]
    order, move = together(desk, lambda: desk.confirm(leave), lambda: desk.advance(CLOSE, 2))
    sales = [row for row in desk.stored("paper_orders") if row["side"] == "sell"]
    if order.status_code == 201:
        refused(move, 409, "CONFLICT")
        assert [sale["origin"] for sale in sales] == ["user"]
    else:
        refused(order, 409, "PREVIEW_STALE")
        assert ok(move)["auto_closed_trade_ids"] == [trade]
        assert [sale["origin"] for sale in sales] == ["session_close"]
    assert desk.unreconciled() == []


def test_one_advance_sent_twice_closes_once(desk: Desk) -> None:
    desk.buy()
    desk.quote(CLOSE, "210.00")
    key = fresh_key()
    won, lost = split(together(desk, *[lambda: desk.advance(CLOSE, 2, key)] * 2))
    assert (lost, won[0] == won[1], len(desk.stored("fills"))) == ([], True, 2)
    assert desk.stored("accounts")[0]["revision"] == 3


def test_two_rule_commands_store_one_version(desk: Desk) -> None:
    body = {"expected_version": 1, "effective_at": "2026-12-16T09:15:00+05:30", "config": RULES}
    won, lost = split(together(desk, *[lambda: desk.call("POST", "/rules", json=body)] * 2))
    assert ([version["version"] for version in won], lost) == ([2], ["CONFLICT"])
    assert len(desk.stored("rule_versions")) == 2
    assert desk.stored("accounts")[0]["revision"] == 2


def test_a_lock_held_too_long_gives_503_and_the_key_settles_it(desk: Desk) -> None:
    key, preview = fresh_key(), ok(desk.preview())["preview_id"]
    before = desk.state()
    with desk.engine.connect() as holder:
        lock = text("SELECT 1 FROM accounts WHERE account_id = :id FOR NO KEY UPDATE")
        holder.execute(lock, {"id": desk.account_id})
        refused(desk.confirm(preview, key), 503, "UNAVAILABLE")
    assert desk.state() == before
    ok(desk.confirm(preview, key), 201)
