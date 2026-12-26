"""P1-02-C04: typed amounts, session limits and one outcome per eligible trade.

Every rejection sits beside a close valid report that must still pass.
"""

import copy
import json
from typing import Any

import pytest

from app.contracts import common as c
from app.contracts import investigations as jobs
from app.contracts import results as r
from tests.contracts.test_corrections import (
    EXCLUDES,
    MISSING,
    OTHER_AT,
    accept,
    benchmark,
    example_file,
    frequency,
    guard,
    mixed,
    risk,
)
from tests.contracts.test_wire import NOW, bar_source, example, reject, single_result

FAILED = {"status": "failed", "reason": "Read timeout"}


def money(kind: str, inr: str, *evidence: str) -> dict[str, Any]:
    return dict(kind=kind, inr=inr, evidence=list(evidence))


def fact(data: dict[str, Any], kind: str) -> dict[str, Any]:
    found = next(f for f in data["findings"] if f["kind"] == kind)
    assert isinstance(found, dict)
    return found


def only(workflow: str, *kinds: str) -> dict[str, Any]:
    """The completed Q-001 report reduced to one section and the named findings."""
    data = example("completed")
    data["workflows"] = [workflow]
    data["workflow_results"] = {workflow: data["workflow_results"][workflow]}
    data["findings"] = [f for f in data["findings"] if f["kind"] in kinds]
    return data


# P102-C03-F1: core INR findings


def test_strategy_only_amounts_equal_the_typed_rule() -> None:
    accept(jobs.Report, only("F02"))
    for kind, amount in (("planned_risk", "2000.00"), ("limit_excess", "1000.00")):
        data = only("F02", kind)
        accept(jobs.Report, data)
        fact(data, kind)["inr"] = amount.rstrip("0").rstrip(".")
        accept(jobs.Report, data)
        for wrong in ("999999", "0", f"-{amount}"):
            fact(data, kind)["inr"] = wrong
            reject(jobs.Report, data)


@pytest.mark.parametrize("kind", ["gross_pnl", "loss_beyond_plan"])
def test_strategy_only_report_has_no_trade_result(kind: str) -> None:
    reject(jobs.Report, only("F02", kind))


def test_autopsy_only_report_has_no_limit_excess() -> None:
    kinds = ("gross_pnl", "planned_risk", "loss_beyond_plan")
    accept(jobs.Report, only("F01", *kinds))
    reject(jobs.Report, only("F01", *kinds, "limit_excess"))


def test_failed_strategy_cannot_keep_its_excess() -> None:
    data = example_file("q-001-partial")
    accept(jobs.Report, data)
    data["findings"].append(money("limit_excess", "1000.00", "E1", "E3"))
    reject(jobs.Report, data)


@pytest.mark.parametrize("name", ["gross_pnl", "planned_risk", "limit_excess", "loss_beyond_plan"])
def test_unrelated_sections_cannot_carry_core_amounts(name: str) -> None:
    data = example_file("f03-completed")
    data["findings"].append(money(name, "1.00", "T1"))
    reject(jobs.Report, data)
    data["findings"][-1]["kind"] = "median_next_entry_after_loss"
    accept(jobs.Report, data)


def test_open_trade_has_no_realised_amount() -> None:
    data = only("F02", "planned_risk")
    data["workflows"] = ["F01", "F02"]
    data["workflow_results"]["F01"] = dict(
        trade_id="Q-002", open_quantity=5, reason="Still open.", evidence=["E1"]
    )
    accept(jobs.Report, data)
    data["findings"].append(money("gross_pnl", "-4500.00", "E1", "E2"))
    reject(jobs.Report, data)


def test_amount_must_cite_the_trade_it_describes() -> None:
    data = mixed("T-2", **EXCLUDES)
    trade = data["workflow_results"]["F02"]["assessments"][0]
    trade["state"] = "violation"
    trade["rules"][0].update(state="violation", observed="2000", limit_excess="1000")
    data["workflow_results"]["F02"]["compliance"]["numerator"] = 0
    data["findings"].append(money("limit_excess", "1000.00", "B2", "P2"))
    accept(jobs.Report, data)
    data["findings"][-1]["evidence"] = ["E1", "E3"]
    reject(jobs.Report, data)


def test_proposal_amounts_match_only_a_proposal_report() -> None:
    section = guard("1500", "violation", "500")
    data = single_result("F05", section)
    accept(jobs.Report, data)
    for kind, amount in (("planned_risk", "1500.00"), ("limit_excess", "500.00")):
        data["findings"] = [money(kind, amount, "M")]
        accept(jobs.Report, data)
        data["findings"] = [money(kind, "7", "M")]
        reject(jobs.Report, data)
    # Beside F02 the same kinds describe history, so a proposal cannot supply them.
    both = only("F02")
    both["workflows"].append("F05")
    both["sources"].append(dict(id="M", ref="fixture-v1/proposal", at=NOW))
    both["workflow_results"]["F05"] = section
    accept(jobs.Report, both)
    both["findings"] = [money("limit_excess", "500", "M")]
    reject(jobs.Report, both)


