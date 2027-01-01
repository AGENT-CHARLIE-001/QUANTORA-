"""GET /portfolio and GET /trades. Expected amounts are worked out by hand."""

import base64
import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.contracts.routes import PREFIX
from app.modules.access.service import digest
from tests.db.world import Row
from tests.integration.conftest import SetupRows
from tests.integration.paper.conftest import Desk, MakeDesk, at, ok, refused

TEN, HALF_PAST = at("10:00:00"), at("10:30:00")
INVALID = "VALIDATION_ERROR"


def amounts(body: Row) -> tuple[Any, ...]:
    names = ("cash", "realised_gross_pnl", "unrealised_gross_pnl", "equity")
    return tuple(body[name] for name in names)


def test_a_fresh_account_matches_the_documented_answer(desk: Desk) -> None:
    assert ok(desk.portfolio()) == {
        "account_id": desk.account_id,
        "account_revision": 1,
        "dataset_id": desk.dataset_id,
        "as_of": "2026-12-15T10:00:00+05:30",
        "replay_at": "2026-12-15T10:00:00+05:30",
        "simulated": True,
        "cash": "100000.00",
        "realised_gross_pnl": "0.00",
        "unrealised_gross_pnl": "0.00",
        "equity": "100000.00",
        "positions": [],
        "missing_marks": [],
    }


def test_the_past_is_rebuilt_from_executions(desk: Desk) -> None:
    """Bought 100 at 200 at 10:00 and sold at 205 at 10:30. Cash now is 100500."""
    trade = desk.trade("t", ("buy", 100, "200", TEN), ("sell", 100, "205", HALF_PAST))
    desk.setup.update("accounts", desk.account, replay_at=at("11:00:00"), revision=3)
    tick = timedelta(microseconds=1)
    cases = [
        (TEN - tick, ("100000.00", "0.00", "0.00", "100000.00"), 0),
        (TEN, ("80000.00", "0.00", "0.00", "100000.00"), 1),
        (HALF_PAST - tick, ("80000.00", "0.00", "0.00", "100000.00"), 1),
        (HALF_PAST, ("100500.00", "500.00", "0.00", "100500.00"), 0),
    ]
    for moment, wanted, held in cases:
        body = ok(desk.portfolio(as_of=moment.isoformat()))
        assert (amounts(body), len(body["positions"])) == (wanted, held), moment
        assert (body["account_revision"], body["replay_at"][11:16]) == (3, "11:00")
        assert body["as_of"] == moment.isoformat()
    (position,) = ok(desk.portfolio(as_of=TEN.isoformat()))["positions"]
    assert position == {
        "trade_id": trade,
        "instrument_id": desk.instrument_id,
        "symbol": desk.symbol,
        "segment": "intraday",
        "state": "open",
        "open_qty": 100,
        "average_entry": "200.00",
        "mark": "200.00",
        "mark_at": "2026-12-15T10:00:00+05:30",
        "source": desk.dataset_id,
        "unrealised_gross_pnl": "0.00",
    }


def test_a_mark_is_shown_however_old_and_never_early(make_desk: MakeDesk) -> None:
    desk = make_desk()
    desk.quote(TEN, "200.00")
    desk.quote(HALF_PAST, "207.50", late=60)
    desk.trade("t", ("buy", 100, "200", TEN), segment="delivery")
    for clock, mark, gain in (
        (HALF_PAST, "200.00", "0.00"),
        (at("10:31:00"), "207.50", "750.00"),
        (at("12:00:00", "2026-12-17"), "207.50", "750.00"),
    ):
        desk.setup.update("accounts", desk.account, replay_at=clock)
        body = ok(desk.portfolio())
        (position,) = body["positions"]
        assert (position["mark"], position["unrealised_gross_pnl"]) == (mark, gain)
        assert body["unrealised_gross_pnl"] == gain
        assert position["mark_at"][11:16] == ("10:00" if mark == "200.00" else "10:30")


def test_a_missing_mark_leaves_the_totals_unknown(desk: Desk) -> None:
    dark = desk.listed("dark", f"D_{desk.tag}")
    desk.trade("seen", ("buy", 10, "200", TEN))
    desk.trade("dark", ("buy", 10, "50", TEN), instrument=dark)
    body = ok(desk.portfolio())
    assert amounts(body) == ("97500.00", "0.00", None, None)
    assert body["missing_marks"] == [dark]
    marks = {p["instrument_id"]: (p["mark"], p["mark_at"], p["source"]) for p in body["positions"]}
    assert marks[dark] == (None, None, None)
    assert marks[desk.instrument_id][0] == "200.00"


