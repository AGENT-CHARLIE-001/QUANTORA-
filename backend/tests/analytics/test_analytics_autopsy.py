"""F01. Expected values are worked out by hand from Feature Specifications section 3 and LLD 5."""

import json
from decimal import ROUND_DOWN, Decimal, localcontext
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contracts.investigations import Source
from app.contracts.portfolio import Fill
from app.contracts.results import (
    Autopsy,
    Benchmark,
    FailedSection,
    Hypothetical,
    OpenTrade,
    Unavailable,
)
from app.modules.analytics.amounts import shown
from app.modules.analytics.autopsy import compare_benchmark, reconstruct
from app.modules.analytics.position import read_position
from tests.analytics.records import NOON, bar, fill, plan

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples"
BUY = fill("f1", "buy", 100, "1500.00", "10:15")
SELL = fill("f2", "sell", 100, "1455.00", "11:42")
PLAN = plan("1480.00", "10:10")


def autopsy(
    fills: list[Source], recorded: Source | None = PLAN, *, hypothetical: bool = True
) -> Autopsy:
    result = reconstruct("Q-001", fills, recorded, as_of=NOON, hypothetical=hypothetical)
    assert isinstance(result, Autopsy)
    return result


def amounts(result: Autopsy) -> tuple[object, ...]:
    sale = result.hypothetical_sale
    values = (result.gross_pnl, result.planned_risk, result.loss_beyond_plan)
    return *values, sale.gross_pnl if isinstance(sale, Hypothetical) else sale


def test_q001_amounts_and_citations() -> None:
    result = autopsy([BUY, SELL])
    assert amounts(result) == ("-4500.00", "2000.00", "2500.00", "-2000.00")
    assert result.timeline == ("S-f1", "S-f2")
    assert isinstance(result.hypothetical_sale, Hypothetical)
    assert result.hypothetical_sale.assumed_exit == "1480.00"
    assert result.hypothetical_sale.evidence == ("S-f1", "PLAN")


@pytest.mark.parametrize("name", ["q-001-completed", "q-001-missing-stop"])
def test_q001_equals_the_published_example(name: str) -> None:
    report = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    by_id = {row["id"]: Source.model_validate_json(json.dumps(row)) for row in report["sources"]}
    result = reconstruct("Q-001", [by_id["E1"], by_id["E2"]], by_id["E3"], as_of=NOON)
    assert result.model_dump(exclude_defaults=True) == Autopsy.model_validate_json(
        json.dumps(report["workflow_results"]["F01"])
    ).model_dump(exclude_defaults=True)


SPLIT = [
    fill("a", "buy", 20, "100.00", "10:00"),
    fill("b", "buy", 80, "105.00", "10:01"),
    fill("c", "sell", 100, "110.00", "11:00"),
]


def test_weighted_entry_and_a_repeated_fill() -> None:
    # 20 x 100 + 80 x 105 = 10400, so 104 a share. 11000 - 10400 = 600. At 99: 104 - 99 = 5 x 100.
    repeated = SPLIT[1].model_copy(update={"id": "again"})
    for fills in (SPLIT, [SPLIT[2], repeated, SPLIT[0], SPLIT[1]]):
        position = read_position([f.details for f in fills if isinstance(f.details, Fill)])
        assert (shown(position.weighted_entry), position.bought) == ("104.00", 100)
        assert amounts(autopsy(fills, plan("99.00", "09:59"))) == (
            "600.00",
            "500.00",
            "0.00",
            "-500.00",
        )


def test_equal_repeat_in_another_notation_is_the_same_fill() -> None:
    same = Fill(
        fill_id="f1",
        order_id="o-f1",
        side="buy",
        quantity=100,
        price="1500",
        executed_at="2026-12-15T04:45:00Z",
    )
    result = autopsy([BUY, SELL, BUY.model_copy(update={"details": same, "id": "again"})])
    assert (result.gross_pnl, result.timeline) == ("-4500.00", ("S-f1", "S-f2"))


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (fill("f1", "buy", 100, "1501.00", "10:15"), "recorded twice"),
        (fill("f1", "buy", 100, "1500.00", "10:15:01"), "recorded twice"),
        (fill("f1", "buy", 100, "1500.00", "10:15", order="other"), "recorded twice"),
        (fill("f3", "sell", 1, "1455.00", "11:43"), "exceed the shares held"),
        (fill("f3", "buy", 100, "999999999999.99", "10:20"), "supported money range"),
    ],
)
def test_contradictory_records_give_no_amount(extra: Source, message: str) -> None:
    result = reconstruct("Q-001", [BUY, SELL, extra], PLAN, as_of=NOON)
    assert isinstance(result, FailedSection) and message in result.reason