# P102-C03-F2: one row per session, judged by the rule in force when it opened


def behaviour() -> dict[str, Any]:
    data = example_file("f03-completed")
    assert isinstance(data["workflow_results"]["F03"], dict)
    return data


def days(data: dict[str, Any]) -> list[dict[str, Any]]:
    found = data["workflow_results"]["F03"]["frequency"]
    assert isinstance(found, list)
    return found


def test_a_session_cannot_be_split() -> None:
    data = behaviour()
    accept(jobs.Report, data)
    whole = days(data)[0]
    half = copy.deepcopy(whole)
    half["entries"] = half["check"]["observed"] = 3
    half["check"]["state"] = "pass"
    days(data)[:1] = [half, copy.deepcopy(half)]
    reject(jobs.Report, data)
    days(data)[:2] = [half]
    accept(jobs.Report, data)


def move_fills(data: dict[str, Any], *instants: str) -> None:
    fills = [s for s in data["sources"] if s["id"] in {"P1", "P2", "P3"}]
    for source, at in zip(fills, instants, strict=True):
        source["at"] = source["available_at"] = source["details"]["executed_at"] = at


def test_fills_belong_to_their_india_session() -> None:
    data = behaviour()
    # 19:00 UTC on 10 December is 00:30 on 11 December in India.
    move_fills(data, *["2026-12-10T19:00:00Z"] * 3)
    accept(jobs.Report, data)
    move_fills(data, *["2026-12-10T18:30:00Z"] * 3)
    accept(jobs.Report, data)
    for wrong in ("2026-12-10T18:29:59Z", "2026-12-11T18:30:00Z", "2026-12-12T09:20:00+05:30"):
        move_fills(data, "2026-12-11T09:20:00+05:30", "2026-12-11T09:20:05+05:30", wrong)
        reject(jobs.Report, data)


def test_an_exit_from_another_session_does_not_support_entries() -> None:
    data = behaviour()
    exit_fill = copy.deepcopy(next(s for s in data["sources"] if s["id"] == "P3"))
    exit_fill.update(id="X1", at="2026-12-11T14:00:00+05:30", available_at=None)
    del exit_fill["available_at"]
    exit_fill["details"].update(
        fill_id="x1", order_id="o9", side="sell", executed_at="2026-12-11T14:00:00+05:30"
    )
    data["sources"].append(exit_fill)
    days(data)[1]["evidence"].append("X1")
    accept(jobs.Report, data)
    exit_fill["at"] = exit_fill["details"]["executed_at"] = "2026-12-14T14:00:00+05:30"
    reject(jobs.Report, data)


OPEN = "2026-12-15T09:15:00+05:30"


@pytest.mark.parametrize(
    ("effective", "ok"),
    [
        ("2026-12-15T09:15:00+05:30", True),
        ("2026-12-15T03:45:00Z", True),
        ("2026-12-15T09:15:01+05:30", False),
        ("2026-12-16T09:15:00+05:30", False),
    ],
)
def test_rule_must_be_effective_at_session_open(effective: str, ok: bool) -> None:
    row = frequency(5, "pass", rule_effective_at=effective)
    (accept if ok else reject)(r.Frequency, row)


def test_session_open_belongs_to_the_session() -> None:
    accept(r.Frequency, frequency(5, "pass", session_opens_at="2026-12-15T03:45:00Z"))
    # An evening session is still that date in India.
    accept(r.Frequency, frequency(5, "pass", session_opens_at="2026-12-15T18:15:00+05:30"))
    reject(r.Frequency, frequency(5, "pass", session_opens_at="2026-12-16T09:15:00+05:30"))
    reject(r.Frequency, frequency(5, "pass", session_opens_at="2026-12-15T18:30:00Z"))


def test_limit_version_and_time_are_known_together() -> None:
    nothing: dict[str, Any] = dict(
        threshold=None, rule_version=None, rule_effective_at=None, evidence=[], reason="No limit."
    )
    accept(r.Frequency, frequency(5, "unknown", **nothing))
    reject(r.Frequency, frequency(5, "unknown", **{**nothing, "rule_effective_at": OPEN}))
    reject(r.Frequency, frequency(5, "pass", rule_effective_at=None))
    # Without the session calendar the version in force cannot be shown.
    reject(r.Frequency, frequency(5, "pass", session_opens_at=None))
    accept(r.Frequency, frequency(5, "unknown", session_opens_at=None, reason="No calendar."))


