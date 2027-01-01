"""Selection and report assembly from records in memory. No database."""

from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest

from app.contracts.investigations import InvestigationCommand, Report
from app.contracts.results import Autopsy, Strategy
from app.modules.investigations import report
from app.modules.investigations.records import Records, Selection, Trade
from app.modules.investigations.store import FAILURES, Job
from tests.analytics.records import NOON, at, fill, plan, rule

JOB = Job("inv_1", "th_1", "tr_1", "acct", "fixture-v1", datetime.fromisoformat(NOON))


def command(*workflows: str, **more: Any) -> InvestigationCommand:
    values = ({"workflows": workflows} if workflows else {}) | more
    return InvestigationCommand.model_validate(values)


def owned(source: Any, trade_id: str | None, key: str) -> Any:
    named = source.details.model_copy(update={"trade_id": trade_id})
    return source.model_copy(update={"id": key, "details": named, "purpose": "decision"})


def trade(name: str = "T", *, owner: str | None = None, stop: str | None = "1480.00",
          **changes: Any) -> Trade:  # fmt: skip
    """Q-001 under this name."""
    buy = fill(f"{name}-buy", "buy", 100, "1500.00", "10:15").model_copy(
        update={"purpose": "decision"}
    )
    sell = fill(f"{name}-sell", "sell", 100, "1455.00", "11:42").model_copy(
        update={"purpose": "outcome"}
    )
    found = Trade(
        name,
        "sim_abc",
        datetime.fromisoformat(at("10:15")),
        fills=(buy, sell),
        plan=owned(plan(stop, "10:10"), owner or name, f"{name}-plan"),
    )
    return replace(found, **changes)


def known(*trades: Trade, rules: Any = None, later: tuple[str, ...] = ()) -> Records:
    return Records(trades, (rule(),) if rules is None else rules, later)


def built(asked: InvestigationCommand, records: Records | None, **more: Any) -> Report:
    found = report.build(JOB, asked, records, **more)
    assert isinstance(found, Report), found
    return found


def checked(found: Report) -> Strategy:
    assert isinstance(found.workflow_results.F02, Strategy)
    return found.workflow_results.F02


def test_the_selection_never_guesses() -> None:
    ids = ("T", "U", "T")
    assert report.selection(command("F01", trade_ids=ids)) == Selection(("T", "U"))
    assert report.selection(command("F02", trade_ids=ids)) == Selection(("T", "U"), closes=True)
    everything = report.selection(command("F01", "F02", inputs={"F02": {}}))
    assert everything == Selection(None, closes=True)
    for asked in (
        command(question="Why did I lose on T?"),
        command("F02", question="Did T break my rules?"),
        command("F02", thread_id="th_1"),
        command("F01", question="Why?"),
        command("F03", trade_ids=["T"]),
        command("F02", inputs={"F02": {"rule_id": "r"}}),
    ):
        assert report.selection(asked) is None


def test_the_instrument_filters_only_when_it_belongs_to_f02() -> None:
    found = report.selection(command("F02", inputs={"F02": {}}, instrument_id="sim_abc"))
    assert found and found.instrument_id == "sim_abc"
    beside = command("F02", "F04", question="ABC rose.", inputs={"F02": {}}, instrument_id="x")
    found = report.selection(beside)
    assert found and found.instrument_id is None


@pytest.mark.parametrize(
    ("asked", "records", "code"),
    [
        (command(question="Why?"), None, "WORKFLOW_UNAVAILABLE"),
        (command("F03", "F04", question="Why?"), None, "WORKFLOW_UNAVAILABLE"),
        (command("F02", inputs={"F02": {"rule_id": "r"}}), None, "WORKFLOW_UNAVAILABLE"),
        (command("F01", question="Why?"), None, "SELECTION_REQUIRED"),
        (command("F01", trade_ids=["T", "U"]), known(trade("T"), trade("U")), "SELECTION_REQUIRED"),
        (command("F01", thread_id="th_1"), None, "SELECTION_REQUIRED"),
        (command("F01", trade_ids=["T"]), known(later=("T",)), "SELECTION_REQUIRED"),
        (command("F01", "F03", question="Why?"), None, "NO_VERIFIED_RESULT"),
        (command("F01", trade_ids=["T"]), known(trade(problem="Broken.")), "NO_VERIFIED_RESULT"),
        (command("F02", trade_ids=["T"]), known(trade(problem="Broken.")), "NO_VERIFIED_RESULT"),
        (command("F01", trade_ids=["T"]), known(trade(fills=())), "NO_VERIFIED_RESULT"),
        (command("F02", trade_ids=["T"]), known(trade(fills=())), "NO_VERIFIED_RESULT"),
    ],
)
def test_a_job_without_a_result_has_one_safe_code(
    asked: InvestigationCommand, records: Records | None, code: str
) -> None:
    assert report.build(JOB, asked, records) == code
    assert code in FAILURES


def test_one_ambiguous_review_does_not_spoil_the_check() -> None:
    found = built(command("F01", "F02", trade_ids=["T", "U"]), known(trade("T"), trade("U")))
    assert found.status == "partial"
    assert len(checked(found).assessments) == 2
    assert found.findings == ()
    assert any("exactly one trade" in line for line in found.limitations)


def test_a_chosen_rule_fails_the_check_and_says_so() -> None:
    asked = command("F01", "F02", trade_ids=["T"], inputs={"F02": {"rule_id": "r"}})
    found = built(asked, known(trade()))
    assert found.status == "partial"
    assert found.model_dump(mode="json")["workflow_results"]["F02"]["status"] == "failed"
    assert any("not against a chosen rule" in line for line in found.limitations)
    assert [finding.kind for finding in found.findings] == [
        "gross_pnl",
        "planned_risk",
        "loss_beyond_plan",
    ]


