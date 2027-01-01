"""POST /paper/advance: the clock, the automatic close and the stored outcome."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from tests.db.world import Row
from tests.integration.paper.conftest import Desk, MakeDesk, at, fresh_key, ok, refused, states
from tests.integration.paper.test_paper_orders import lose_answers

TEN, HALF_PAST, CLOSE = at("10:00:00"), at("10:30:00"), at("15:30:00")
WEDNESDAY = "2026-12-16"
SECOND, TICK = timedelta(seconds=1), timedelta(microseconds=1)
TO = (422, "VALIDATION_ERROR", [("to", "out_of_range")])


def outcome(body: Row) -> tuple[list[str], list[str]]:
    return body["auto_closed_trade_ids"], body["unresolved_trade_ids"]


def position(desk: Desk, trade_id: str) -> Row:
    (found,) = [row for row in desk.stored("positions") if row["trade_id"] == trade_id]
    return found


def test_an_intraday_trade_closes_at_the_session_close(desk: Desk) -> None:
    trade = desk.buy()["trade_id"]
    quote_at = CLOSE - 60 * SECOND
    desk.quote(quote_at, "210.00")
    assert ok(desk.advance(at("18:00:00"), 2)) == {
        "replay_at": "2026-12-15T18:00:00+05:30",
        "account_revision": 3,
        "auto_closed_trade_ids": [trade],
        "unresolved_trade_ids": [],
    }
    closed = position(desk, trade)
    assert (closed["state"], closed["open_qty"]) == ("closed", 0)
    sale = desk.stored("paper_orders")[-1]
    assert (sale["origin"], sale["side"], sale["quantity"]) == ("session_close", "sell", 100)
    assert (sale["preview_id"], sale["auto_close_key"]) == (
        None,
        f"{desk.account_id}/{trade}/2026-12-15",
    )
    fill, entry = desk.stored("fills")[-1], desk.stored("ledger")[-1]
    assert (fill["price"], entry["cash_delta"]) == (Decimal(210), Decimal(21000))
    # P203-N5: the last sale and the close carry one instant, which is not the clock.
    times = {closed["closed_at"], sale["executed_at"], fill["executed_at"], entry["posted_at"]}
    assert times == {CLOSE}
    (account,) = desk.stored("accounts")
    assert (account["cash"], account["replay_at"]) == (Decimal(101000), at("18:00:00"))
    (listed,) = ok(desk.trades())["items"]
    assert listed["closed_at"] == listed["fills"][-1]["executed_at"] == "2026-12-15T15:30:00+05:30"
    assert desk.unreconciled() == []


@pytest.mark.parametrize(
    ("observed", "late", "price"),
    [
        (CLOSE, 0, "210"),  # P202-N1: exactly the closing instant.
        (CLOSE - 60 * SECOND, 0, "210"),
        (CLOSE - 60 * SECOND, 60, "210"),
        (CLOSE - 60 * SECOND - TICK, 0, None),
        (CLOSE - 61 * SECOND, 0, None),
        (CLOSE - 30 * SECOND, 31, None),  # Available only after the close (FRP-F14).
        (CLOSE + TICK, 0, None),
    ],
)
def test_which_quote_closes_a_session(
    desk: Desk, observed: datetime, late: int, price: str | None
) -> None:
    trade = desk.buy()["trade_id"]
    desk.quote(observed, "210", late=late)
    done = outcome(desk.move(at("12:00:00", WEDNESDAY)))
    assert done == (([trade], []) if price else ([], [trade]))
    found = position(desk, trade)
    assert (found["state"], found["open_qty"]) == (("closed", 0) if price else ("unresolved", 100))
    assert len(desk.stored("fills")) == (2 if price else 1)
    assert desk.stored("accounts")[0]["cash"] == (Decimal(101000) if price else Decimal(80000))
    assert desk.unreconciled() == []


def test_a_quote_before_the_opening_belongs_to_no_session(make_desk: MakeDesk) -> None:
    """A session of 45 seconds, so a quote 60 seconds old at the close is from before it."""
    desk = make_desk("a", clock=at("09:15:10"), closes="09:15:45")
    desk.quote(at("09:14:50"), "200.00")
    trade = desk.trade("t", ("buy", 1, "200", at("09:15:10")))
    assert outcome(desk.move(at("10:00:00"))) == ([], [trade])


def test_a_short_session_closes_at_its_own_time(make_desk: MakeDesk) -> None:
    """The stored calendar decides, never 15:30 (GAP-M6)."""
    desk = make_desk("a", closes="12:00:00")
    desk.quote(TEN, "200.00")
    trade = desk.buy()["trade_id"]
    desk.quote(at("12:00:00"), "201.00")
    desk.quote(CLOSE, "999.00")
    assert outcome(desk.move(at("12:00:00") - TICK)) == ([], [])
    assert outcome(desk.move(at("12:00:00"))) == ([trade], [])
    assert position(desk, trade)["closed_at"] == at("12:00:00")


def test_delivery_carries_over_several_sessions(desk: Desk) -> None:
    """Both closes have a quote. The intraday trade takes the first one."""
    intraday = desk.buy(quantity=10)["trade_id"]
    delivery = desk.buy(quantity=10, segment="delivery")["trade_id"]
    held = position(desk, delivery)
    desk.quote(CLOSE, "210.00")
    desk.quote(at("15:30:00", WEDNESDAY), "220.00")
    body = desk.move(at("09:15:00", "2026-12-17"))
    assert (outcome(body), body["account_revision"]) == (([intraday], []), 4)
    assert position(desk, delivery) == held
    sale = desk.stored("fills")[-1]
    assert (sale["price"], sale["executed_at"]) == (Decimal(210), CLOSE)
    (carried,) = ok(desk.portfolio())["positions"]
    assert (carried["trade_id"], carried["open_qty"], carried["mark"]) == (delivery, 10, "220.00")
    assert desk.unreconciled() == []


def test_trades_of_different_days_close_in_order(make_desk: MakeDesk) -> None:
    """An entry on Wednesday is stored while the clock still stands on Tuesday. Live commands
    cannot do that, but it shows that sessions are processed one by one, oldest first."""
    desk = make_desk()
    other = desk.listed("other", f"T_{desk.tag}")
    desk.trade("a", ("buy", 1, "200", TEN), instrument=other)
    desk.trade("b", ("buy", 1, "200", TEN))
    desk.quote(CLOSE, "210.00")
    desk.quote(at("15:30:00", WEDNESDAY), "50.00", instrument_id=other)
    done = outcome(desk.move(at("16:00:00", WEDNESDAY)))
    # a had no price at the first close. The second close does not repair that.
    assert done == ([f"b_{desk.tag}"], [f"a_{desk.tag}"])


def test_a_weekend_is_crossed_without_an_event(make_desk: MakeDesk) -> None:
    friday = "2026-12-18"
    desk = make_desk("a", clock=at("10:00:00", friday), days=(18, 21))
    desk.quote(at("10:00:00", friday), "200.00")
    trade = desk.buy()["trade_id"]
    desk.quote(at("15:30:00", friday), "201.00")
    sunday = desk.move(at("10:00:00", "2026-12-20"))
    assert (outcome(sunday), sunday["replay_at"][:10]) == (([trade], []), "2026-12-20")
    assert outcome(desk.move(at("15:30:00", "2026-12-21"))) == ([], [])


def test_an_unresolved_trade_waits_for_the_user(desk: Desk) -> None:
    """A later advance neither lists nor changes it, and the user can sell at a fresh price."""
    trade = desk.buy()["trade_id"]
    assert outcome(desk.move(at("10:00:00", WEDNESDAY))) == ([], [trade])
    stuck = position(desk, trade)
    assert (stuck["state"], stuck["closed_at"]) == ("unresolved", None)
    (shown,) = ok(desk.portfolio())["positions"]
    assert shown["state"] == "unresolved"
    desk.quote(at("15:30:00", WEDNESDAY), "150.00")
    assert outcome(desk.move(at("10:00:00", "2026-12-17"))) == ([], [])
    assert position(desk, trade) == stuck
    desk.quote(at("10:00:00", "2026-12-17"), "190.00")
    blocked = ok(desk.preview(stop="180.00"))
    assert states(blocked)["unresolved_position"] == "violation"
    receipt = ok(desk.confirm(ok(desk.exit(trade))["preview_id"]), 201)
    assert (receipt["price"], receipt["cash_after"]) == ("190.00", "99000.00")
    assert position(desk, trade)["state"] == "closed"


def test_the_clock_only_moves_forward_inside_the_calendar(desk: Desk) -> None:
    before = desk.state()
    for to in (TEN, TEN - TICK, at("10:00:00", "2026-12-19"), at("00:00:00", "2026-12-12")):
        refused(desk.advance(to, 1), *TO)
        refused(desk.advance(to, 9), *TO)  # 422 comes before the 409 on the revision.
    for text in ("0001-01-01T00:00:00Z", "9999-12-31T18:29:59.999999Z"):
        refused(desk.advance(datetime.fromisoformat(text), 1), *TO)
    assert desk.state() == before
    assert ok(desk.advance(TEN + TICK, 1))["replay_at"] == "2026-12-15T10:00:00.000001+05:30"
    assert ok(desk.advance(at("23:59:59", "2026-12-18"), 2))["account_revision"] == 3


def test_a_stale_revision_moves_nothing(desk: Desk) -> None:
    desk.buy()
    before = desk.state()
    for revision in (1, 3):
        refused(desk.advance(HALF_PAST, revision), 409, "CONFLICT")
    assert desk.state() == before


def test_a_lost_answer_is_found_again_also_after_a_later_move(desk: Desk) -> None:
    """The clock already stands at the target, so any state check first would refuse a move
    that worked."""
    trade = desk.buy()["trade_id"]
    desk.quote(CLOSE, "210.00")
    key = fresh_key()
    with pytest.MonkeyPatch.context() as patch:
        lose_answers(patch)
        refused(desk.advance(CLOSE, 2, key), 503, "UNAVAILABLE")
    moved = desk.state()
    again = ok(desk.advance(CLOSE, 2, key))
    assert (outcome(again), again["account_revision"]) == (([trade], []), 3)
    assert desk.state() == moved
    later = ok(desk.advance(at("10:00:00", WEDNESDAY), 3))
    assert later["account_revision"] == 4
    before = desk.state()
    assert ok(desk.advance(CLOSE, 2, key)) == again
    assert desk.state() == before


def test_one_key_names_one_move(desk: Desk) -> None:
    key = fresh_key()
    first = ok(desk.advance(HALF_PAST, 1, key))
    before = desk.state()
    refused(desk.advance(HALF_PAST + SECOND, 1, key), 409, "IDEMPOTENCY_CONFLICT")
    refused(desk.advance(HALF_PAST, 2, key), 409, "IDEMPOTENCY_CONFLICT")
    # The same instant in another spelling is the same command.
    body = {"expected_revision": 1, "to": "2026-12-15T05:00:00.000Z"}
    assert ok(desk.call("POST", "/paper/advance", key=key, json=body)) == first
    assert desk.state() == before


@pytest.mark.parametrize("held", [2, 1])
def test_a_close_beyond_money_undoes_the_whole_move(make_desk: MakeDesk, held: int) -> None:
    """W03-D10. Another trade closes first. Two shares at this price do not fit, and the value
    of one fits but not with the cash added."""
    desk = make_desk()
    other = desk.listed("other", f"T_{desk.tag}")
    desk.trade("a", ("buy", 10, "200", TEN))
    desk.trade("b", ("buy", held, "200", TEN), instrument=other)
    desk.quote(CLOSE, "210.00")
    desk.quote(CLOSE, "99999999999999", instrument_id=other)
    before = desk.state()
    refused(desk.advance(CLOSE, 1), 500, "INTERNAL")
    assert desk.state() == before
    assert before["accounts"][0]["replay_at"] == TEN
    # A later quote of the same session repairs it, so nothing else was wrong.
    desk.quote(CLOSE, "220.00", instrument_id=other, source_revision="v2")
    assert len(ok(desk.advance(CLOSE, 1))["auto_closed_trade_ids"]) == 2


def test_a_delivery_holding_is_not_valued_by_an_advance(desk: Desk) -> None:
    desk.trade("t", ("buy", 2, "200", TEN), segment="delivery")
    desk.quote(CLOSE, "99999999999999")
    assert outcome(desk.move(CLOSE)) == ([], [])
    refused(desk.portfolio(), 500, "INTERNAL")


def test_an_advance_touches_only_its_own_account(make_desk: MakeDesk) -> None:
    mine = make_desk("a")
    other = make_desk("b", instrument=mine.instrument_id)
    for desk in (mine, other):
        desk.quote(TEN, "200.00")
        desk.buy()
    other.quote(CLOSE, "210.00")
    before = other.state()
    # A quote of the other dataset does not close this trade.
    assert len(outcome(mine.move(CLOSE))[1]) == 1
    assert other.state() == before