def add_version(data: dict[str, Any], effective: str) -> None:
    """Judge the last session, 15 December, by version 2."""
    data["sources"].append(dict(id="R2", ref="fixture-v1/F03/rule-v2", at=effective))
    days(data)[3]["check"] = dict(
        state="pass", observed=2, threshold=2, rule_version=2, rule_effective_at=effective,
        session_opens_at=OPEN, evidence=["R2"],
    )  # fmt: skip


def test_superseded_version_cannot_judge_a_later_session() -> None:
    data = behaviour()
    add_version(data, "2026-12-14T09:15:01+05:30")
    accept(jobs.Report, data)
    # Effective exactly at the 14 December open, so version 1 no longer applied that day.
    data = behaviour()
    add_version(data, "2026-12-14T09:15:00+05:30")
    reject(jobs.Report, data)
    days(data)[2]["check"].update(
        threshold=2, rule_version=2, rule_effective_at="2026-12-14T09:15:00+05:30",
        state="violation", evidence=["R2"],
    )  # fmt: skip
    accept(jobs.Report, data)


def test_one_version_has_one_limit_and_time() -> None:
    for change in ({"threshold": 6}, {"rule_effective_at": "2026-12-10T09:14:00+05:30"}):
        data = behaviour()
        days(data)[2]["check"].update(change)
        reject(jobs.Report, data)
    data = behaviour()
    days(data)[2]["check"]["rule_effective_at"] = "2026-12-10T03:45:00Z"
    accept(jobs.Report, data)


def test_cited_rule_must_exist_at_session_open() -> None:
    data = behaviour()
    rule = next(s for s in data["sources"] if s["id"] == "R1")
    for key in ("at", "available_at"):
        original = rule[key]
        rule[key] = "2026-12-11T09:00:00+05:30"
        reject(jobs.Report, data)
        rule[key] = original
    # The day's own count may be cited beside the rule.
    days(data)[0]["check"]["evidence"] = ["D1", "R1"]
    accept(jobs.Report, data)
    days(data)[0]["check"]["evidence"] = ["D1"]
    reject(jobs.Report, data)


def test_a_known_limit_cannot_be_dropped_for_a_later_session() -> None:
    data = behaviour()
    del days(data)[2]["check"]
    reject(jobs.Report, data)
    # Before the first version took effect there was no limit to report.
    data = behaviour()
    data["workflow_results"]["F03"]["from_date"] = "2026-12-09"
    days(data).insert(0, dict(session="2026-12-09", entries=9, evidence=["T1"]))
    accept(jobs.Report, data)


# P102-C03-O1: one outcome per eligible trade


def unassessed(trade_id: str, outcome: str) -> dict[str, str]:
    return dict(trade_id=trade_id, outcome=outcome, reason="Stated reason.")


def selection(
    passes: int = 0, violations: int = 0, unknown: int = 0, none: int = 0, failed: int = 0
) -> dict[str, Any]:
    """An F02-only report. Coverage counts all outcomes, compliance only decided ones."""
    rules = {
        "pass": risk("1000", "pass", "0"),
        "violation": risk("1500", "violation", "500"),
        "unknown": risk(None, "unknown", MISSING, reason="No stop."),
    }
    states = ["pass"] * passes + ["violation"] * violations + ["unknown"] * unknown
    decided, eligible = passes + violations, len(states) + none + failed
    data = single_result(
        "F02",
        dict(
            assessments=[
                dict(trade_id=f"A{i}", decision_at=NOW, state=s, rules=[rules[s]])
                for i, s in enumerate(states)
            ],
            unassessed=[unassessed(f"N{i}", "no_applicable_rule") for i in range(none)]
            + [unassessed(f"L{i}", "lookup_failed") for i in range(failed)],
            coverage=dict(numerator=decided, denominator=eligible) if eligible else MISSING,
            compliance=dict(numerator=passes, denominator=decided) if decided else MISSING,
        ),
    )
    data["status"] = "partial" if failed else "completed"
    return data


def test_documented_coverage_example() -> None:
    data = selection(passes=8, violations=1, unknown=1)
    f02 = data["workflow_results"]["F02"]
    assert (f02["compliance"], f02["coverage"]) == (
        dict(numerator=8, denominator=9),
        dict(numerator=9, denominator=10),
    )
    accept(jobs.Report, data)


def test_unassessed_trades_lower_coverage_but_not_compliance() -> None:
    data = selection(passes=1, none=1, failed=1)
    f02 = data["workflow_results"]["F02"]
    assert f02["coverage"] == dict(numerator=1, denominator=3)
    assert f02["compliance"] == dict(numerator=1, denominator=1)
    accept(jobs.Report, data)
    for wrong in (dict(numerator=1, denominator=1), dict(numerator=3, denominator=3)):
        reject(jobs.Report, dict(data, workflow_results={"F02": dict(f02, coverage=wrong)}))
    reject(
        jobs.Report,
        dict(
            data,
            workflow_results={"F02": dict(f02, compliance=dict(numerator=1, denominator=2))},
        ),
    )


