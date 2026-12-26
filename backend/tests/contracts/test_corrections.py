"""P1-02-C03: single-field rules, null versus absent, bounds, frequency and mixed selections."""

import copy
import json
from typing import Any

import pytest
from pydantic import BaseModel

from app.contracts import common as c
from app.contracts import investigations as jobs
from app.contracts import paper as p
from app.contracts import portfolio as a
from app.contracts import results as r
from tests.contracts.test_wire import (
    BLOCKS,
    BUY,
    F05,
    NOW,
    ROOT,
    bar_source,
    example,
    reject,
    single_result,
)

MISSING = {"state": "unavailable", "reason": "Not available."}
OTHER_AT = "2026-12-14T10:15:00+05:30"


def accept(model: type[BaseModel], data: object) -> None:
    assert model.model_validate_json(json.dumps(data))


# Amounts and percentages


@pytest.mark.parametrize("value", ["0.000001", "00.5", "99999999999999.999999", "1", "0190.00"])
def test_positive_amounts_keep_their_text(value: str) -> None:
    assert p.Quote(id="q", price=value, source="s", at=NOW).price == value


@pytest.mark.parametrize(
    "value", ["0", "0.000000", "-1", "-0", "1\n", "1e3", "+1", ".5", "1.", "1.0000001", "1" * 15]
)
def test_non_positive_or_malformed_prices(value: str) -> None:
    reject(p.Quote, dict(id="q", price=value, source="s", at=NOW))


def test_percentage_bounds() -> None:
    config = json.loads(BLOCKS[2])["config"]
    for value in ("0.000001", "25.00", "99.999999", "100", "100.000000", "025"):
        accept(a.RuleConfig, dict(config, max_exposure_pct=value))
    for value in ("0", "0.00", "100.000001", "101", "1000", "-1", "10.0000001"):
        reject(a.RuleConfig, dict(config, max_exposure_pct=value))


def test_cash_cannot_be_negative() -> None:
    accept(a.Portfolio, dict(json.loads(BLOCKS[0]), cash="0"))
    reject(a.Portfolio, dict(json.loads(BLOCKS[0]), cash="-0.000001"))


def test_whole_numbers_stay_exact_in_javascript() -> None:
    accept(p.PreviewCommand, dict(BUY, quantity=2**53 - 1))
    reject(p.PreviewCommand, dict(BUY, quantity=2**53))
    accept(r.Group, dict(count=2**53 - 1, median="1"))
    reject(r.Group, dict(count=2**53, median="1"))


# Null versus absent


@pytest.mark.parametrize(
    ("model", "data"),
    [
        (jobs.InvestigationCommand, {"question": "x", "thread_id": None}),
        (jobs.InvestigationCommand, {"question": "x", "inputs": None}),
        (jobs.InvestigationCommand, {"question": "x", "inputs": {}}),
        (jobs.InvestigationCommand, {"question": "x", "inputs": {"F01": None}}),
        (jobs.InvestigationCommand, {"question": "x", "inputs": {"F01": {"benchmark": None}}}),
        (r.WorkflowResults, {}),
        (r.WorkflowResults, {"F01": None}),
        (a.PortfolioQuery, {"as_of": None}),
        (jobs.Source, {"id": "E", "ref": "x", "at": NOW, "available_at": None}),
        (r.FailedSection, {"status": "failed", "reason": None}),
    ],
)
def test_optional_fields_are_omitted_not_null(model: type[BaseModel], data: object) -> None:
    reject(model, data)


def test_error_fields_cannot_be_null() -> None:
    error = json.loads(BLOCKS[9])
    accept(c.Error, error)
    reject(c.Error, dict(error, fields=None))
    reject(c.Error, dict(error, code="VALIDATION_ERROR", fields=None))


def nulls(node: object) -> int:
    if isinstance(node, dict):
        return sum(map(nulls, node.values()))
    if isinstance(node, list):
        return sum(map(nulls, node))
    return node is None


def test_serialization_never_adds_null() -> None:
    for name in ("completed", "missing-stop", "partial"):
        data = example(name)
        dumped = json.loads(jobs.Investigation.model_validate(data).model_dump_json())
        assert nulls(dumped) == nulls(data)
        accept(jobs.Investigation, dumped)