def test_sale_before_purchase_and_no_purchase_fail() -> None:
    early = fill("f2", "sell", 100, "1455.00", "10:14")
    assert isinstance(reconstruct("Q-001", [BUY, early], PLAN, as_of=NOON), FailedSection)
    assert isinstance(reconstruct("Q-001", [], PLAN, as_of=NOON), FailedSection)


@pytest.mark.parametrize(
    ("exit_price", "gross", "beyond"),
    [
        ("1480.00", "-2000.00", "0.00"),  # exactly the plan
        ("1479.99", "-2001.00", "1.00"),
        ("1480.01", "-1999.00", "0.00"),
        ("1500.00", "0.00", "0.00"),
        ("1501.00", "100.00", "0.00"),
    ],
)
def test_loss_beyond_plan_starts_after_the_planned_risk(
    exit_price: str, gross: str, beyond: str
) -> None:
    result = autopsy([BUY, fill("f2", "sell", 100, exit_price, "11:42")])
    assert (result.gross_pnl, result.loss_beyond_plan) == (gross, beyond)


@pytest.mark.parametrize("recorded", [None, plan(None, "10:10")])
def test_missing_stop_keeps_gross(recorded: Source | None) -> None:
    missing = Unavailable(state="unavailable", reason="No recorded stop at entry.")
    assert amounts(autopsy([BUY, SELL], recorded)) == ("-4500.00", missing, missing, missing)


@pytest.mark.parametrize(
    ("stop", "usable"), [("1499.99", True), ("1500.00", False), ("1501", False)]
)
def test_stop_must_lie_below_the_weighted_entry(stop: str, usable: bool) -> None:
    result = autopsy([BUY, SELL], plan(stop, "10:10"))
    assert result.gross_pnl == "-4500.00"
    if usable:
        assert amounts(result)[1:] == ("1.00", "4499.00", "-1.00")
    else:
        for value in amounts(result)[1:]:
            assert isinstance(value, Unavailable) and f"stop {stop} is not below" in value.reason


def test_stop_is_compared_with_the_exact_weighted_entry() -> None:
    # (1 x 100 + 2 x 100.01) / 3 = 100.006666..., so a stop of 100.006667 is above it and
    # 100.006666 below. Risk = 300.02 - 3 x 100.006666 = 0.000002.
    fills = [
        fill("a", "buy", 1, "100.00", "10:00"),
        fill("b", "buy", 2, "100.01", "10:01"),
        fill("c", "sell", 3, "100.00", "11:00"),
    ]
    assert autopsy(fills, plan("100.006666", "09:59")).planned_risk == "0.000002"
    assert isinstance(autopsy(fills, plan("100.006667", "09:59")).planned_risk, Unavailable)


@pytest.mark.parametrize(("time", "in_force"), [("10:00", True), ("10:00:01", False)])
def test_plan_must_exist_at_the_first_purchase(time: str, in_force: bool) -> None:
    risk = autopsy(SPLIT, plan("99.00", time)).planned_risk
    if in_force:
        assert risk == "500.00"
    else:
        assert isinstance(risk, Unavailable) and "after the first purchase" in risk.reason


def test_plan_of_another_trade_is_refused() -> None:
    assert PLAN.details
    foreign = PLAN.model_copy(
        update={"details": PLAN.details.model_copy(update={"trade_id": "Q-002"})}
    )
    with pytest.raises(ValueError, match="another trade"):
        reconstruct("Q-001", [BUY, SELL], foreign, as_of=NOON)


def test_open_trade_reports_the_remaining_quantity() -> None:
    result = reconstruct(
        "Q-001", [BUY, fill("f2", "sell", 99, "1455.00", "11:42")], PLAN, as_of=NOON
    )
    assert isinstance(result, OpenTrade)
    assert (result.open_quantity, result.evidence) == (1, ("S-f1", "S-f2"))