def test_too_many_trades_leave_the_rest_of_the_job() -> None:
    asked = command("F02", inputs={"F02": {}})
    assert report.build(JOB, asked, None, too_many=True) == "SELECTION_REQUIRED"


def test_a_plan_of_another_trade_is_a_failed_lookup() -> None:
    """Near-identical IDs. The amounts of T must never rest on the plan of T1."""
    wrong = known(trade("T", owner="T1"), trade("T1"))
    assert report.build(JOB, command("F01", trade_ids=["T"]), wrong) == "NO_VERIFIED_RESULT"
    found = built(command("F02", trade_ids=["T", "T1"]), wrong)
    assert found.status == "partial"
    assert [item.trade_id for item in checked(found).assessments] == ["T1"]
    (lost,) = checked(found).unassessed
    assert (lost.trade_id, lost.outcome) == ("T", "lookup_failed")
    assert {finding.kind for finding in found.findings} == {"planned_risk", "limit_excess"}
    assert all("T1-plan" in finding.evidence for finding in found.findings)


def test_an_unused_plan_is_not_a_source() -> None:
    """W02-P12: a report must not show a plan next to no_applicable_rule or a failed lookup."""
    late = owned(plan("1480.00", "11:00"), "T", "late")
    found = built(command("F01", "F02", trade_ids=["T"]), known(trade(plan=late), rules=()))
    assert found.status == "completed"
    assert checked(found).unassessed[0].outcome == "no_applicable_rule"
    assert [source.id for source in found.sources] == ["S-T-buy", "S-T-sell"]


def test_f01_findings_describe_the_f01_trade_only() -> None:
    day = "2026-12-14"
    asked = command("F01", "F02", trade_ids=["T"], inputs={"F02": {"to_date": day}})
    found = built(asked, known(trade()))
    assert found.status == "completed"
    assert [finding.kind for finding in found.findings] == [
        "gross_pnl",
        "planned_risk",
        "loss_beyond_plan",
    ]
    assert checked(found).to_date == day
    assert any("outside the requested range" in line for line in found.limitations)


def test_a_later_purchase_outside_the_range_is_a_failed_lookup() -> None:
    day = "2026-12-14"
    first = fill("a", "buy", 50, "10.00", f"{day}T10:15")
    rest = (fill("b", "buy", 50, "10.00", "10:15"), fill("c", "sell", 100, "11.00", "11:00"))
    opened = datetime.fromisoformat(at(f"{day}T10:15"))
    swing = trade("S", fills=(first, *rest), plan=None, opened_at=opened)
    asked = command("F02", trade_ids=["S", "T"], inputs={"F02": {"to_date": day}})
    assert report.build(JOB, asked, known(swing)) == "NO_VERIFIED_RESULT"
    wider = command("F02", trade_ids=["S"], inputs={"F02": {"from_date": day}})
    assert built(wider, known(swing)).status == "completed"


def test_a_benchmark_is_missing_work() -> None:
    asked = command("F01", trade_ids=["T"], inputs={"F01": {"benchmark": "index"}})
    found = built(asked, known(trade()))
    assert found.status == "partial"
    assert isinstance(found.workflow_results.F01, Autopsy)
    assert found.workflow_results.F01.failed_work == (report.NO_BENCHMARK,)
    assert report.NO_BENCHMARK in found.limitations
    assert found.findings[0].kind == "gross_pnl"


def test_the_hypothetical_sale_can_be_declined() -> None:
    asked = command("F01", trade_ids=["T"], inputs={"F01": {"hypothetical": False}})
    found = built(asked, known(trade()))
    dumped = found.model_dump(mode="json")
    assert dumped["workflow_results"]["F01"]["hypothetical_sale"] == {"state": "not_requested"}
    assert {finding.kind: finding.evidence for finding in found.findings}["planned_risk"] == (
        "S-T-buy",
        "T-plan",
    )


def test_an_endless_average_never_reaches_an_amount() -> None:
    """P102-C05-F3. 30,001.00 / 3 has no end, and the risk is calculated without dividing."""
    fills = (
        fill("a", "buy", 1, "10000.00", "10:15").model_copy(update={"purpose": "decision"}),
        fill("b", "buy", 2, "10000.50", "10:16").model_copy(update={"purpose": "decision"}),
        fill("c", "sell", 3, "9999.00", "10:20").model_copy(update={"purpose": "outcome"}),
    )
    thirds = trade("T", fills=fills, plan=owned(plan("9990.00", "10:10"), "T", "T-plan"))
    found = built(command("F01", "F02", trade_ids=["T"]), known(thirds))
    assert {finding.kind: getattr(finding, "inr", None) for finding in found.findings} == {
        "gross_pnl": "-4.00",
        "planned_risk": "31.00",
        "limit_excess": "0.00",
        "loss_beyond_plan": "0.00",
    }


@pytest.mark.parametrize("workflow", ["F01", "F02"])
def test_amounts_beyond_money_fail_that_trade_only(workflow: str) -> None:
    top = "99999999999999.00"
    huge = (
        fill("a", "buy", 1, top, "10:15"),
        fill("b", "buy", 1, top, "10:16"),
        fill("c", "sell", 2, "1.00", "10:20"),
    )
    records = known(trade("H", fills=huge, plan=None), trade("T"))
    assert report.build(JOB, command(workflow, trade_ids=["H"]), replace(
        records, trades=records.trades[:1])) == "NO_VERIFIED_RESULT"  # fmt: skip
    if workflow == "F02":
        found = built(command("F02", trade_ids=["H", "T"]), records)
        assert found.status == "partial"
        assert [item.trade_id for item in checked(found).unassessed] == ["H"]