def test_unavailable_values_stay_explicit() -> None:
    position = dict(
        trade_id="t",
        instrument_id="i",
        symbol="ABC",
        segment="delivery",
        state="open",
        open_qty=1,
        average_entry="10",
        mark=None,
        mark_at=None,
        source=None,
        unrealised_gross_pnl=None,
    )
    data = dict(
        json.loads(BLOCKS[0]),
        positions=[position],
        missing_marks=["i"],
        equity=None,
        unrealised_gross_pnl=None,
    )
    assert json.loads(a.Portfolio.model_validate(data).model_dump_json()) == data
    for key in ("equity", "unrealised_gross_pnl"):
        reject(a.Portfolio, {k: v for k, v in data.items() if k != key})


# Bounds


def test_page_and_check_bounds() -> None:
    trade = json.loads(BLOCKS[1])["items"][0]
    accept(a.TradePage, dict(items=[trade] * 100, next_cursor=None))
    reject(a.TradePage, dict(items=[trade] * 101, next_cursor=None))
    # Every entry rule and both position blocks can appear together.
    preview = json.loads(BLOCKS[4])
    blocks = [
        dict(rule=rule, state="violation", actual=True, threshold=False)
        for rule in ("existing_position", "unresolved_position")
    ]
    checks = [*preview["checks"], *blocks]
    assert len(checks) == p.MAX_CHECKS == 8
    accept(
        p.Preview,
        dict(preview, status="violation", preview_id=None, expires_at=None, checks=checks),
    )
    guard = dict(
        status="violation", rule_version=1, checks=[dict(x, evidence=["M"]) for x in checks]
    )
    accept(jobs.Report, single_result("F05", guard))


def test_largest_strategy_report_fits() -> None:
    trades = [f"t{i}" for i in range(100)]
    rules = [
        dict(
            rule="planned_risk",
            state="pass",
            rule_version=1,
            observed="1",
            threshold="1",
            limit_excess="0",
            evidence=["M"],
        ),
        dict(
            rule="earliest_entry_ist",
            state="pass",
            rule_version=1,
            observed="09:30",
            threshold="09:30",
            evidence=["M"],
        ),
        dict(
            rule="above_sma20",
            state="pass",
            rule_version=1,
            observed="2",
            threshold="1",
            evidence=["M"],
        ),
    ]
    whole = dict(numerator=100, denominator=100)
    data = single_result(
        "F02",
        dict(
            assessments=[
                dict(trade_id=t, decision_at=NOW, state="pass", rules=rules) for t in trades
            ],
            compliance=whole,
            coverage=whole,
        ),
    )
    data["findings"] = [
        dict(kind="rule", verdict="pass", observed="ok", evidence=["M"])
        for _ in trades
        for _ in rules
    ]
    accept(jobs.Report, data)


def test_repeated_items_are_rejected() -> None:
    finding = dict(kind="gross_pnl", inr="1", evidence=["E1", "E2"])
    accept(jobs.MonetaryFinding, finding)
    reject(jobs.MonetaryFinding, dict(finding, evidence=["E1", "E1"]))


# Headers and field paths


def test_header_names_are_safe_field_paths() -> None:
    error = dict(json.loads(BLOCKS[9]), code="VALIDATION_ERROR")
    for path in ("Idempotency-Key", "Last-Event-ID"):
        accept(c.Error, dict(error, fields=[dict(path=path, code="invalid_format")]))
    for path in ("Authorization", "X-API-Key", "idempotency-key", "X-Other"):
        reject(c.Error, dict(error, fields=[dict(path=path, code="invalid_format")]))
    headers = {"X-API-Key": "synthetic", "Accept": "text/event-stream"}
    accept(c.StreamHeaders, {**headers, "Last-Event-ID": "9" * 16})
    reject(c.StreamHeaders, {**headers, "Last-Event-ID": "9" * 17})


# F03 daily entry limit


def frequency(entries: int, state: str, **changes: Any) -> dict[str, Any]:
    opened = "2026-12-15T09:15:00+05:30"
    check = dict(
        state=state,
        observed=entries,
        threshold=5,
        rule_version=1,
        rule_effective_at=opened,
        session_opens_at=opened,
        evidence=["M"],
    )
    return dict(session="2026-12-15", entries=entries, evidence=["M"], check={**check, **changes})


@pytest.mark.parametrize(
    ("entries", "state", "wrong"),
    [(4, "pass", "violation"), (5, "pass", "violation"), (6, "violation", "pass")],
)
def test_frequency_limit_is_inclusive(entries: int, state: str, wrong: str) -> None:
    accept(r.Frequency, frequency(entries, state))
    reject(r.Frequency, frequency(entries, wrong))
    reject(r.Frequency, frequency(entries, "unknown", reason="Known values"))


