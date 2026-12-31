"""F02. Expected values are worked out by hand from Feature Specifications section 3 and LLD 5."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.contracts.investigations import Report, Source
from app.contracts.results import (
    MovingAverageRule,
    RiskRule,
    Strategy,
    TimeRule,
    TradeAssessment,
    Unassessed,
    Unavailable,
)
from app.modules.analytics.autopsy import reconstruct
from app.modules.analytics.strategy import StrategyTrade, evaluate_strategy
from app.modules.rules.versions import CitedRule, effective_rule
from tests.analytics.records import NOON, at, bar, closes, fill, plan, rule

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples"
SMA = rule(require_above_sma20=True)


def record(
    key: str = "T1",
    *,
    fills: list[Source] | None = None,
    price: str = "200.00",
    quantity: int = 100,
    time: str = "10:15",
    recorded: Source | None = None,
    bars: list[Source] | None = None,
) -> StrategyTrade:
    bought = fill("b", "buy", quantity, price, time)
    return StrategyTrade(
        trade_id=key,
        instrument_id="sim_abc",
        fills=tuple(fills or [bought, fill("s", "sell", quantity, price, "11:30")]),
        plan=recorded,
        bars=tuple(bars or ()),
    )


def run(*trades: StrategyTrade, rules: tuple[CitedRule, ...] = (rule(),)) -> Strategy:
    return evaluate_strategy(trades, rules, as_of=NOON)


def assess(trade: StrategyTrade, *rules: CitedRule) -> TradeAssessment:
    (result,) = run(trade, rules=rules or (rule(),)).assessments
    return result


def pick[R](result: TradeAssessment, kind: type[R]) -> R:
    (found,) = [item for item in result.rules if isinstance(item, kind)]
    return found


@pytest.mark.parametrize(
    ("time", "observed", "state"),
    [
        ("09:29", "09:29", "violation"),
        ("09:29:59", "09:29", "violation"),
        ("09:30", "09:30", "pass"),
        ("09:31", "09:31", "pass"),
    ],
)
def test_earliest_time_is_inclusive(time: str, observed: str, state: str) -> None:
    result = assess(record(time=time, recorded=plan("199.00", "09:20")))
    checked = pick(result, TimeRule)
    assert (checked.observed, checked.threshold, checked.state) == (observed, "09:30", state)
    assert (checked.evidence, checked.reason) == (("S-b", "R1"), None)
    assert result.state == state


@pytest.mark.parametrize(
    ("stop", "risk", "excess", "state"),
    [
        ("190.00", "1000.00", "0.00", "pass"),
        ("189.99", "1001.00", "1.00", "violation"),
        ("190.01", "999.00", "0.00", "pass"),
    ],
)
def test_risk_limit_is_inclusive(stop: str, risk: str, excess: str, state: str) -> None:
    checked = pick(assess(record(recorded=plan(stop, "10:10"))), RiskRule)
    assert (checked.observed, checked.limit_excess, checked.state) == (risk, excess, state)
    assert checked.evidence == ("S-b", "PLAN")


def test_a_later_rule_edit_changes_nothing() -> None:
    trade = record(price="1500.00", recorded=plan("1480.00", "10:10"))
    edited = rule(2, "2026-12-15T10:15:01", max_risk="5000.00", earliest_entry_ist="11:00")
    result = assess(trade, rule())
    assert pick(result, RiskRule).limit_excess == "1000.00"
    assert assess(trade, rule(), edited) == result


def test_version_without_a_plan_is_the_one_effective_at_entry() -> None:
    versions = (rule(), rule(2, "10:15", max_risk="700.00"), rule(3, "10:15:01"))
    checked = pick(assess(record(), *versions), RiskRule)
    assert (checked.rule_version, checked.threshold, checked.state) == (2, "700.00", "unknown")
    assert (checked.reason, checked.evidence) == ("No recorded stop at entry.", ("S-b", "R2"))
    start = datetime.fromisoformat("2026-11-16T09:15:00+05:30")
    assert effective_rule(versions, start) == versions[0]
    assert effective_rule(versions, start - timedelta(microseconds=1)) is None


def test_a_rule_published_later_than_entry_is_not_known() -> None:
    late = rule(2, "10:00")
    source = late.source.model_copy(update={"available_at": "2026-12-15T10:16:00+05:30"})
    result = assess(record(), rule(), late.model_copy(update={"source": source}))
    assert pick(result, RiskRule).rule_version == 1


@pytest.mark.parametrize("stop", [None, "200.00", "201.00"])
def test_an_unusable_stop_leaves_risk_unknown(stop: str | None) -> None:
    result = assess(record(recorded=plan(stop, "10:10")))
    checked = pick(result, RiskRule)
    assert (checked.state, checked.observed, result.state) == ("unknown", None, "unknown")
    assert isinstance(checked.limit_excess, Unavailable)
    assert (stop or "No recorded stop") in (checked.reason or "")
    assert pick(result, TimeRule).state == "pass"


@pytest.mark.parametrize(
    ("effective", "published", "assessed"),
    [
        ("10:15", "10:15", True),
        ("10:15:01", "09:16", False),  # announced before entry, in force after it
        ("2026-12-16T09:15", "09:16", False),
        ("09:16", "10:15:01", False),  # in force before entry, but not known yet
    ],
)
def test_a_plan_cannot_apply_a_rule_from_the_future(
    effective: str, published: str, assessed: bool
) -> None:
    named = rule(2, effective)
    named = named.model_copy(
        update={"source": named.source.model_copy(update={"at": at(published)})}
    )
    result = run(record(recorded=plan("190.00", "10:15", version=2)), rules=(rule(), named))
    if assessed:
        assert pick(result.assessments[0], RiskRule).rule_version == 2
    else:
        (failed,) = result.unassessed
        assert failed.outcome == "lookup_failed" and "Rule version 2" in failed.reason
    # Without a plan the same version is simply not the one in force.
    checked = pick(assess(record(), rule(), named), RiskRule)
    assert checked.rule_version == (2 if assessed else 1)


@pytest.mark.parametrize("recorded", [None, plan("190.00", "10:10")])
def test_two_contents_of_one_rule_version_fail_the_lookup(recorded: Source | None) -> None:
    rules = (rule(), rule(earliest_entry_ist="11:00"))
    for order in (rules, rules[::-1]):
        (failed,) = run(record(recorded=recorded), rules=order).unassessed
        assert failed.outcome == "lookup_failed" and "recorded twice" in failed.reason
    assert assess(record(recorded=recorded), rule(), rule()) == assess(record(recorded=recorded))


def test_the_version_at_the_first_purchase_judges_later_ones() -> None:
    fills = [
        fill("b1", "buy", 1, "200.00", "2026-12-14T10:00"),
        fill("b2", "buy", 1, "200.00", "10:15"),
        fill("s", "sell", 2, "200.00", "11:00"),
    ]
    result = assess(record(fills=fills), rule(), rule(2, "2026-12-14T10:00:01"))
    assert {item.rule_version for item in result.rules} == {1}


def test_a_plan_cannot_apply_a_rule_effective_between_two_purchases() -> None:
    fills = [
        fill("b1", "buy", 1, "200.00", "10:00"),
        fill("b2", "buy", 1, "200.00", "10:15"),
        fill("s", "sell", 2, "200.00", "11:00"),
    ]
    trade = record(fills=fills, recorded=plan("190.00", "09:50", version=2))
    assert pick(assess(trade, rule(), rule(2, "10:00")), RiskRule).rule_version == 2
    (failed,) = run(trade, rules=(rule(), rule(2, "10:00:01"))).unassessed
    assert failed.outcome == "lookup_failed" and "not in force and known at entry" in failed.reason


def test_a_missing_rule_version_is_not_called_out_of_force() -> None:
    (failed,) = run(record(recorded=plan("190.00", "10:10", version=7))).unassessed
    assert failed.outcome == "lookup_failed"
    assert failed.reason == "Rule version 7 of the plan could not be read."


def test_the_entry_time_is_read_in_india() -> None:
    # 04:00 UTC is 09:30 in India.
    utc = "2026-12-15T04:00:00Z"
    bought = fill("b", "buy", 100, "200.00", "09:30")
    assert bought.details
    details = bought.details.model_copy(update={"executed_at": utc})
    bought = bought.model_copy(update={"details": details, "at": utc, "available_at": utc})
    result = assess(record(fills=[bought, fill("s", "sell", 100, "200.00", "11:00")]))
    checked = pick(result, TimeRule)
    assert (checked.observed, checked.state) == ("09:30", "pass")


def test_fills_after_as_of_do_not_exist_yet() -> None:
    now = [fill("b", "buy", 2, "200.00", "10:15"), fill("s", "sell", 2, "200.00", "11:00")]
    later = [fill("b9", "buy", 48, "200.00", "12:01"), fill("s9", "sell", 48, "200.00", "12:02")]
    recorded = plan("190.00", "10:10")
    result = assess(record(fills=now + later, recorded=recorded))
    assert pick(result, RiskRule).observed == "20.00"
    assert result == assess(record(fills=now, recorded=recorded))


@pytest.mark.parametrize(("available", "assessed"), [("10:15", True), ("10:15:00.001", False)])
def test_an_entry_fill_must_be_available_at_the_decision(available: str, assessed: bool) -> None:
    sold = fill("s", "sell", 100, "200.00", "11:30", available="11:45")
    late = record("L", fills=[fill("b", "buy", 100, "200.00", "10:15", available=available), sold])
    result = run(late, record("OK"))
    assert len(result.assessments) == (2 if assessed else 1)
    if not assessed:
        (failed,) = result.unassessed
        assert (failed.trade_id, failed.outcome) == ("L", "lookup_failed")
        assert "after the entry decision" in failed.reason


def test_only_the_last_purchase_dates_the_decision() -> None:
    fills = [
        fill("b1", "buy", 1, "200.00", "10:00", available="10:15"),
        fill("b2", "buy", 1, "200.00", "10:15"),
        fill("s", "sell", 2, "200.00", "11:00"),
    ]
    assert assess(record(fills=fills)).decision_at == at("10:15")
    fills[0] = fill("b1", "buy", 1, "200.00", "10:00", available="10:15:00.001")
    assert run(record(fills=fills)).unassessed[0].outcome == "lookup_failed"
    # The first purchase is in time here and the second is not.
    fills[:2] = [
        fill("b1", "buy", 1, "200.00", "10:00"),
        fill("b2", "buy", 1, "200.00", "10:15", available="10:15:00.001"),
    ]
    assert run(record(fills=fills)).unassessed[0].outcome == "lookup_failed"


def test_the_earliest_available_copy_of_a_fill_is_cited() -> None:
    sold = fill("s", "sell", 100, "200.00", "11:30")
    early = fill("b", "buy", 100, "200.00", "10:15")
    late = fill("b", "buy", 100, "200.00", "10:15", available="10:20", cite="LATE")
    for fills in ([early, late, sold], [late, early, sold]):
        assert pick(assess(record(fills=fills)), TimeRule).evidence == ("S-b", "R1")


def test_the_order_of_equal_copies_never_decides_the_citation() -> None:
    sold = fill("s", "sell", 100, "200.00", "11:30")
    copies = [fill("b", "buy", 100, "200.00", "10:15", cite=cite) for cite in ("C1", "C2")]
    named = [
        rule().model_copy(update={"source": rule().source.model_copy(update={"id": cite})})
        for cite in ("V1", "V2")
    ]
    for fills in (copies, copies[::-1]):
        for rules in (named, named[::-1]):
            checked = pick(assess(record(fills=[*fills, sold]), *rules), TimeRule)
            assert checked.evidence == ("C1", "V1")


def test_an_open_trade_is_not_assessed() -> None:
    bought = fill("b", "buy", 2, "200.00", "10:15")
    for sale in (fill("s", "sell", 1, "200.00", "11:00"), fill("s", "sell", 2, "200.00", "12:01")):
        (failed,) = run(record(fills=[bought, sale])).unassessed
        assert failed.outcome == "lookup_failed" and "not closed" in failed.reason


def test_the_plan_of_another_trade_fails_only_that_trade() -> None:
    foreign = plan("190.00", "10:10")
    assert foreign.details
    details = foreign.details.model_copy(update={"trade_id": "X"})
    foreign = foreign.model_copy(update={"details": details})
    result = run(record("A", recorded=foreign), record("B"))
    assert [item.trade_id for item in result.assessments] == ["B"]
    (failed,) = result.unassessed
    assert (failed.trade_id, failed.outcome) == ("A", "lookup_failed")
    assert "another trade" in failed.reason


def test_a_repeated_trade_is_refused() -> None:
    with pytest.raises(ValueError, match="exactly one outcome"):
        run(record(), record())


TWENTY = ["200.00"] * 20


@pytest.mark.parametrize(
    ("price", "state"), [("200.00", "violation"), ("199.99", "violation"), ("200.01", "pass")]
)
def test_entry_must_be_strictly_above_the_average(price: str, state: str) -> None:
    trade = record(price=price, recorded=plan("199.00", "10:10"), bars=closes(TWENTY))
    checked = pick(assess(trade, SMA), MovingAverageRule)
    assert (checked.observed, checked.threshold, checked.state) == (price, "200.00", state)
    assert checked.evidence == ("S-b", "R1", *(f"B{n}" for n in range(20)))


def test_only_the_latest_twenty_closes_count() -> None:
    # The first close would raise the average to 280 if it counted. Order of input is irrelevant.
    bars = closes(["1800.00", *["201.00"] * 10, *["199.00"] * 10])[::-1]
    checked = pick(assess(record(bars=bars), SMA), MovingAverageRule)
    assert (checked.threshold, checked.state) == ("200.00", "violation")
    assert "B0" not in checked.evidence


def test_average_is_decided_exactly_and_shown_to_six_places() -> None:
    # Sum 4000.000008 / 20 = 200.0000004, shown 200.000000. An entry of 200 is below it.
    above = closes([*["200.00"] * 19, "200.000008"])
    checked = pick(assess(record(bars=above), SMA), MovingAverageRule)
    assert (checked.threshold, checked.state) == ("200.00", "violation")
    assert checked.reason == "The unrounded average is above the entry."
    # Sum 3999.999992 / 20 = 199.9999996, also shown 200. The entry is above it.
    below = closes([*["200.00"] * 19, "199.999992"])
    checked = pick(assess(record(bars=below), SMA), MovingAverageRule)
    assert (checked.threshold, checked.state) == ("200.00", "pass")
    assert checked.reason == "The unrounded average is below the entry."
    # Sum 4000.00001 / 20 = 200.0000005 rounds half-up and needs no remark.
    half = closes([*["200.00"] * 19, "200.00001"])
    checked = pick(assess(record(bars=half), SMA), MovingAverageRule)
    assert (checked.threshold, checked.reason) == ("200.000001", None)


@pytest.mark.parametrize(
    ("closed", "available", "counts"),
    [
        ("10:15", "10:15", True),
        ("10:15", "10:15:01", False),
        ("10:15:01", "10:15:01", False),
        ("10:14", "10:15", True),
    ],
)
def test_twentieth_bar_must_be_closed_and_available_at_entry(
    closed: str, available: str, counts: bool
) -> None:
    bars = [*closes(TWENTY[:19]), bar("last", "200.00", closed, available=available)]
    result = assess(record(price="201.00", recorded=plan("200.00", "10:10"), bars=bars), SMA)
    checked = pick(result, MovingAverageRule)
    if counts:
        assert checked.state == result.state == "pass" and "last" in checked.evidence
    else:
        assert checked.state == result.state == "unknown" and checked.threshold is None
        assert "Only 19 of 20" in (checked.reason or "") and "last" not in checked.evidence


@pytest.mark.parametrize(
    "extra",
    [
        bar("x", "200.00", "2026-12-01T15:30", basis="raw"),
        bar("x", "200.00", "2026-12-01T15:30", interval="1m"),
        bar("x", "200.00", "2026-11-10T15:30"),
    ],
)
def test_mixed_or_repeated_bars_leave_the_average_unknown(extra: Source) -> None:
    trade = record(bars=[*closes(TWENTY), extra])
    assert pick(assess(trade, SMA), MovingAverageRule).state == "unknown"


def test_bars_of_another_instrument_do_not_count() -> None:
    bars = [*closes(TWENTY[:19]), bar("x", "1.00", "2026-12-01T15:30", instrument="other")]
    assert pick(assess(record(bars=bars), SMA), MovingAverageRule).state == "unknown"


def test_violation_outranks_unknown_and_inactive_rules_are_absent() -> None:
    risky = record(recorded=plan("189.00", "10:10"), bars=closes(TWENTY[:19]))
    result = assess(risky, SMA)
    assert pick(result, RiskRule).limit_excess == "100.00"
    assert (pick(result, MovingAverageRule).state, result.state) == ("unknown", "violation")
    assert not [r for r in assess(risky).rules if isinstance(r, MovingAverageRule)]


def test_purchases_on_two_dates() -> None:
    fills = [
        fill("b1", "buy", 40, "200.00", "2026-12-14T09:20"),
        fill("b2", "buy", 60, "210.00", "10:15"),
        fill("s", "sell", 100, "210.00", "11:00"),
    ]
    bars = [*closes(TWENTY), bar("later", "900.00", "2026-12-14T15:30")]
    result = assess(
        record(fills=fills, recorded=plan("196.00", "2026-12-14T09:00"), bars=bars), SMA
    )
    assert result.decision_at == "2026-12-15T10:15:00+05:30"
    risk, time, average = (pick(result, k) for k in (RiskRule, TimeRule, MovingAverageRule))
    # 40 x 200 + 60 x 210 = 20600, less 100 x 196 = 1000.
    assert isinstance(risk, RiskRule) and isinstance(average, MovingAverageRule)
    assert (risk.observed, risk.state) == ("1000.00", "pass")
    assert risk.evidence == ("S-b1", "S-b2", "PLAN")
    assert isinstance(time, TimeRule)
    assert (time.observed, time.state) == ("09:20", "violation")
    assert (average.observed, average.threshold) == ("200.00", "200.00")
    assert "later" not in average.evidence
    for checked in (time, average):
        assert "Later purchases exist" in (checked.reason or "")


@pytest.mark.parametrize(("time", "version"), [("2026-12-14T09:20", 1), ("2026-12-14T09:20:01", 2)])
def test_a_plan_recorded_after_the_first_purchase_is_no_plan(time: str, version: int) -> None:
    fills = [
        fill("b1", "buy", 40, "200.00", "2026-12-14T09:20"),
        fill("b2", "buy", 60, "210.00", "10:15"),
        fill("s", "sell", 100, "210.00", "11:00"),
    ]
    versions = (rule(), rule(2, "2026-12-01T09:15"))
    checked = pick(assess(record(fills=fills, recorded=plan("196.00", time)), *versions), RiskRule)
    assert checked.rule_version == version
    if version == 1:
        assert checked.observed == "1000.00"
    else:
        assert checked.state == "unknown" and "after the first purchase" in (checked.reason or "")
        assert checked.evidence == ("S-b1", "S-b2", "R2")


def test_eight_passes_one_violation_and_one_unknown() -> None:
    good = [record(f"P{n}", recorded=plan("190.00", "10:10")) for n in range(8)]
    bad = record("V", recorded=plan("180.00", "10:10"))
    result = run(*good, bad, record("U"))
    assert (result.compliance.model_dump(), result.coverage.model_dump()) == (
        {"numerator": 8, "denominator": 9},
        {"numerator": 9, "denominator": 10},
    )


def test_unassessed_trades_stay_in_coverage() -> None:
    timeout = Unassessed(trade_id="L", outcome="lookup_failed", reason="The lookup timed out.")
    conflict = record(
        "C", fills=[fill("b", "buy", 1, "2", "10:00"), fill("b", "buy", 1, "3", "10:00")]
    )
    unread = record("N", recorded=plan("190.00", "10:10", version=9))
    differs = record("D", recorded=plan("190.00", "10:10", limit="999.00"))
    early = record("E", time="09:14")
    only = rule(time="09:15")
    result = evaluate_strategy(
        [record("A", recorded=plan("190.00", "10:10")), conflict, unread, differs, early],
        [only],
        as_of=NOON,
        lookup_failures=[timeout],
    )
    assert {item.trade_id: item.outcome for item in result.unassessed} == {
        "L": "lookup_failed",
        "C": "lookup_failed",
        "N": "lookup_failed",
        "D": "lookup_failed",
        "E": "no_applicable_rule",
    }
    assert result.coverage.model_dump() == {"numerator": 1, "denominator": 6}
    assert result.compliance.model_dump() == {"numerator": 1, "denominator": 1}
    assert result.incomplete()


def test_empty_denominators_are_unavailable() -> None:
    assert isinstance(run().coverage, Unavailable)
    unknown = run(record())
    assert unknown.coverage.model_dump() == {"numerator": 0, "denominator": 1}
    assert isinstance(unknown.compliance, Unavailable)


def test_q001_fits_the_full_report_contract() -> None:
    """The report contract checks both sections, their times and citations against each other."""
    report = json.loads((EXAMPLES / "q-001-completed.json").read_text(encoding="utf-8"))
    version = rule(time="2026-11-16T09:15")
    report["sources"].append(version.source.model_dump())
    sources = {s["id"]: Source.model_validate_json(json.dumps(s)) for s in report["sources"]}
    fills = (sources["E1"], sources["E2"])
    trade = StrategyTrade(
        trade_id="Q-001", instrument_id="sim_abc", fills=fills, plan=sources["E3"]
    )
    strategy = evaluate_strategy([trade], [version], as_of=NOON)
    (assessment,) = strategy.assessments
    assert (assessment.state, assessment.decision_at) == ("violation", "2026-12-15T10:15:00+05:30")
    example = report["workflow_results"]["F02"]["assessments"][0]["rules"][0]
    assert pick(assessment, RiskRule).model_dump() == example | {"evidence": ("E1", "E3")}
    report["workflow_results"] = {
        "F01": reconstruct("Q-001", fills, sources["E3"], as_of=NOON).model_dump(mode="json"),
        "F02": strategy.model_dump(mode="json"),
    }
    Report.model_validate_json(json.dumps(report))