def test_no_applicable_rule_is_complete() -> None:
    data = selection(none=1)
    f02 = data["workflow_results"]["F02"]
    assert f02["coverage"] == dict(numerator=0, denominator=1) and f02["compliance"] == MISSING
    accept(jobs.Report, data)
    reject(jobs.Report, dict(data, status="partial"))


def test_failed_lookup_is_never_completed() -> None:
    accept(jobs.Report, selection(passes=1, failed=1))
    reject(jobs.Report, dict(selection(passes=1, failed=1), status="completed"))
    # A checked "no rule" outcome is a result. Failed lookups alone are not.
    accept(jobs.Report, selection(none=1, failed=1))
    accept(jobs.Report, selection(unknown=1, failed=1))
    reject(jobs.Report, selection(failed=2))
    bare = selection()
    accept(jobs.Report, bare)
    bare["status"] = "partial"
    bare["workflow_results"]["F02"]["failed_work"] = ["rule lookup"]
    reject(jobs.Report, bare)


def test_each_trade_has_exactly_one_outcome() -> None:
    data = selection(passes=1, none=1, failed=1)
    names = data["workflow_results"]["F02"]["unassessed"]
    for index, duplicate in ((0, "A0"), (1, "N0")):
        changed = copy.deepcopy(data)
        changed["workflow_results"]["F02"]["unassessed"][index]["trade_id"] = duplicate
        reject(jobs.Report, changed)
    for change in ({"outcome": "skipped"}, {"reason": " "}):
        reject(r.Unassessed, {**names[0], **change})


def test_selection_limit_covers_every_outcome() -> None:
    accept(jobs.Report, selection(passes=60, none=40))
    reject(jobs.Report, selection(passes=60, none=41))


def named(outcome: str, *, plan: bool, **strategy: Any) -> dict[str, Any]:
    """Missing-stop Q-001 in F01. F02 assesses T-2 and names Q-001 as unassessed."""
    data = mixed("T-2", stop=None, unassessed=[unassessed("Q-001", outcome)], **strategy)
    data["workflow_results"]["F02"]["coverage"]["denominator"] = 2
    if not plan:
        data["sources"] = [s for s in data["sources"] if s["id"] != "E3"]
    if outcome == "lookup_failed":
        data["status"] = "partial"
    return data


@pytest.mark.parametrize("stop", ["1480.00", None])
def test_free_text_cannot_excuse_an_unnamed_trade(stop: str | None) -> None:
    works: list[dict[str, Any]] = [{}, {"failed_work": ["Q-001 rule lookup"]}]
    for work in works:
        for keep_plan in (True, False):
            data = mixed("T-2", stop=stop, **work)
            data["status"] = "partial" if work else "completed"
            if not keep_plan and stop is None:
                data["sources"] = [s for s in data["sources"] if s["id"] != "E3"]
            reject(jobs.Report, data)


def test_named_trade_is_accepted_with_its_outcome() -> None:
    accept(jobs.Report, named("lookup_failed", plan=False))
    accept(jobs.Report, named("lookup_failed", plan=True))
    accept(jobs.Report, named("no_applicable_rule", plan=False))
    # A plan always carries a risk ceiling, so a rule did apply.
    reject(jobs.Report, named("no_applicable_rule", plan=True))


def test_excluded_trade_is_not_named() -> None:
    accept(jobs.Report, mixed("T-2", stop=None, **EXCLUDES))
    reject(jobs.Report, named("no_applicable_rule", plan=False, **EXCLUDES))
    reject(jobs.Report, named("lookup_failed", plan=False, **EXCLUDES))


def test_eligibility_follows_the_entry_not_the_stated_decision() -> None:
    data = mixed("Q-001", from_date="2026-12-15")
    accept(jobs.Report, data)
    data = mixed("Q-001", **EXCLUDES)
    data["workflow_results"]["F02"]["assessments"][0].update(
        decision_at="2026-12-14T15:00:00+05:30"
    )
    for source in data["sources"]:
        if source["id"] in {"E1", "E3"}:
            source["purpose"] = "decision"
    reject(jobs.Report, data)


# Legitimate unknown outcomes


def test_missing_stop_stays_completed() -> None:
    data = example("missing-stop")
    report = jobs.Report.model_validate(data)
    f02 = report.workflow_results.F02
    assert report.status == "completed"
    assert [(f.kind, getattr(f, "inr", None)) for f in report.findings] == [
        ("gross_pnl", "-4500.00")
    ]
    assert isinstance(f02, r.Strategy) and isinstance(f02.coverage, r.Fraction)
    assert (f02.coverage.numerator, f02.coverage.denominator) == (0, 1)
    assert f02.assessments[0].state == "unknown" and f02.unassessed == ()


# P102-C03-F3: rules that had no failing test