def test_unknown_frequency_keeps_the_count() -> None:
    no_limit: dict[str, Any] = dict(
        threshold=None,
        rule_version=None,
        rule_effective_at=None,
        evidence=[],
        reason="No version found.",
    )
    accept(r.Frequency, frequency(3, "unknown", **no_limit))
    accept(r.Frequency, frequency(3, "unknown", observed=None, reason="Ambiguous entry time."))
    for bad in (
        dict(no_limit, rule_version=1),
        {k: v for k, v in no_limit.items() if k != "reason"},
    ):
        reject(r.Frequency, frequency(3, "unknown", **bad))
    for state in ("pass", "violation"):
        reject(r.Frequency, frequency(3, state, **no_limit))
    reject(r.Frequency, frequency(3, "pass", evidence=[]))
    reject(r.Frequency, frequency(3, "pass", observed=2))
    # No configured limit is not an unknown check. The check is absent.
    plain = {k: v for k, v in frequency(3, "pass").items() if k != "check"}
    accept(r.Frequency, plain)


def test_one_order_in_three_fills_is_one_entry() -> None:
    data = example_file("f03-completed")
    day = data["workflow_results"]["F03"]["frequency"][1]
    assert day["entries"] == 1 and len(day["evidence"]) == 3
    accept(jobs.Report, data)
    day["entries"] = day["check"]["observed"] = 3
    reject(jobs.Report, data)
    # A second order among the fills makes two entries.
    data["sources"][3]["details"]["order_id"] = "o8"
    reject(jobs.Report, data)
    day["entries"] = day["check"]["observed"] = 2
    accept(jobs.Report, data)
    day["check"]["evidence"] = ["foreign"]
    reject(jobs.Report, data)
    # A summary source may support more entries than the fills shown, never fewer.
    day["check"]["evidence"] = ["R1"]
    day["evidence"].append("T1")
    accept(jobs.Report, data)
    day["entries"] = day["check"]["observed"] = 3
    accept(jobs.Report, data)
    day["entries"] = day["check"]["observed"] = 1
    reject(jobs.Report, data)


# Examples


def example_file(name: str) -> dict[str, Any]:
    data = json.loads((ROOT / f"contracts/examples/{name}.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("q-001-partial", "partial"),
        ("q-001-needs-clarification", "needs_clarification"),
        ("q-001-failed", "failed"),
        ("q-001-cancelled", "cancelled"),
        ("f03-completed", "completed"),
        ("f04-completed", "completed"),
        ("f05-violation", "completed"),
    ],
)
def test_lifecycle_examples(name: str, status: str) -> None:
    data = example_file(name)
    assert data["status"] == status
    report = jobs.Investigation.model_validate(data)
    assert json.loads(report.model_dump_json(exclude_unset=True)) == data


def test_partial_example_keeps_verified_q001_amounts() -> None:
    partial, full = example_file("q-001-partial"), example("completed")
    assert partial["workflow_results"]["F01"] == full["workflow_results"]["F01"]
    assert partial["sources"] == full["sources"]
    assert partial["findings"] == [f for f in full["findings"] if f["kind"] != "limit_excess"]


@pytest.mark.parametrize(
    ("name", "code"), [("error-409", "PREVIEW_STALE"), ("error-429", "RATE_LIMITED")]
)
def test_error_examples(name: str, code: str) -> None:
    data = example_file(name)
    assert c.Error.model_validate(data).model_dump(mode="json") == data
    assert data["code"] == code and "fields" not in data


# P102-C02-F1: risk limits, unknown amounts, bars, benchmarks and stops


def risk(observed: str | None, state: str, excess: object, **changes: Any) -> dict[str, Any]:
    return dict(
        rule="planned_risk",
        state=state,
        rule_version=1,
        observed=observed,
        threshold="1000",
        limit_excess=excess,
        evidence=["M"],
        **changes,
    )


@pytest.mark.parametrize(
    ("observed", "state", "excess"),
    [
        ("999.999999", "pass", "0"),
        ("1000", "pass", "0.00"),
        ("1000.00", "pass", "0"),
        ("1000.000001", "violation", "0.000001"),
        ("0", "pass", "0"),
    ],
)
def test_strategy_risk_boundary(observed: str, state: str, excess: str) -> None:
    accept(r.RiskRule, risk(observed, state, excess))
    reject(r.RiskRule, risk(observed, "violation" if state == "pass" else "pass", excess))
    reject(r.RiskRule, risk(observed, state, "0.5"))
    reject(r.RiskRule, risk(observed, state, MISSING))
    reject(r.RiskRule, risk(observed, "unknown", MISSING, reason="x"))