def test_several_fills_keep_the_exact_cost(desk: Desk) -> None:
    desk.trade("t", ("buy", 100, "200", at("09:30:00")), ("buy", 200, "200.01", at("09:31:00")))
    body = ok(desk.portfolio())
    (position,) = body["positions"]
    # 60002 / 300 = 200.00666..., while the loss of 2.00 is exact.
    assert (position["average_entry"], position["unrealised_gross_pnl"]) == ("200.006667", "-2.00")
    assert amounts(body) == ("39998.00", "0.00", "-2.00", "99998.00")


def test_an_unresolved_state_begins_at_the_close(desk: Desk) -> None:
    desk.trade("t", ("buy", 10, "200", TEN), state="unresolved")
    desk.trade("d", ("buy", 10, "200", TEN), segment="delivery")
    desk.setup.update("accounts", desk.account, replay_at=at("09:15:00", "2026-12-16"))
    close = at("15:30:00")
    for moment, wanted in ((close - timedelta(microseconds=1), "open"), (close, "unresolved")):
        body = ok(desk.portfolio(as_of=moment.isoformat()))
        assert {p["segment"]: p["state"] for p in body["positions"]} == {
            "intraday": wanted,
            "delivery": "open",
        }


def test_only_times_up_to_the_clock_are_answered(desk: Desk) -> None:
    field = [("as_of", "out_of_range")]
    for late in ("2026-12-15T10:00:00.000001+05:30", "9999-12-31T18:29:59.999999Z"):
        refused(desk.portfolio(as_of=late), 422, INVALID, field)
    for early in ("0001-01-01T00:00:00Z", "2026-12-15T10:00:00+23:59"):
        assert ok(desk.portfolio(as_of=early))["as_of"] == early


@pytest.mark.parametrize("held", [2, 1])
def test_an_amount_beyond_money_is_a_500(make_desk: MakeDesk, held: int) -> None:
    """W03-D10. Two shares do not fit at this mark. One fits, but not with the cash added."""
    desk = make_desk()
    desk.trade("t", ("buy", held, "200", at("09:30:00")))
    assert ok(desk.portfolio())["equity"] is None
    desk.quote(TEN, "99999999999999.00")
    refused(desk.portfolio(), 500, "INTERNAL")


def key_for(setup_rows: SetupRows, principal_id: str) -> str:
    key = f"qk_seeded-{setup_rows.tag}"
    setup_rows.add(
        "api_keys",
        key_id=f"seeded_{setup_rows.tag}",
        principal_id=principal_id,
        digest=digest(key),
    )
    return key


def test_q001_matches_the_documented_page(client: TestClient, setup_rows: SetupRows) -> None:
    headers = {"X-API-Key": key_for(setup_rows, "learner-a")}
    assert ok(client.get(f"{PREFIX}/trades", headers=headers)) == {
        "items": [
            {
                "trade_id": "Q-001",
                "instrument_id": "sim_abc",
                "symbol": "ABC",
                "segment": "intraday",
                "state": "closed",
                "opened_at": "2026-12-15T10:15:00+05:30",
                "closed_at": "2026-12-15T11:42:00+05:30",
                "gross_pnl": "-4500.00",
                "fills": [
                    {
                        "fill_id": "f1",
                        "order_id": "o1",
                        "side": "buy",
                        "quantity": 100,
                        "price": "1500.00",
                        "executed_at": "2026-12-15T10:15:00+05:30",
                    },
                    {
                        "fill_id": "f2",
                        "order_id": "o2",
                        "side": "sell",
                        "quantity": 100,
                        "price": "1455.00",
                        "executed_at": "2026-12-15T11:42:00+05:30",
                    },
                ],
            }
        ],
        "next_cursor": None,
    }
    body = ok(client.get(f"{PREFIX}/portfolio", headers=headers))
    assert amounts(body) == ("995500.00", "-4500.00", "0.00", "995500.00")


def day(number: int, clock: str = "10:00:00") -> Any:
    return at(clock, f"2026-12-{number}")


@pytest.fixture
def history(make_desk: MakeDesk) -> Desk:
    """Five closed trades. b and c opened at the same instant."""
    desk = make_desk("a", clock=day(17))
    other = desk.listed("other", f"T_{desk.tag}")
    trades: list[tuple[str, Any, dict[str, Any]]] = [
        ("a", day(14), {}),
        ("b", day(15), {}),
        ("c", day(15), {"segment": "delivery"}),
        ("d", day(16, "00:00:00"), {"instrument": other}),
        ("e", day(16, "23:59:59"), {}),
    ]
    for name, opened, more in trades:
        sold = opened + timedelta(seconds=1)
        desk.trade(name, ("buy", 1, "10", opened), ("sell", 1, "11", sold), **more)
    return desk