def test_unavailable_autopsy_risk_needs_an_unknown_rule() -> None:
    data = example("missing-stop")
    accept(jobs.Report, data)
    # Remove the plan so that only the two sections can disagree.
    data["sources"] = data["sources"][:2]
    trade = data["workflow_results"]["F02"]["assessments"][0]
    trade["rules"][0]["evidence"] = ["E1"]
    accept(jobs.Report, data)
    trade["state"] = "pass"
    trade["rules"][0].update(state="pass", observed="900", limit_excess="0")
    del trade["rules"][0]["reason"]
    one = dict(numerator=1, denominator=1)
    data["workflow_results"]["F02"].update(coverage=one, compliance=one)
    reject(jobs.Report, data)


@pytest.mark.parametrize("kind", ["planned_risk", "limit_excess", "loss_beyond_plan"])
def test_unknown_risk_has_no_monetary_finding(kind: str) -> None:
    data = selection(unknown=1)
    accept(jobs.Report, data)
    data["findings"] = [money(kind, "0.00", "M")]
    reject(jobs.Report, data)


def test_benchmark_cannot_cite_a_fill() -> None:
    later = "2026-12-15T10:05:00+05:30"
    bars = [
        bar_source(key, name, at)
        for key, name, at in (
            ("S1", "sim_abc", NOW), ("S2", "sim_abc", later),
            ("I1", "sim_index", NOW), ("I2", "sim_index", later),
        )
    ]  # fmt: skip
    data = benchmark(*bars)
    accept(jobs.Report, data)
    data["workflow_results"]["F01"]["benchmark"]["evidence"].append("E1")
    # A plain error, so only the intended rule can explain it.
    with pytest.raises(ValueError, match="require market bars"):
        jobs.Report.model_validate(data)


def test_unavailable_plan_has_no_loss_comparison() -> None:
    section = example("missing-stop")["workflow_results"]["F01"]
    accept(r.Autopsy, section)
    reject(r.Autopsy, dict(section, loss_beyond_plan="2500.00"))
    sale = example("completed")["workflow_results"]["F01"]["hypothetical_sale"]
    reject(r.Autopsy, dict(section, hypothetical_sale=sale))


def comparison(win: str, difference: object, evidence: list[str]) -> dict[str, Any]:
    return dict(
        metric="holding_seconds",
        after_win=dict(count=5, median=win),
        after_loss=dict(count=5, median="10"),
        sample="sufficient",
        difference_pct=difference,
        evidence=evidence,
    )


def test_zero_median_has_no_percentage() -> None:
    accept(r.Comparison, comparison("5", "100", ["M"]))
    accept(r.Comparison, comparison("0", MISSING, ["M"]))
    for zero in ("0", "0.00", "-0"):
        reject(r.Comparison, comparison(zero, "100", ["M"]))


def test_group_data_requires_evidence() -> None:
    reject(r.Comparison, comparison("5", "100", []))
    empty = dict(count=0, median=None)
    data = dict(comparison("5", MISSING, []), sample="insufficient")
    accept(r.Comparison, dict(data, after_win=empty, after_loss=empty))


def test_exit_orders_are_not_entries() -> None:
    data = behaviour()
    fill = next(s for s in data["sources"] if s["id"] == "P3")
    fill["details"].update(order_id="o8", side="sell")
    accept(jobs.Report, data)
    fill["details"]["side"] = "buy"
    reject(jobs.Report, data)


# Limits of time values


def test_impossible_times_fail_in_schema_and_runtime() -> None:
    for good in ("2026-12-15T23:59:59Z", "2026-12-15T00:00:00.5+05:30"):
        accept(jobs.InstantReply, dict(expected_revision=1, field="as_of", value=good))
    for bad in ("T25:00:00Z", "T24:00:00Z", "T10:60:00Z", "T10:00:60Z"):
        reject(
            jobs.InstantReply, dict(expected_revision=1, field="as_of", value=f"2026-12-15{bad}")
        )


def test_session_date_at_the_end_of_the_calendar_is_a_validation_error() -> None:
    assert c.session_date("2026-12-10T19:00:00Z") == "2026-12-11"
    reject(r.Frequency, frequency(5, "pass", session_opens_at="9999-12-31T23:59:59Z"))


def test_partial_strategy_example() -> None:
    data = example_file("f02-partial")
    report = jobs.Investigation.model_validate(data)
    assert json.loads(report.model_dump_json(exclude_unset=True)) == data
    f02 = data["workflow_results"]["F02"]
    assert [u["outcome"] for u in f02["unassessed"]] == ["no_applicable_rule", "lookup_failed"]


# Combinations found by mutation testing


def test_an_exit_cannot_stand_in_for_an_entry() -> None:
    data = behaviour()
    fill = next(s for s in data["sources"] if s["id"] == "P3")
    fill["details"].update(order_id="o8", side="sell")
    row = days(data)[1]
    accept(jobs.Report, data)
    row["entries"] = row["check"]["observed"] = 2
    reject(jobs.Report, data)
    # A day summary can support entries whose fills are not itemised.
    row["evidence"].append("T1")
    accept(jobs.Report, data)