def test_strategy_excess_is_floored_at_zero() -> None:
    accept(r.RiskRule, risk("900", "pass", "0"))
    for excess in ("-100", "100"):
        reject(r.RiskRule, risk("900", "pass", excess))


def test_strategy_unknown_risk_has_no_amounts() -> None:
    accept(r.RiskRule, risk(None, "unknown", MISSING))
    reject(r.RiskRule, risk(None, "unknown", "0"))
    for state in ("pass", "violation"):
        reject(r.RiskRule, risk(None, state, MISSING))
        reject(r.RiskRule, risk(None, state, "0"))


def guard(actual: str | None, state: str, excess: object = None) -> dict[str, Any]:
    checks = [dict(check, evidence=["M"]) for check in json.loads(BLOCKS[4])["checks"]]
    checks[1].update(actual=actual, state=state)
    status = {"pass": "compliant", "unknown": "incomplete"}.get(state, state)
    data = dict(status=status, rule_version=1, checks=checks)
    return data if excess is None else dict(data, limit_excess=excess)


@pytest.mark.parametrize(
    ("actual", "state", "excess"),
    [("900", "pass", "0"), ("1000", "pass", "0.00"), ("1000.5", "violation", "0.5")],
)
def test_proposal_excess_boundary(actual: str, state: str, excess: str) -> None:
    accept(r.Guard, guard(actual, state, excess))
    accept(r.Guard, guard(actual, state))
    for wrong in ("-100", "100", "7", MISSING):
        reject(r.Guard, guard(actual, state, wrong))


def test_proposal_unknown_risk_has_no_excess() -> None:
    accept(r.Guard, guard(None, "unknown", MISSING))
    reject(r.Guard, guard(None, "unknown", "0"))
    reject(r.Guard, dict(guard(None, "unknown", MISSING), status="compliant"))


@pytest.mark.parametrize("changes", [{}, {"open": "99"}, {"close": "111"}])
def test_bars_accept_flat_and_edge_prices(changes: dict[str, str]) -> None:
    flat = dict.fromkeys(("open", "high", "low", "close"), "100")
    details = bar_source("B", "i")["details"]
    accept(jobs.Bar, {**details, **flat})
    accept(jobs.Bar, {**details, **changes})


@pytest.mark.parametrize(
    "changes",
    [{"open": "98.99"}, {"open": "111.01"}, {"close": "98.99"}, {"close": "111.01"}],
)
def test_bars_reject_each_price_outside_the_range(changes: dict[str, str]) -> None:
    reject(jobs.Bar, {**bar_source("B", "i")["details"], **changes})


def benchmark(*bars: dict[str, Any], instrument: str = "sim_index") -> dict[str, Any]:
    data = example("completed")
    data["sources"].extend(bars)
    data["workflow_results"]["F01"]["benchmark"] = dict(
        instrument_id=instrument,
        stock_return_pct="0",
        benchmark_return_pct="0",
        evidence=[bar["id"] for bar in bars],
    )
    return data


def test_benchmark_alignment_controls() -> None:
    later = "2026-12-15T10:05:00+05:30"
    last = "2026-12-15T10:10:00+05:30"
    s1, s2 = bar_source("S1", "sim_abc"), bar_source("S2", "sim_abc", later)
    i1, i2 = bar_source("I1", "sim_index"), bar_source("I2", "sim_index", later)
    accept(jobs.Report, benchmark(s1, s2, i1, i2))
    # The same instant in another offset is still aligned.
    accept(
        jobs.Report, benchmark(s1, s2, i1, bar_source("I2", "sim_index", "2026-12-15T04:35:00Z"))
    )
    reject(jobs.Report, benchmark(s1, i1))
    reject(jobs.Report, benchmark(s1, s2))
    reject(jobs.Report, benchmark(s1, s2, i1))
    reject(jobs.Report, benchmark(s1, s2, i1, bar_source("I2", "sim_index", last)))
    reject(jobs.Report, benchmark(s1, s2, i1, i2, bar_source("I3", "sim_index", later)))
    reject(jobs.Report, benchmark(s1, s2, i1, i2, instrument="sim_other"))
    third = [bar_source("X1", "sim_x"), bar_source("X2", "sim_x", later)]
    reject(jobs.Report, benchmark(s1, s2, i1, i2, *third))