def names(page: Row) -> str:
    return "".join(item["trade_id"][0] for item in page["items"])


def test_pages_follow_the_order_without_gaps(history: Desk) -> None:
    assert names(ok(history.trades())) == "edcba"
    found, cursor = "", None
    for size in (1, 1, 2, 1):
        page = ok(history.trades(limit=size, **({"cursor": cursor} if cursor else {})))
        found, cursor = found + names(page), page["next_cursor"]
    assert (found, cursor) == ("edcba", None)
    assert names(ok(history.trades(limit=5))) == "edcba"
    assert ok(history.trades(limit=5))["next_cursor"] is None


def test_filters(history: Desk) -> None:
    for query, wanted in (
        ({"segment": "delivery"}, "c"),
        ({"symbol": f"T_{history.tag}"}, "d"),
        ({"symbol": "unknown"}, ""),
        # Both edges of the India date, which is not the UTC date for d.
        ({"from_date": "2026-12-16"}, "ed"),
        ({"to_date": "2026-12-15"}, "cba"),
        ({"from_date": "2026-12-15", "to_date": "2026-12-15"}, "cb"),
        ({"from_date": "0001-01-01", "to_date": "9999-12-31"}, "edcba"),
    ):
        page = ok(history.trades(**query))
        assert (names(page), page["next_cursor"]) == (wanted, None), query


def test_a_trade_after_the_clock_stays_hidden(history: Desk) -> None:
    history.setup.update("accounts", history.account, replay_at=day(15))
    page = ok(history.trades())
    assert names(page) == "cba"
    # Sold one second later, so both are still open at this clock.
    assert [(t["state"], len(t["fills"]), t["gross_pnl"]) for t in page["items"][:2]] == [
        ("open", 1, None)
    ] * 2


def test_a_cursor_ends_when_the_account_changes(history: Desk) -> None:
    cursor = ok(history.trades(limit=2))["next_cursor"]
    assert names(ok(history.trades(limit=2, cursor=cursor))) == "cb"
    history.setup.update("accounts", history.account, revision=2)
    refused(history.trades(limit=2, cursor=cursor), 409, "CURSOR_STALE")


def test_a_cursor_belongs_to_its_principal_and_filters(history: Desk, make_desk: MakeDesk) -> None:
    field = [("cursor", "invalid")]
    cursor = ok(history.trades(limit=2))["next_cursor"]
    refused(history.trades(cursor=cursor, segment="intraday"), 422, INVALID, field)
    other = make_desk("b")
    other.trade("z", ("buy", 1, "10", TEN))
    refused(other.trades(cursor=cursor), 422, INVALID, field)
    # A changed cursor cannot name a trade of another account.
    last, revision, bound = json.loads(base64.urlsafe_b64decode(cursor))
    assert last.startswith("d_")
    contents: list[Any] = [
        [f"z_{other.tag}", revision, bound],
        [f"unknown_{other.tag}", revision, bound],
        ["a\x00b", revision, bound],
        [last, str(revision), bound],
        [last, revision],
        {"last": last},
    ]
    forged = [base64.urlsafe_b64encode(json.dumps(c).encode()).decode() for c in contents]
    nested = base64.urlsafe_b64encode(b"[" * 20000).decode()
    for bad in [*forged, nested, "x", "%%%", "\u00e9", cursor[:-8]]:
        refused(history.trades(cursor=bad), 422, INVALID, field)


def test_accounts_do_not_see_each_other(make_desk: MakeDesk) -> None:
    mine, other = make_desk("a"), make_desk("b")
    other.trade("t", ("buy", 10, "200", TEN))
    assert ok(mine.trades()) == {"items": [], "next_cursor": None}
    body = ok(mine.portfolio())
    assert (body["account_id"], body["positions"]) == (mine.account_id, [])
    assert amounts(body) == ("100000.00", "0.00", "0.00", "100000.00")


def test_a_mark_comes_from_the_own_dataset_only(make_desk: MakeDesk) -> None:
    mine = make_desk("a")
    other = make_desk("b", instrument=mine.instrument_id)
    other.quote(TEN, "999.00")
    mine.trade("t", ("buy", 10, "200", TEN))
    assert ok(mine.portfolio())["missing_marks"] == [mine.instrument_id]
    mine.quote(at("09:59:00"), "201.00")
    (position,) = ok(mine.portfolio())["positions"]
    assert (position["mark"], position["source"]) == ("201.00", mine.dataset_id)


def test_head_answers_like_get_and_changes_nothing(desk: Desk) -> None:
    before = desk.state()
    for path in ("/portfolio", "/trades"):
        reply = desk.call("HEAD", path)
        assert (reply.status_code, reply.content) == (200, b"")
    assert desk.state() == before