@pytest.mark.parametrize("kind", ["planned_risk", "loss_beyond_plan"])
def test_autopsy_amounts_keep_their_findings(kind: str) -> None:
    data = example("completed")
    data["findings"].remove(fact(data, kind))
    reject(jobs.Report, data)


def test_trade_result_kinds_cannot_borrow_a_risk_amount() -> None:
    for kind in ("gross_pnl", "loss_beyond_plan"):
        data = only("F02")
        data["findings"] = [money(kind, "1000.00", "E1", "E3")]
        reject(jobs.Report, data)
    data["findings"] = [money("limit_excess", "1000.00", "E1", "E3")]
    accept(jobs.Report, data)


def with_other_excess(*assessed: str, stop: str | None) -> dict[str, Any]:
    """T-2 exceeds its limit by 500 and the finding cites T-2."""
    data = mixed(*assessed, stop=stop)
    f02 = data["workflow_results"]["F02"]
    trade = f02["assessments"][-1]
    trade["state"] = "violation"
    trade["rules"][0].update(state="violation", observed="1500", limit_excess="500")
    f02["compliance"]["numerator"] = 0
    data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    return data


def test_excess_beside_f01_describes_the_f01_trade() -> None:
    data = with_other_excess("Q-001", "T-2", stop="1480.00")
    accept(jobs.Report, data)
    data["findings"].append(money("limit_excess", "500", "B2", "P2"))
    reject(jobs.Report, data)
    data["findings"][-1] = money("limit_excess", "1000", "E1", "E3")
    accept(jobs.Report, data)


def test_excess_may_describe_another_trade_when_f01_had_no_risk_rule() -> None:
    data = with_other_excess("Q-001", "T-2", stop=None)
    data["sources"] = [s for s in data["sources"] if s["id"] != "E3"]
    f02 = data["workflow_results"]["F02"]
    f02["assessments"][0].update(
        state="pass",
        rules=[
            dict(rule="earliest_entry_ist", state="pass", rule_version=1, observed="10:15",
                 threshold="09:30", evidence=["E1"])
        ],
    )  # fmt: skip
    f02.update(
        coverage=dict(numerator=2, denominator=2), compliance=dict(numerator=1, denominator=2)
    )
    data["findings"].append(money("limit_excess", "500", "B2", "P2"))
    accept(jobs.Report, data)


def test_proposal_cannot_replace_a_failed_or_open_trade_section() -> None:
    opened = dict(trade_id="Q-2", open_quantity=5, reason="Still open.", evidence=["M"])
    for name, section, status in (
        ("F02", FAILED, "partial"),
        ("F01", FAILED, "partial"),
        ("F01", opened, "completed"),
    ):
        data = single_result("F05", guard("1500", "violation", "500"))
        data["workflows"].append(name)
        data["workflow_results"][name] = section
        data["status"] = status
        accept(jobs.Report, data)
        data["findings"] = [money("limit_excess", "500", "M")]
        reject(jobs.Report, data)


def test_proposal_risk_is_not_another_check() -> None:
    data = single_result("F05", guard("1000.00", "pass", "0"))
    data["findings"] = [money("planned_risk", "20000.00", "M")]
    reject(jobs.Report, data)
    data["findings"] = [money("planned_risk", "1000", "M")]
    accept(jobs.Report, data)


def test_failures_in_any_section_make_the_report_partial() -> None:
    data = selection(passes=1)
    data["workflow_results"]["F02"]["failed_work"] = ["price history lookup"]
    reject(jobs.Report, data)
    data["status"] = "partial"
    accept(jobs.Report, data)
    data = selection(passes=1)
    data["workflows"].insert(0, "F01")
    data["workflow_results"]["F01"] = FAILED
    reject(jobs.Report, data)
    data["status"] = "partial"
    accept(jobs.Report, data)


def test_eligibility_uses_entry_when_the_exit_is_a_later_session() -> None:
    data = mixed(from_date="2026-12-15")
    reject(jobs.Report, data)
    for source in data["sources"]:
        if source["id"] in {"E1", "E3"}:
            source["at"] = source["available_at"] = OTHER_AT
            if source["id"] == "E1":
                source["details"]["executed_at"] = OTHER_AT
    accept(jobs.Report, data)
    data["workflow_results"]["F02"].update(EXCLUDES)
    reject(jobs.Report, data)


def test_version_times_agree_even_without_a_calendar() -> None:
    data = behaviour()
    check = days(data)[2]["check"]
    check.update(state="unknown", session_opens_at=None, reason="No calendar.")
    accept(jobs.Report, data)
    check["rule_effective_at"] = "2026-12-10T09:14:00+05:30"
    reject(jobs.Report, data)