@pytest.mark.parametrize(
    ("stop", "state", "ok"),
    [
        ("199.999999", "pass", True),
        ("199.999999", "unknown", True),
        ("199.999999", "violation", False),
        ("200", "violation", True),
        ("200", "pass", False),
        ("200.000001", "violation", True),
        ("0", "violation", True),
        ("0", "pass", False),
        ("-1", "violation", True),
        ("-1", "unknown", False),
    ],
)
def test_stop_state_matches_its_values(stop: str, state: str, ok: bool) -> None:
    preview = json.loads(BLOCKS[4])
    preview.update(status="incomplete", preview_id=None, expires_at=None)
    preview["checks"][0].update(actual=stop, state=state)
    for check in preview["checks"][1:3]:
        check.update(actual=None, state="unknown")
    if state == "violation":
        preview["status"] = "violation"
    (accept if ok else reject)(p.Preview, preview)


def test_position_block_threshold_is_always_false() -> None:
    block = dict(rule="existing_position", state="violation", actual=True, threshold=False)
    accept(p.PositionBlock, block)
    for value in (True, 0, None):
        reject(p.PositionBlock, dict(block, threshold=value))


# P102-C02-F2: F01 on Q-001 beside an F02 selection


def mixed(
    *assessed: str, stop: str | None = "1480.00", other_plan: bool = True, **strategy: Any
) -> dict[str, Any]:
    """Q-001 in F01. F02 assesses the named trades, where T-2 has its own plan and session."""
    data = example("completed" if stop else "missing-stop")
    data["sources"].append(
        dict(id="B2", ref="fixture-v1/T-2/buy", at=OTHER_AT, available_at=OTHER_AT)
    )
    evidence = ["B2"]
    if other_plan:
        details = dict(stop="190.00", max_risk="1000.00", rule_version=1)
        data["sources"].append(
            dict(
                id="P2", ref="fixture-v1/T-2/plan", at=OTHER_AT, available_at=OTHER_AT,
                details=details,
            )
        )  # fmt: skip
        evidence.append("P2")
    rule = dict(
        rule="planned_risk",
        state="pass",
        rule_version=1,
        observed="500",
        threshold="1000",
        limit_excess="0",
        evidence=evidence,
    )
    second = dict(trade_id="T-2", decision_at=OTHER_AT, state="pass", rules=[rule])
    first = data["workflow_results"]["F02"]["assessments"][0]
    chosen = [first if name == "Q-001" else second for name in assessed]
    known = sum(t["state"] != "unknown" for t in chosen)
    passed = sum(t["state"] == "pass" for t in chosen)
    data["workflow_results"]["F02"] = dict(
        assessments=chosen,
        coverage=dict(numerator=known, denominator=len(chosen)) if chosen else MISSING,
        compliance=dict(numerator=passed, denominator=known) if known else MISSING,
        **strategy,
    )
    if "Q-001" not in assessed:
        data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    return copy.deepcopy(data)


EXCLUDES: dict[str, Any] = dict(from_date="2026-12-14", to_date="2026-12-14")


@pytest.mark.parametrize("stop", ["1480.00", None])
@pytest.mark.parametrize("other_plan", [True, False])
def test_out_of_range_trade_permits_completed(stop: str | None, other_plan: bool) -> None:
    accept(jobs.Report, mixed("T-2", stop=stop, other_plan=other_plan, **EXCLUDES))
    accept(jobs.Report, mixed("T-2", stop=stop, other_plan=other_plan, to_date="2026-12-14"))
    accept(jobs.Report, mixed("T-2", stop=stop, other_plan=other_plan, from_date="2026-12-01",
                              to_date="2026-12-14"))  # fmt: skip


def test_empty_range_is_complete_with_unavailable_coverage() -> None:
    accept(jobs.Report, mixed(from_date="2026-12-16"))


@pytest.mark.parametrize("stop", ["1480.00", None])
def test_eligible_trade_cannot_be_dropped_silently(stop: str | None) -> None:
    accept(jobs.Report, mixed("Q-001", "T-2", stop=stop))
    scopes: list[dict[str, Any]] = [{}, {"from_date": "2026-12-14"}, {"to_date": "2026-12-15"}]
    for scope in scopes:
        reject(jobs.Report, mixed("T-2", stop=stop, **scope))
        lost = dict(trade_id="Q-001", outcome="lookup_failed", reason="Rule lookup timed out.")
        failed = mixed("T-2", stop=stop, unassessed=[lost], **scope)
        failed["workflow_results"]["F02"]["coverage"]["denominator"] = 2
        reject(jobs.Report, failed)
        failed["status"] = "partial"
        accept(jobs.Report, failed)


