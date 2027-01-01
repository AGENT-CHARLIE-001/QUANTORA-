"""POST /paper/previews. Limits: risk 1000, daily loss 3000, 5 entries, 25 % exposure."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.core import clock
from app.modules.analytics.amounts import RecordError
from app.modules.paper import commands
from tests.db.world import Row
from tests.integration.paper.conftest import RULES, Desk, MakeDesk, at, ok, refused, states

TEN = at("10:00:00")
EARLY = at("09:30:00")
SECOND = timedelta(seconds=1)
TOO_LARGE = (422, "VALIDATION_ERROR", [("quantity", "out_of_range")])
ENTRY = {
    "stop_below_entry",
    "planned_risk",
    "projected_daily_loss",
    "daily_entries",
    "exposure_pct",
    "cash_required",
}

# It makes the instrument visible, but no order may use its price.
BAR: Row = {
    "kind": "bar",
    "interval_code": "1m",
    "data": {"open": "200", "high": "200", "low": "200", "close": "200", "volume": 1},
}


def check(preview: Row, rule: str) -> tuple[Any, Any, str]:
    (found,) = [c for c in preview["checks"] if c["rule"] == rule]
    return found["actual"], found["threshold"], found["state"]


def not_executable(desk: Desk, reply: Any, status: str) -> Row:
    """Answers 200 without an ID and stores nothing."""
    body = ok(reply)
    assert (body["status"], body["preview_id"], body["expires_at"]) == (status, None, None)
    assert desk.stored("previews") == []
    return body


def test_the_documented_entry(desk: Desk) -> None:
    before = desk.state()
    earliest = clock.now() + timedelta(seconds=60)
    body = ok(desk.preview())
    latest = clock.now() + timedelta(seconds=60)
    (stored,) = desk.stored("previews")
    assert body == {
        "status": "compliant",
        "preview_id": stored["preview_id"],
        "expires_at": body["expires_at"],
        "replay_at": "2026-12-15T10:00:00+05:30",
        "quote": {
            "id": f"q1_{desk.tag}",
            "price": "200.00",
            "source": desk.dataset_id,
            "at": "2026-12-15T10:00:00+05:30",
        },
        "rule_version": 1,
        "checks": body["checks"],
        "evidence": [f"q1_{desk.tag}", desk.rule_id, f"{desk.account_id}-rev1"],
    }
    assert {c["rule"]: check(body, c["rule"]) for c in body["checks"]} == {
        "stop_below_entry": ("190.00", "200.00", "pass"),
        "planned_risk": ("1000.00", "1000.00", "pass"),
        "projected_daily_loss": ("1000.00", "3000.00", "pass"),
        "daily_entries": (1, 5, "pass"),
        "exposure_pct": ("20.00", "25.00", "pass"),
        "cash_required": ("20000.00", "100000.00", "pass"),
    }
    # Server time decides the expiry, and the replay clock the age of the data.
    assert earliest <= stored["expires_at"] <= latest
    assert datetime.fromisoformat(body["expires_at"]) == stored["expires_at"]
    wanted = {
        "account_id": desk.account_id,
        "principal_id": desk.principal_id,
        "instrument_id": desk.instrument_id,
        "trade_id": None,
        "side": "buy",
        "segment": "intraday",
        "quantity": 100,
        "stop": Decimal("190"),
        "rule_id": desk.rule_id,
        "quote_id": f"q1_{desk.tag}",
        "price": Decimal("200"),
        "replay_at": TEN,
        "account_revision": 1,
        "consumed_at": None,
    }
    assert {name: stored[name] for name in wanted} == wanted
    after = desk.state()
    del before["previews"], after["previews"]
    assert after == before


def test_every_broken_limit_is_reported(desk: Desk) -> None:
    body = not_executable(desk, desk.preview(quantity=501, stop="190.01"), "violation")
    assert states(body) == {
        "stop_below_entry": "pass",
        "planned_risk": "violation",
        "projected_daily_loss": "violation",
        "daily_entries": "pass",
        "exposure_pct": "violation",
        "cash_required": "violation",
    }
    assert check(body, "cash_required") == ("100200.00", "100000.00", "violation")


def test_a_stop_at_the_price_leaves_the_risk_unknown(desk: Desk) -> None:
    body = not_executable(desk, desk.preview(stop="200.00"), "violation")
    found = states(body)
    assert found["stop_below_entry"] == "violation"
    assert (found["planned_risk"], found["projected_daily_loss"]) == ("unknown", "unknown")


@pytest.mark.parametrize(("seconds", "status"), [(60, "compliant"), (61, "incomplete")])
def test_a_quote_is_usable_for_sixty_seconds(
    make_desk: MakeDesk, seconds: int, status: str
) -> None:
    desk = make_desk()
    desk.quote(TEN - seconds * SECOND, "200.00")
    body = ok(desk.preview())
    assert body["status"] == status
    assert body["quote"]["price"] == "200.00"  # Shown with its time, also when it is too old.
    assert len(desk.stored("previews")) == (1 if seconds == 60 else 0)
    if seconds == 61:
        assert set(states(body)) == ENTRY
        assert check(body, "cash_required") == (None, "100000.00", "unknown")
        assert check(body, "daily_entries") == (1, 5, "pass")


def test_a_later_or_not_yet_available_quote_is_never_used(make_desk: MakeDesk) -> None:
    desk = make_desk()
    desk.quote(TEN - 90 * SECOND, "200.00")
    desk.quote(TEN - 30 * SECOND, "150.00", late=31)
    desk.quote(TEN + timedelta(microseconds=1), "151.00")
    body = not_executable(desk, desk.preview(), "incomplete")
    assert body["quote"]["price"] == "200.00"


@pytest.mark.parametrize(
    ("moment", "session"),
    [
        (at("15:30:00"), "violation"),
        (at("09:14:59"), "violation"),
        (at("10:00:00", "2026-12-19"), "unknown"),  # After the last stored session.
        (at("10:00:00", "2026-12-12"), "unknown"),
    ],
)
def test_outside_trading_hours(make_desk: MakeDesk, moment: datetime, session: str) -> None:
    """An entry is incomplete. An exit breaks the session rule, unless no calendar covers it."""
    desk = make_desk("a", clock=moment)
    desk.quote(moment, "200.00")
    desk.trade("t", ("buy", 100, "200", moment - timedelta(hours=1)), segment="delivery")
    entry = not_executable(desk, desk.preview(), "incomplete")
    assert states(entry)["stop_below_entry"] == "unknown"
    leave = desk.exit(f"t_{desk.tag}", segment="delivery")
    body = not_executable(desk, leave, "violation" if session == "violation" else "incomplete")
    assert states(body) == {
        "ownership": "pass",
        "quantity": "pass",
        "session": session,
        "fill_price": "unknown",
    }


def test_a_closed_day_between_sessions(make_desk: MakeDesk) -> None:
    desk = make_desk("a", days=(14, 16), clock=TEN)
    desk.quote(TEN, "200.00")
    desk.trade("t", ("buy", 100, "200", at("10:00:00", "2026-12-14")), segment="delivery")
    body = not_executable(desk, desk.exit(f"t_{desk.tag}", segment="delivery"), "violation")
    assert check(body, "session") == (False, True, "violation")


@pytest.mark.parametrize("quantity", [499_999_999_999, 500_000_000_000, 2**53 - 1])
def test_a_quantity_beyond_money_is_a_422(make_desk: MakeDesk, quantity: int) -> None:
    """At 200, 499,999,999,999 shares cost 99999999999800.00 and one more does not fit."""
    desk = make_desk("a", cash="99999999999999")
    desk.quote(TEN, "200.00")
    reply = desk.preview(quantity=quantity, stop="199.99")
    if quantity == 499_999_999_999:
        body = not_executable(desk, reply, "violation")
        assert check(body, "cash_required") == (
            "99999999999800.00",
            "99999999999999.00",
            "pass",
        )
    else:
        refused(reply, *TOO_LARGE)
        assert desk.stored("previews") == []


def test_other_amounts_beyond_money_are_a_422(make_desk: MakeDesk) -> None:
    desk = make_desk("a", cash="1")
    desk.quote(TEN, "200.00")
    # 20,000,000,000 x 200 is 400,000,000,000,000 percent of one rupee.
    refused(desk.preview(quantity=20_000_000_000, stop="199.99"), *TOO_LARGE)
    # The cash after this exit would not fit, although the proceeds do.
    rich = make_desk("b", cash="99999999999999")
    rich.quote(TEN, "300.00")
    trade = rich.trade("t", ("buy", 1, "200", EARLY))
    refused(rich.exit(trade, quantity=1), *TOO_LARGE)


def test_a_violation_outranks_a_missing_price(make_desk: MakeDesk) -> None:
    desk = make_desk("a", config={"max_entries": 1})
    desk.quote(TEN, "200.00", **BAR)
    desk.trade("t", ("buy", 1, "200", EARLY), segment="delivery")
    body = not_executable(desk, desk.preview(), "violation")
    assert (body["quote"], check(body, "daily_entries")) == (None, (2, 1, "violation"))
    assert body["evidence"] == [desk.rule_id, f"{desk.account_id}-rev1"]


@pytest.mark.parametrize("priced", [True, False])
@pytest.mark.parametrize("state", ["open", "unresolved"])
def test_a_held_position_blocks_its_segment_only(
    make_desk: MakeDesk, state: str, priced: bool
) -> None:
    """Held since Monday, so the intraday trade is unresolved and the delivery one is open."""
    desk = make_desk("a", cash="1000000")
    desk.quote(TEN, "200.00", **({} if priced else BAR))
    segment, other = ("delivery", "intraday") if state == "open" else ("intraday", "delivery")
    monday = at("10:00:00", "2026-12-14")
    desk.trade("t", ("buy", 1, "200", monday), segment=segment, state=state)
    rule = "existing_position" if state == "open" else "unresolved_position"
    body = not_executable(desk, desk.preview(segment=segment), "violation")
    assert check(body, rule) == (True, False, "violation")
    free = ok(desk.preview(segment=other))
    assert free["status"] == ("compliant" if priced else "incomplete")
    assert set(states(free)) == ENTRY


def test_the_account_counts_in_the_entry_checks(desk: Desk) -> None:
    """Today: a loss of 300 and an open trade of 20 at 200 with stop 180. Monday's loss and
    entry do not count."""
    monday = at("10:00:00", "2026-12-14")
    desk.trade("m", ("buy", 10, "200", monday), ("sell", 10, "100", monday + SECOND))
    desk.trade("l", ("buy", 10, "200", EARLY), ("sell", 10, "170", EARLY + SECOND))
    desk.trade("o", ("buy", 20, "200", EARLY), segment="delivery", stop="180")
    body = ok(desk.preview(quantity=50))
    assert body["status"] == "compliant"
    # Equity 100000 - 1000 - 300 = 98700, of which 4000 + 10000 would be in this share.
    assert check(body, "projected_daily_loss") == ("1200.00", "3000.00", "pass")
    assert check(body, "daily_entries") == (3, 5, "pass")
    assert check(body, "exposure_pct") == ("14.184397", "25.00", "pass")
    assert check(body, "cash_required") == ("10000.00", "94700.00", "pass")


def test_a_stale_mark_of_another_holding_blocks_the_entry(desk: Desk) -> None:
    """S08. Its value is part of the equity, so the exposure stays unknown."""
    other = desk.listed("other", f"T_{desk.tag}")
    desk.trade("t", ("buy", 10, "50", EARLY), instrument=other)
    desk.quote(TEN - 61 * SECOND, "50.00", instrument_id=other)
    body = not_executable(desk, desk.preview(), "incomplete")
    assert check(body, "exposure_pct") == (None, "25.00", "unknown")
    desk.quote(TEN - 60 * SECOND, "50.00", instrument_id=other)
    assert ok(desk.preview())["status"] == "compliant"


def test_an_open_trade_without_a_stop_leaves_the_daily_loss_unknown(desk: Desk) -> None:
    desk.trade("t", ("buy", 1, "200", EARLY), segment="delivery", stop=None)
    body = not_executable(desk, desk.preview(), "incomplete")
    assert check(body, "projected_daily_loss") == (None, "3000.00", "unknown")


def test_an_exit_ignores_entry_limits(make_desk: MakeDesk) -> None:
    desk = make_desk("a", config={"max_entries": 1, "max_risk": "0.01"})
    desk.quote(TEN, "205.00")
    trade = desk.trade("t", ("buy", 100, "200", EARLY))
    body = ok(desk.exit(trade))
    assert body["status"] == "compliant"
    assert [(c["rule"], *check(body, c["rule"])) for c in body["checks"]] == [
        ("ownership", True, True, "pass"),
        ("quantity", 100, 100, "pass"),
        ("session", True, True, "pass"),
        ("fill_price", "205.00", "205.00", "pass"),
    ]
    (stored,) = desk.stored("previews")
    assert (stored["side"], stored["trade_id"], stored["stop"]) == ("sell", trade, None)


def test_an_exit_covers_the_whole_open_trade(desk: Desk) -> None:
    other = desk.listed("other", f"T_{desk.tag}")
    desk.quote(TEN, "50.00", instrument_id=other)
    held = desk.trade("t", ("buy", 100, "200", EARLY))
    sold = desk.trade(
        "s", ("buy", 100, "200", EARLY), ("sell", 100, "200", TEN), segment="delivery"
    )
    for change, rule, wanted in (
        ({"quantity": 99}, "quantity", (99, 100, "violation")),
        ({"quantity": 101}, "quantity", (101, 100, "violation")),
        ({"segment": "delivery"}, "ownership", (False, True, "violation")),
        ({"instrument_id": other}, "ownership", (False, True, "violation")),
    ):
        body = not_executable(desk, desk.exit(held, **change), "violation")
        assert check(body, rule) == wanted
    body = not_executable(desk, desk.exit(sold, segment="delivery"), "violation")
    assert check(body, "ownership") == (False, True, "violation")
    assert check(body, "quantity") == (100, None, "unknown")


@pytest.mark.parametrize("age", [61, None])
def test_an_exit_without_a_usable_price_is_incomplete(make_desk: MakeDesk, age: int | None) -> None:
    desk = make_desk()
    desk.quote(TEN, "200.00", **BAR)
    if age:
        desk.quote(TEN - age * SECOND, "205.00")
    trade = desk.trade("t", ("buy", 100, "200", EARLY))
    body = not_executable(desk, desk.exit(trade), "incomplete")
    assert check(body, "fill_price") == (None, None, "unknown")


def test_a_held_instrument_without_any_price_is_not_unknown(desk: Desk) -> None:
    """Section 4: 404 is for a missing trade or an unknown instrument, and the holder of a trade
    knows both. An entry, or an exit that names another instrument, still gets the 404."""
    dark = desk.listed("dark", f"D_{desk.tag}")
    other = desk.listed("other", f"T_{desk.tag}")
    desk.quote(TEN + SECOND, "205.00", instrument_id=dark)
    trade = desk.trade("t", ("buy", 100, "200", EARLY), instrument=dark)
    body = not_executable(desk, desk.exit(trade, instrument_id=dark), "incomplete")
    assert body["quote"] is None
    assert body["evidence"] == [desk.rule_id, f"{desk.account_id}-rev1"]
    assert states(body) == {
        "ownership": "pass",
        "quantity": "pass",
        "session": "pass",
        "fill_price": "unknown",
    }
    refused(desk.preview(instrument_id=dark), 404, "NOT_FOUND")
    refused(desk.exit(trade, instrument_id=other), 404, "NOT_FOUND")


def test_an_exit_without_an_effective_rule_is_incomplete(make_desk: MakeDesk) -> None:
    """A stored preview must name a rule. Live commands cannot create such a trade."""
    desk = make_desk("a", ruled=False)
    desk.rule(1, TEN + SECOND)
    desk.quote(TEN, "205.00")
    trade = desk.trade("t", ("buy", 100, "200", EARLY), stop=None)
    body = not_executable(desk, desk.exit(trade), "incomplete")
    assert set(states(body).values()) == {"pass"}
    assert body["rule_version"] is None
    entry = not_executable(desk, desk.preview(segment="delivery"), "incomplete")
    assert check(entry, "planned_risk") == ("1500.00", None, "unknown")


def test_the_version_in_force_decides(desk: Desk) -> None:
    desk.rule(2, TEN, max_risk="999.99")
    desk.rule(3, TEN + SECOND, max_risk="5000.00")
    body = not_executable(desk, desk.preview(), "violation")
    assert (body["rule_version"], check(body, "planned_risk")) == (
        2,
        ("1000.00", "999.99", "violation"),
    )


def test_foreign_and_unknown_ids_give_the_same_404(desk: Desk, make_desk: MakeDesk) -> None:
    other = make_desk("b")
    other.quote(TEN, "200.00")
    foreign = other.trade("t", ("buy", 100, "200", EARLY))
    hidden = desk.listed("hidden", f"H_{desk.tag}")  # Only a quote after the clock.
    desk.quote(TEN + SECOND, "1.00", instrument_id=hidden)
    before = desk.state(), other.state()
    answers = []
    for reply in (
        desk.preview(instrument_id="ins_unknown"),
        desk.preview(instrument_id=other.instrument_id),
        desk.preview(instrument_id=hidden),
        desk.exit("trd_unknown"),
        desk.exit(foreign),
        desk.exit(foreign, instrument_id=other.instrument_id),
    ):
        refused(reply, 404, "NOT_FOUND")
        answers.append({k: v for k, v in reply.json().items() if k != "trace_id"})
    assert answers == [answers[0]] * 6
    assert (desk.state(), other.state()) == before


def test_a_price_of_another_dataset_is_not_used(make_desk: MakeDesk) -> None:
    mine = make_desk("a")
    other = make_desk("b", instrument=mine.instrument_id)
    other.quote(TEN, "200.00")
    mine.quote(TEN - 61 * SECOND, "201.00")
    body = not_executable(mine, mine.preview(), "incomplete")
    assert body["quote"]["price"] == "201.00"


@pytest.mark.parametrize("during", ["read", "check"])
def test_contradictory_records_refuse_the_entry(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    during: str,
) -> None:
    def fail(*_: Any, **__: Any) -> Any:
        raise RecordError("canary-record")

    monkeypatch.setattr(
        commands, "read_risk_snapshot" if during == "read" else "evaluate_risk", fail
    )
    body = not_executable(desk, desk.preview(), "incomplete")
    found = states(body)
    assert set(found) == ENTRY and "existing_position" not in found
    assert check(body, "planned_risk") == (None, RULES["max_risk"], "unknown")
    logged = "".join(capfd.readouterr())
    (line,) = [line for line in logged.splitlines() if "paper_records_refused" in line]
    assert '"error": "RecordError"' in line and desk.account_id in line
    assert "canary-record" not in logged


def test_stored_fills_that_contradict_each_other_refuse_the_entry(desk: Desk) -> None:
    """More sold than bought, which only a stored contradiction can show."""
    desk.trade("t", ("buy", 1, "200", EARLY), segment="delivery")
    desk.setup.add(
        "paper_orders",
        order_id=f"extra_{desk.tag}",
        account_id=desk.account_id,
        trade_id=f"t_{desk.tag}",
        preview_id=None,
        side="sell",
        quantity=2,
        origin="seed",
        executed_at=EARLY,
    )
    desk.setup.add(
        "fills",
        fill_id=f"extra_{desk.tag}",
        account_id=desk.account_id,
        order_id=f"extra_{desk.tag}",
        execution_id=f"extra_{desk.tag}",
        quantity=2,
        executed_at=EARLY,
    )
    body = not_executable(desk, desk.preview(), "incomplete")
    assert check(body, "daily_entries") == (None, 5, "unknown")