# P102-C04-F1: a plan may name its trade, so ownership is not guessed


def time_rule(evidence: str) -> dict[str, Any]:
    return dict(rule="earliest_entry_ist", state="pass", rule_version=1, observed="10:15",
                threshold="09:30", evidence=[evidence])  # fmt: skip


def with_other_plan(case: str, owner: str | None) -> dict[str, Any]:
    """Q-001 has no recorded plan. PX belongs to another trade, named when owner is set."""
    data = example("missing-stop")
    details: dict[str, Any] = dict(stop="190.00", max_risk="1000.00", rule_version=1)
    if owner:
        details["trade_id"] = owner
    data["sources"][2] = dict(id="PX", ref="fixture-v1/other/plan", at=OTHER_AT, details=details)
    f02 = data["workflow_results"]["F02"]
    f02["assessments"] = []
    f02["unassessed"] = [unassessed("Q-001", "no_applicable_rule")]
    f02["coverage"]["denominator"] = 2
    if case == "a: failed lookup and an observation":
        f02["unassessed"].append(unassessed("T-3", "lookup_failed"))
        data["findings"].append(dict(kind="note", observed="T-3 had a stop.", evidence=["PX"]))
        data["status"] = "partial"
    elif case == "c: time rule only":
        f02["assessments"] = [
            dict(trade_id="T-3", decision_at=NOW, state="pass", rules=[time_rule("PX")])
        ]
        data["sources"].append(dict(id="B3", ref="fixture-v1/T-3/buy", at=NOW))
        f02["assessments"][0]["rules"][0]["evidence"] = ["B3"]
        one = dict(numerator=1, denominator=1)
        f02.update(coverage=dict(numerator=1, denominator=2), compliance=one)
    else:
        data["workflows"].append("F05")
        section = guard("900", "pass", "0")
        for check in section["checks"]:
            check["evidence"] = ["E1"]
        section["checks"][2]["evidence"] = ["E1", "PX"]
        data["workflow_results"]["F05"] = section
        f02["coverage"]["denominator"] = 1
        if case == "b: time rule for Q-001":
            entry = data["sources"][0]["at"]
            rules = [time_rule("E1")]
            f02["assessments"] = [
                dict(trade_id="Q-001", decision_at=entry, state="pass", rules=rules)
            ]
            one = dict(numerator=1, denominator=1)
            f02.update(unassessed=[], coverage=one, compliance=one)
    return data


@pytest.mark.parametrize(
    "case",
    [
        "a: failed lookup and an observation",
        "b: proposal cites an open trade",
        "b: time rule for Q-001",
        "c: time rule only",
    ],
)
def test_another_trades_named_plan_is_not_the_f01_plan(case: str) -> None:
    accept(jobs.Report, with_other_plan(case, "T-3"))
    # The same plan named as Q-001's, or with no owner, still counts as a recorded plan.
    reject(jobs.Report, with_other_plan(case, "Q-001"))
    reject(jobs.Report, with_other_plan(case, None))
    # Naming the owner never excuses leaving Q-001 out.
    data = with_other_plan(case, "T-3")
    f02 = data["workflow_results"]["F02"]
    f02["unassessed"] = [u for u in f02["unassessed"] if u["trade_id"] != "Q-001"]
    f02["assessments"] = [t for t in f02["assessments"] if t["trade_id"] != "Q-001"]
    count = len(f02["unassessed"]) + len(f02["assessments"])
    known = len(f02["assessments"])
    f02["coverage"] = dict(numerator=known, denominator=count) if count else MISSING
    f02["compliance"] = dict(numerator=known, denominator=known) if known else MISSING
    reject(jobs.Report, data)


def plan_of(data: dict[str, Any], key: str) -> dict[str, Any]:
    details = next(s for s in data["sources"] if s["id"] == key)["details"]
    assert isinstance(details, dict)
    return details


def test_named_own_plan_is_never_ignored() -> None:
    data = example("missing-stop")
    plan_of(data, "E3")["trade_id"] = "Q-001"
    accept(jobs.Report, data)
    # Its missing stop holds even when planned risk cites an unnamed plan instead.
    data = mixed("T-2", **EXCLUDES)
    plan_of(data, "E3")["trade_id"] = "Q-001"
    accept(jobs.Report, data)
    data["sources"].append(copy.deepcopy(next(s for s in data["sources"] if s["id"] == "E3")))
    data["sources"][-1]["id"] = "PX"
    del plan_of(data, "PX")["trade_id"]
    accept(jobs.Report, data)
    fact(data, "planned_risk")["evidence"] = ["E1", "PX"]
    reject(jobs.Report, data)
    fact(data, "planned_risk")["evidence"] = ["E1"]
    accept(jobs.Report, data)
    plan_of(data, "E3")["stop"] = None
    reject(jobs.Report, data)


