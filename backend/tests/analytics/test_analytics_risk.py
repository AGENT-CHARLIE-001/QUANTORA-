"""F05. Expected values are worked out by hand from Feature Specifications section 3 and LLD 5."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.contracts.investigations import GuardInput, Report
from app.contracts.results import Guard, RiskAmount, RiskCount, Unavailable
from app.modules.analytics.amounts import RecordError
from app.modules.rules.risk import RiskSnapshot, evaluate_risk
from tests.analytics.records import NOON, rule

FRESH: dict[str, Any] = {
    "evidence": ("ACCOUNT",),
    "cash": "100000.00",
    "equity": "100000.00",
    "exposure": "0.00",
    "realised_today": "0.00",
    "open_risk": "0.00",
    "entries": 0,
    "active_position": "none",
}


def run(
    entry: str = "200.00",
    stop: str = "190.00",
    quantity: int = 100,
    *,
    limits: dict[str, Any] | None = None,
    ruled: bool = True,
    **account: Any,
) -> Guard:
    proposal = GuardInput(entry=entry, stop=stop, quantity=quantity, segment="intraday")
    snapshot = RiskSnapshot.model_validate(FRESH | account)
    rules = [rule(**(limits or {}))] if ruled else []
    return evaluate_risk(proposal, ("QUOTE",), snapshot, rules, as_of=NOON)


def row(result: Guard, name: str) -> tuple[object, object, str]:
    (check,) = [c for c in result.checks if c.rule == name]
    assert isinstance(check, RiskAmount | RiskCount)
    return check.actual, check.threshold, check.state


def states(result: Guard, state: str) -> set[str]:
    return {check.rule for check in result.checks if check.state == state}


def test_fresh_account_at_the_exact_risk_limit() -> None:
    result = run()
    assert (result.status, result.rule_version, result.limit_excess) == ("compliant", 1, "0.00")
    assert row(result, "stop_below_entry") == ("190.00", "200.00", "pass")
    assert row(result, "planned_risk") == ("1000.00", "1000.00", "pass")
    assert row(result, "projected_daily_loss") == ("1000.00", "3000.00", "pass")
    assert row(result, "daily_entries") == (1, 5, "pass")
    assert row(result, "exposure_pct") == ("20.00", "25.00", "pass")
    assert row(result, "cash_required") == ("20000.00", "100000.00", "pass")


def test_large_proposal_reports_every_breach() -> None:
    result = run("1500.00", "1485.00", 200)
    assert (result.status, result.limit_excess) == ("violation", "2000.00")
    assert row(result, "planned_risk")[0] == "3000.00"
    assert row(result, "projected_daily_loss") == ("3000.00", "3000.00", "pass")
    assert row(result, "exposure_pct")[0] == "300.00"
    assert states(result, "violation") == {"planned_risk", "exposure_pct", "cash_required"}


def test_risk_just_above_the_limit() -> None:
    result = run(stop="189.99")
    assert row(result, "planned_risk") == ("1001.00", "1000.00", "violation")
    assert (result.limit_excess, states(result, "violation")) == ("1.00", {"planned_risk"})


@pytest.mark.parametrize("stop", ["200.00", "200.01", "0", "-5.00"])
def test_invalid_stop_leaves_dependent_amounts_unknown(stop: str) -> None:
    result = run(stop=stop)
    assert result.status == "violation" and isinstance(result.limit_excess, Unavailable)
    assert states(result, "violation") == {"stop_below_entry"}
    assert states(result, "unknown") == {"planned_risk", "projected_daily_loss"}
    assert states(result, "pass") == {"daily_entries", "exposure_pct", "cash_required"}


@pytest.mark.parametrize(
    ("realised", "open_risk", "projected", "state"),
    [
        ("500.00", "0.00", "1000.00", "pass"),  # a profit never offsets risk
        ("-2000.00", "0.00", "3000.00", "pass"),
        ("-2000.01", "0.00", "3000.01", "violation"),
        ("-1000.00", "1000.00", "3000.00", "pass"),
        ("500.00", "2000.01", "3000.01", "violation"),
    ],
)
def test_projected_daily_loss(realised: str, open_risk: str, projected: str, state: str) -> None:
    result = run(realised_today=realised, open_risk=open_risk)
    assert row(result, "projected_daily_loss") == (projected, "3000.00", state)


@pytest.mark.parametrize(("before", "state"), [(3, "pass"), (4, "pass"), (5, "violation")])
def test_daily_entries_include_the_proposal(before: int, state: str) -> None:
    assert row(run(entries=before), "daily_entries") == (before + 1, 5, state)


@pytest.mark.parametrize(
    ("held", "equity", "shown", "state"),
    [
        ("5000.00", "100000.00", "25.00", "pass"),
        ("5000.01", "100000.00", "25.00001", "violation"),
        ("6000.00", "100000.00", "26.00", "violation"),
        # 25000.000001 / 100000 = 25.000000001%, shown rounded but decided exactly.
        ("5000.000001", "100000.00", "25.00", "violation"),
    ],
)
def test_exposure_limit(held: str, equity: str, shown: str, state: str) -> None:
    assert row(run(exposure=held, equity=equity), "exposure_pct") == (shown, "25.00", state)


@pytest.mark.parametrize(("cash", "state"), [("20000.00", "pass"), ("19999.99", "violation")])
def test_cash_may_be_used_up_but_not_exceeded(cash: str, state: str) -> None:
    assert row(run(cash=cash), "cash_required") == ("20000.00", cash, state)


@pytest.mark.parametrize(
    ("missing", "unknown"),
    [
        ("cash", "cash_required"),
        ("equity", "exposure_pct"),
        ("exposure", "exposure_pct"),
        ("realised_today", "projected_daily_loss"),
        ("open_risk", "projected_daily_loss"),
        ("entries", "daily_entries"),
    ],
)
def test_missing_data_is_incomplete_and_never_zero(missing: str, unknown: str) -> None:
    account: dict[str, Any] = {missing: None}
    result = run(**account)
    assert (result.status, states(result, "unknown")) == ("incomplete", {unknown})
    assert run(stop="189.99", **account).status == "violation"


@pytest.mark.parametrize("equity", ["0.00", "-1.00"])
def test_exposure_needs_positive_equity(equity: str) -> None:
    assert row(run(equity=equity), "exposure_pct") == (None, "25.00", "unknown")


def test_without_an_effective_rule_nothing_is_compliant() -> None:
    result = run(ruled=False)
    assert (result.status, result.rule_version) == ("incomplete", None)
    assert states(result, "pass") == {"stop_below_entry", "cash_required"}
    assert isinstance(result.limit_excess, Unavailable)
    future = evaluate_risk(
        GuardInput(entry="200.00", stop="190.00", quantity=1, segment="intraday"),
        ("QUOTE",),
        RiskSnapshot.model_validate(FRESH),
        [rule(time="12:00:01")],
        as_of=NOON,
    )
    assert future.rule_version is None


@pytest.mark.parametrize(
    ("held", "name"), [("open", "existing_position"), ("unresolved", "unresolved_position")]
)
def test_an_active_position_blocks_a_second_entry(held: str, name: str) -> None:
    result = run(active_position=held)
    assert (result.status, states(result, "violation")) == ("violation", {name})


def test_no_position_differs_from_an_unread_one() -> None:
    result = run(active_position="none")
    assert result.status == "compliant" and len(result.checks) == 6
    with pytest.raises(RecordError, match="position held in this instrument could not be read"):
        run(active_position=None)


def test_the_position_may_not_be_left_out() -> None:
    snapshot = {key: value for key, value in FRESH.items() if key != "active_position"}
    with pytest.raises(ValidationError, match="active_position"):
        RiskSnapshot.model_validate(snapshot)


def test_two_contents_of_one_rule_version_are_refused() -> None:
    proposal = GuardInput(entry="200.00", stop="190.00", quantity=1, segment="intraday")
    snapshot = RiskSnapshot.model_validate(FRESH)
    rules = [rule(), rule(max_risk="5000.00")]
    for order in (rules, rules[::-1]):
        with pytest.raises(RecordError, match="Rule version 1 is recorded twice"):
            evaluate_risk(proposal, ("QUOTE",), snapshot, order, as_of=NOON)


def test_an_amount_that_does_not_fit_is_unknown_not_rounded() -> None:
    result = run(exposure="99999999999999.00")
    assert row(result, "exposure_pct")[2] == "violation"  # 1e11 percent still fits
    tiny = run(exposure="99999999999999.00", equity="0.01")
    assert row(tiny, "exposure_pct") == (None, "25.00", "unknown")
    loss = run(realised_today="-99999999999999.00", open_risk="99999999999999.00")
    assert row(loss, "projected_daily_loss") == (None, "3000.00", "unknown")


@pytest.mark.parametrize("name", ["cash", "open_risk"])
def test_float_amounts_are_refused(name: str) -> None:
    account: dict[str, Any] = {name: 100000.0}
    with pytest.raises(ValidationError):
        run(**account)


def test_result_fits_the_full_report_contract() -> None:
    sources = [
        {"id": key, "ref": f"fixture/{key}", "at": "2026-12-15T09:15:00+05:30"}
        for key in ("QUOTE", "ACCOUNT", "R1")
    ]
    report = {
        "investigation_id": "inv",
        "thread_id": "th",
        "trace_id": "tr",
        "revision": 1,
        "status": "completed",
        "mode": "offline_replay",
        "as_of": NOON,
        "workflows": ["F05"],
        "findings": [
            {"kind": "limit_excess", "inr": "2000.00", "evidence": ["QUOTE", "R1"]},
        ],
        "sources": sources,
        "limitations": [],
        "workflow_results": {"F05": run("1500.00", "1485.00", 200).model_dump(mode="json")},
    }
    Report.model_validate_json(json.dumps(report))