def test_records_after_as_of_do_not_exist_yet() -> None:
    exactly = reconstruct("Q-001", [BUY, SELL], PLAN, as_of="2026-12-15T11:42:00+05:30")
    before = reconstruct("Q-001", [BUY, SELL], PLAN, as_of="2026-12-15T11:41:59+05:30")
    assert isinstance(exactly, Autopsy)
    assert isinstance(before, OpenTrade) and before.open_quantity == 100
    late = fill("f2", "sell", 100, "1455.00", "11:42", available="12:01")
    assert isinstance(reconstruct("Q-001", [BUY, late], PLAN, as_of=NOON), OpenTrade)


@pytest.mark.parametrize("recorded", [PLAN, None])
def test_hypothetical_can_be_left_out(recorded: Source | None) -> None:
    result = autopsy([BUY, SELL], recorded, hypothetical=False)
    assert result.hypothetical_sale.model_dump() == {"state": "not_requested"}


def test_the_callers_decimal_context_changes_nothing() -> None:
    fills = [
        fill("a", "buy", 3, "12345678901.123456", "10:00"),
        fill("b", "sell", 3, "12345678901.123457", "11:00"),
    ]
    with localcontext(prec=3, rounding=ROUND_DOWN):
        result = autopsy(fills, plan("12345678901.123455", "09:59"))
    assert amounts(result) == ("0.000003", "0.000003", "0.00", "-0.000003")


def test_a_float_price_is_refused() -> None:
    row = {"fill_id": "f", "order_id": "o", "side": "buy", "quantity": 1, "executed_at": NOON}
    with pytest.raises(ValidationError):
        Fill.model_validate(row | {"price": 1500.0})


@pytest.mark.parametrize(
    ("value", "places", "text"),
    [
        ("0.0000005", 2, "0.000001"),
        ("0.00000049", 2, "0.00"),
        ("-0.0000001", 2, "0.00"),
        ("1.5", 2, "1.50"),
        ("60", 0, "60"),
        ("99999999999999.999999", 2, "99999999999999.999999"),
    ],
)
def test_shown_amounts(value: str, places: int, text: str) -> None:
    assert shown(Decimal(value), places) == text


def test_an_amount_beyond_the_contract_is_never_shown() -> None:
    with pytest.raises(OverflowError):
        shown(Decimal("100000000000000"))


SERIES = [
    bar("s1", "200.00", "10:15"),
    bar("s2", "210.00", "11:42"),
    bar("i1", "300.00", "10:15", instrument="idx"),
    bar("i2", "299.00", "11:42", instrument="idx"),
]


def test_benchmark_returns() -> None:
    result = compare_benchmark("sim_abc", "idx", SERIES, as_of=NOON)
    # 210 / 200 - 1 = 5%. 299 / 300 - 1 = -0.33333...%
    assert result == Benchmark(
        instrument_id="idx",
        stock_return_pct="5.00",
        benchmark_return_pct="-0.333333",
        evidence=("s1", "s2", "i1", "i2"),
    )
    with_benchmark = reconstruct("Q-001", [BUY, SELL], PLAN, as_of=NOON, benchmark=result)
    assert isinstance(with_benchmark, Autopsy) and with_benchmark.benchmark == result


@pytest.mark.parametrize(
    ("bars", "message"),
    [
        (SERIES[:2], "without bars for both"),
        (SERIES[:3], "same times"),
        ([SERIES[0], SERIES[2]], "same times"),
        ([*SERIES[:3], bar("i2", "299.00", "11:43", instrument="idx")], "same times"),
        ([*SERIES[:3], bar("i2", "299.00", "11:42", instrument="idx", basis="raw")], "adjustment"),
        ([*SERIES[:3], bar("i2", "299.00", "11:42", instrument="idx", interval="1m")], "interval"),
        ([*SERIES, bar("i3", "298.00", "11:42", instrument="idx")], "Two bars"),
        ([*SERIES[:3], bar("i2", "9", "11:42", instrument="idx", available="12:01")], "same times"),
    ],
)
def test_unusable_benchmark_is_unavailable_and_gross_survives(
    bars: list[Source], message: str
) -> None:
    result = compare_benchmark("sim_abc", "idx", bars, as_of=NOON)
    assert isinstance(result, Unavailable) and message in result.reason
    whole = reconstruct("Q-001", [BUY, SELL], PLAN, as_of=NOON, benchmark=result)
    assert isinstance(whole, Autopsy) and whole.gross_pnl == "-4500.00"