def test_range_uses_the_entry_session_in_india() -> None:
    data = mixed("T-2", **EXCLUDES)
    # 18:45 UTC on 14 December is 00:15 on 15 December in India.
    for source in data["sources"][:1]:
        for key in ("at", "available_at"):
            source[key] = "2026-12-14T18:45:00Z"
        source["details"]["executed_at"] = "2026-12-14T18:45:00Z"
    accept(jobs.Report, data)
    data["workflow_results"]["F02"]["to_date"] = "2026-12-15"
    reject(jobs.Report, data)


def test_coverage_counts_only_trades_inside_the_range() -> None:
    reject(jobs.Report, mixed("Q-001", "T-2", from_date="2026-12-15"))
    reject(jobs.Report, mixed("Q-001", "T-2", **EXCLUDES))
    reject(jobs.Report, mixed("T-2", from_date="2026-12-15", to_date="2026-12-14"))


def test_mixed_selection_keeps_missing_stop_protection() -> None:
    data = mixed("T-2", **EXCLUDES)
    plan = next(s for s in data["sources"] if s["id"] == "E3")
    plan["details"]["stop"] = None
    reject(jobs.Report, data)
    # Dropping or borrowing the plan citation does not help.
    fact = next(f for f in data["findings"] if f["kind"] == "planned_risk")
    for evidence in (["E1"], ["E1", "P2"]):
        fact["evidence"] = evidence
        reject(jobs.Report, data)
    plan["details"]["stop"] = "1480.00"
    reject(jobs.Report, data)
    fact["evidence"] = ["E1", "E3"]
    accept(jobs.Report, data)


def test_two_plans_require_a_cited_planned_risk() -> None:
    data = mixed("Q-001", "T-2")
    data["sources"].append(dict(data["sources"][-1], id="P3"))
    accept(jobs.Report, data)
    next(f for f in data["findings"] if f["kind"] == "planned_risk")["evidence"] = ["E1"]
    reject(jobs.Report, data)


def test_planned_risk_cannot_rest_on_another_trades_plan() -> None:
    for other_plan, check in ((False, accept), (True, reject)):
        data = mixed("T-2", other_plan=other_plan, **EXCLUDES)
        data["sources"] = [s for s in data["sources"] if s["id"] != "E3"]
        sections = [*data["findings"], data["workflow_results"]["F01"]["hypothetical_sale"]]
        for item in sections:
            item["evidence"] = [ref for ref in item["evidence"] if ref != "E3"]
        check(jobs.Report, data)


def test_other_trade_unknown_risk_does_not_hide_q001_risk() -> None:
    data = mixed("T-2", **EXCLUDES)
    trade = data["workflow_results"]["F02"]["assessments"][0]
    trade["state"] = "unknown"
    trade["rules"][0].update(
        state="unknown", observed=None, limit_excess=MISSING, reason="No stop recorded."
    )
    data["workflow_results"]["F02"].update(
        coverage=dict(numerator=0, denominator=1), compliance=MISSING
    )
    accept(jobs.Report, data)
    data["findings"].append(dict(kind="limit_excess", inr="1000.00", evidence=["E1", "E3"]))
    reject(jobs.Report, data)


def test_excluded_trade_cannot_report_an_excess() -> None:
    data = mixed("T-2", **EXCLUDES)
    data["findings"].append(dict(kind="limit_excess", inr="1000.00", evidence=["E1", "E3"]))
    reject(jobs.Report, data)
    rule = data["workflow_results"]["F02"]["assessments"][0]["rules"][0]
    rule.update(state="violation", observed="2000", limit_excess="1000")
    data["workflow_results"]["F02"]["assessments"][0]["state"] = "violation"
    data["workflow_results"]["F02"]["compliance"]["numerator"] = 0
    reject(jobs.Report, data)
    data["findings"][-1]["evidence"] = ["B2", "P2"]
    accept(jobs.Report, data)


def test_f05_input_still_accepts_an_invalid_stop() -> None:
    """A proposal with a bad stop is a domain violation, not a malformed request."""
    for stop in ("0", "-190.00", "200.00"):
        accept(
            jobs.InvestigationCommand,
            dict(workflows=["F05"], inputs={"F05": dict(F05, stop=stop)}),
        )