def test_amounts_and_rules_cannot_use_a_plan_named_for_another_trade() -> None:
    data = mixed("Q-001", "T-2")
    plan_of(data, "E3")["trade_id"] = "Q-001"
    plan_of(data, "P2")["trade_id"] = "T-2"
    accept(jobs.Report, data)
    plan_of(data, "P2")["trade_id"] = "T-9"
    reject(jobs.Report, data)
    data = only("F01", "gross_pnl", "planned_risk", "loss_beyond_plan")
    plan_of(data, "E3")["trade_id"] = "Q-001"
    accept(jobs.Report, data)
    plan_of(data, "E3")["trade_id"] = "T-9"
    reject(jobs.Report, data)


def test_a_time_rule_cannot_cite_another_trades_plan() -> None:
    data = with_other_plan("c: time rule only", "T-3")
    rule = data["workflow_results"]["F02"]["assessments"][0]["rules"][0]
    rule["evidence"] = ["PX"]
    accept(jobs.Report, data)
    plan_of(data, "PX")["trade_id"] = "T-9"
    reject(jobs.Report, data)


# P102-C04-F2: the day a rule begins


def test_check_may_be_omitted_only_on_the_day_a_rule_begins() -> None:
    data = behaviour()
    for row in days(data)[1:3]:
        row["check"]["rule_effective_at"] = "2026-12-10T10:00:00+05:30"
    accept_row = days(data)[0].pop("check")
    rule = next(s for s in data["sources"] if s["id"] == "R1")
    rule["at"] = rule["available_at"] = "2026-12-10T10:00:00+05:30"
    accept(jobs.Report, data)
    # The next session opened under the rule.
    del days(data)[1]["check"]
    reject(jobs.Report, data)
    # A rule in force at the open cannot be told apart, which API section 5 states as a limit.
    data = behaviour()
    assert days(data)[0].pop("check") == accept_row
    accept(jobs.Report, data)


# Ruling: one core finding of each kind


def test_two_trades_share_one_core_finding_of_each_kind() -> None:
    data = with_other_excess("Q-001", "T-2", stop="1480.00")
    data["workflows"] = ["F02"]
    del data["workflow_results"]["F01"]
    first = money("limit_excess", "1000.00", "E1", "E3")
    second = money("limit_excess", "500", "B2", "P2")
    for findings in ([], [first], [second], [first, money("planned_risk", "2000", "E1", "E3")]):
        data["findings"] = findings
        accept(jobs.Report, data)
    data["findings"] = [first, second]
    reject(jobs.Report, data)


# P102-C04R2-F1: one named plan per trade


def add_plan(data: dict[str, Any], owner: str | None) -> None:
    """An uncited plan without a stop, in addition to the plans already present."""
    details: dict[str, Any] = dict(stop=None, max_risk="1000.00", rule_version=1)
    if owner:
        details["trade_id"] = owner
    data["sources"].append(dict(id="PX", ref="fixture-v1/extra/plan", at=OTHER_AT, details=details))


def test_a_trade_cannot_have_two_named_plans() -> None:
    data = example("completed")
    plan_of(data, "E3")["trade_id"] = "Q-001"
    accept(jobs.Report, data)
    add_plan(data, "Q-001")
    reject(jobs.Report, data)
    plan_of(data, "PX")["trade_id"] = "T-3"
    accept(jobs.Report, data)
    # Unnamed duplicates cannot be recognised and stay accepted.
    del plan_of(data, "PX")["trade_id"]
    accept(jobs.Report, data)


def test_two_named_plans_are_rejected_for_any_trade_and_section() -> None:
    f02 = mixed("Q-001", "T-2")
    plan_of(f02, "P2")["trade_id"] = "T-2"
    for data, owner in ((f02, "T-2"), (example_file("f03-completed"), "T-8")):
        add_plan(data, "T-9")
        accept(jobs.Report, data)
        plan_of(data, "PX")["trade_id"] = owner
        if owner == "T-8":
            accept(jobs.Report, data)
            data["sources"].append(dict(copy.deepcopy(data["sources"][-1]), id="PY"))
        reject(jobs.Report, data)


# P102-C04R2-F4: a gap between two versions, and the evidence an entry check needs


def test_a_check_cannot_be_missing_between_two_versions() -> None:
    data = behaviour()
    add_version(data, "2026-12-14T09:15:01+05:30")
    accept(jobs.Report, data)
    del days(data)[1]["check"]
    reject(jobs.Report, data)


def test_unknown_opening_time_needs_no_rule_evidence() -> None:
    data = behaviour()
    check = days(data)[2]["check"]
    check.update(state="unknown", session_opens_at=None, evidence=[], reason="No calendar.")
    accept(jobs.Report, data)
    check.update(state="pass", session_opens_at="2026-12-14T09:15:00+05:30")
    del check["reason"]
    reject(jobs.Report, data)
