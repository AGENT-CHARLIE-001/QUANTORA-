"""From records to a report, or to the code of a failed job. Reads no clock and no database."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from app.contracts import investigations as wire
from app.contracts.common import Workflow, session_date
from app.contracts.results import (
    Autopsy,
    FailedSection,
    OpenTrade,
    RiskRule,
    Strategy,
    Unassessed,
    Unavailable,
    WorkflowResults,
)
from app.modules.analytics.amounts import RecordError
from app.modules.analytics.autopsy import reconstruct
from app.modules.analytics.strategy import StrategyTrade, evaluate_strategy
from app.modules.investigations.records import LIMIT, Records, Selection, Trade, india
from app.modules.investigations.store import MODE, Job

NO_BENCHMARK = "The benchmark comparison is not available in this version."
CHARGES = "Gross amounts exclude charges. Exit price does not establish intent."
UNPLANNED = "Planned risk, loss beyond plan and the hypothetical stop sale are unavailable."


@dataclass(frozen=True, slots=True)
class Refused:
    """A section that failed as a whole, and the code of a job in which nothing else survives."""

    code: str
    reason: str


Section = Autopsy | OpenTrade | Strategy | Refused


def selection(command: wire.InvestigationCommand) -> Selection | None:
    """What to read, or None when no selected workflow can use it.

    The question is never interpreted, and a thread never selects a trade.
    """
    chosen = set(command.workflows or ())
    asked = command.inputs.F02 if command.inputs else None
    if command.trade_ids and chosen & {"F01", "F02"}:
        return Selection(tuple(dict.fromkeys(command.trade_ids)), closes="F02" in chosen)
    if "F02" not in chosen or asked is None or asked.rule_id:
        return None
    return Selection(
        None,
        first=date.fromisoformat(asked.from_date) if asked.from_date else None,
        last=date.fromisoformat(asked.to_date) if asked.to_date else None,
        instrument_id=None if chosen & {"F04", "F05"} else command.instrument_id,
        closes=True,
    )


def build(
    job: Job, command: wire.InvestigationCommand, records: Records | None, *, too_many: bool = False
) -> wire.Report | str:
    """records is None when nothing could be selected. The text returned is a failure code."""
    as_of = india(job.as_of)
    notes: list[str] = []
    sections: dict[Workflow, Section] = {}
    for workflow in command.workflows or ():
        if workflow == "F01":
            sections[workflow] = _autopsy(command, records, as_of)
        elif workflow == "F02":
            sections[workflow] = _strategy(command, records, as_of, too_many, notes)
        else:
            reason = f"{workflow} is not available in this version."
            sections[workflow] = Refused("WORKFLOW_UNAVAILABLE", reason)
    if not any(not isinstance(s, Refused) and s.useful() for s in sections.values()):
        codes = {
            s.code if isinstance(s, Refused) else "NO_VERIFIED_RESULT" for s in sections.values()
        }
        # No section at all is a question without workflows.
        return "NO_VERIFIED_RESULT" if len(codes) > 1 else (codes or {"WORKFLOW_UNAVAILABLE"}).pop()

    results = {
        key: FailedSection(status="failed", reason=s.reason) if isinstance(s, Refused) else s
        for key, s in sections.items()
    }
    status: Literal["completed", "partial"] = "completed"
    limitations: list[str] = []
    for key, section in results.items():
        if isinstance(section, FailedSection):
            status = "partial"
            limitations.append(f"{key}: {section.reason}")
            continue
        if section.incomplete():
            status = "partial"
        limitations += section.failed_work
        if isinstance(section, Autopsy):
            limitations.append(CHARGES)
            if isinstance(section.planned_risk, Unavailable):
                limitations.append(f"{section.planned_risk.reason} {UNPLANNED}")
        if isinstance(section, OpenTrade):
            limitations.append(f"{section.trade_id} was still open at {as_of}. {section.reason}")
        if isinstance(section, Strategy):
            limitations += [f"{t.trade_id}: {t.reason}" for t in section.unassessed]
    known = {s.id: s for s in _sources(records)}
    findings = _findings(results.get("F01"), results.get("F02"), known)
    typed = WorkflowResults.model_validate(results)
    cited = {*_cited(typed.model_dump()), *(ref for f in findings for ref in f.evidence)}
    return wire.Report(
        investigation_id=job.investigation_id,
        thread_id=job.thread_id,
        trace_id=job.trace_id,
        revision=3,  # queued, running, and this.
        status=status,
        mode=MODE,
        as_of=as_of,
        workflows=tuple(sections),
        findings=tuple(findings),
        sources=tuple(source for key, source in known.items() if key in cited),
        limitations=tuple(dict.fromkeys(limitations + notes)),
        workflow_results=typed,
    )


def _autopsy(
    command: wire.InvestigationCommand, records: Records | None, as_of: str
) -> Autopsy | OpenTrade | Refused:
    named = set(command.trade_ids or ())
    if len(named) != 1 or records is None:
        return Refused("SELECTION_REQUIRED", "Name exactly one trade for the review of a trade.")
    (trade_id,) = named
    trade = next((trade for trade in records.trades if trade.trade_id == trade_id), None)
    if trade is None:
        return Refused("SELECTION_REQUIRED", f"{trade_id} had not begun at {as_of}.")
    if trade.problem:
        return Refused("NO_VERIFIED_RESULT", f"{trade_id}: {trade.problem}")
    asked = command.inputs.F01 if command.inputs else None
    benchmark = asked is not None and asked.benchmark is not None
    try:
        found = reconstruct(
            trade_id,
            trade.fills,
            trade.plan,
            as_of=as_of,
            hypothetical=asked is None or asked.hypothetical is not False,
            benchmark=Unavailable(state="unavailable", reason=NO_BENCHMARK) if benchmark else None,
        )
    except RecordError as error:
        return Refused("NO_VERIFIED_RESULT", f"{trade_id}: {error}")
    if isinstance(found, FailedSection):
        return Refused("NO_VERIFIED_RESULT", f"{trade_id}: {found.reason}")
    return found.model_copy(update={"failed_work": (NO_BENCHMARK,)}) if benchmark else found


def _strategy(
    command: wire.InvestigationCommand,
    records: Records | None,
    as_of: str,
    too_many: bool,
    notes: list[str],
) -> Strategy | Refused:
    asked = command.inputs.F02 if command.inputs else None
    if asked and asked.rule_id:
        return Refused(
            "WORKFLOW_UNAVAILABLE",
            "This version checks each trade against the rules in force at its entry, not against a"
            " chosen rule.",
        )
    if too_many:
        return Refused(
            "SELECTION_REQUIRED", f"The range holds more than {LIMIT} trades. Choose a shorter one."
        )
    if records is None:
        return Refused("SELECTION_REQUIRED", "Name the trades to check or a date range.")
    notes += [f"{trade_id} had not begun at {as_of}." for trade_id in records.later]
    first, last = (asked.from_date, asked.to_date) if asked else (None, None)
    eligible, failures = [], []
    for trade in records.trades:
        days = {session_date(trade.opened_at.isoformat())}
        if trade.buys:
            days.add(session_date(trade.buys[0].executed_at))
        if not any((first or day) <= day <= (last or day) for day in days):
            notes.append(f"{trade.trade_id} was entered outside the requested range.")
            continue
        if reason := _unassessable(trade, last, as_of):
            failures.append(
                Unassessed(trade_id=trade.trade_id, outcome="lookup_failed", reason=reason)
            )
            continue
        eligible.append(
            StrategyTrade(
                trade_id=trade.trade_id,
                instrument_id=trade.instrument_id,
                fills=trade.fills,
                plan=trade.plan,
                bars=trade.bars,
            )
        )
    found = evaluate_strategy(eligible, records.rules, as_of=as_of, lookup_failures=failures)
    stated = {name: day for name, day in (("from_date", first), ("to_date", last)) if day}
    return found.model_copy(update=stated)


def _unassessable(trade: Trade, last: str | None, as_of: str) -> str | None:
    if trade.problem or trade.rule_problem:
        return trade.problem or trade.rule_problem
    if trade.left > 0:
        return f"The trade was still open at {as_of}. Only a closed trade is checked."
    if last and trade.buys and session_date(trade.buys[-1].executed_at) > last:
        # The contract judges the range by the last purchase, the selection by the first.
        return "A later purchase falls outside the requested range."
    return None


def _findings(
    autopsy: Any, strategy: Any, known: dict[str, wire.Source]
) -> list[wire.MonetaryFinding | wire.Observation]:
    """Each kind may appear once and names no trade. So they describe the F01 trade, or the only
    trade whose risk F02 could assess."""
    found: list[wire.MonetaryFinding | wire.Observation] = []

    def add(kind: str, amount: object, evidence: tuple[str, ...]) -> None:
        if isinstance(amount, str):
            found.append(wire.MonetaryFinding(kind=kind, inr=amount, evidence=evidence))

    risks = [
        (trade.trade_id, rule)
        for trade in (strategy.assessments if isinstance(strategy, Strategy) else ())
        for rule in trade.rules
        if isinstance(rule, RiskRule) and rule.observed is not None
    ]
    if isinstance(autopsy, Autopsy):
        timeline = autopsy.timeline
        entries = tuple(ref for ref in timeline if known[ref].purpose == "decision")
        plan = tuple(
            source.id
            for source in known.values()
            if isinstance(source.details, wire.Plan) and source.details.trade_id == autopsy.trade_id
        )
        add("gross_pnl", autopsy.gross_pnl, timeline)
        add("planned_risk", autopsy.planned_risk, entries + plan)
        for trade_id, rule in risks:
            if trade_id == autopsy.trade_id:
                add("limit_excess", rule.limit_excess, rule.evidence)
        add("loss_beyond_plan", autopsy.loss_beyond_plan, timeline + plan)
    elif len(risks) == 1:
        ((_, rule),) = risks
        add("planned_risk", rule.observed, rule.evidence)
        add("limit_excess", rule.limit_excess, rule.evidence)
    return found


def _sources(records: Records | None) -> Iterator[wire.Source]:
    if records is None:
        return
    for trade in records.trades:
        yield from trade.fills
        if trade.plan:
            yield trade.plan
    for cited in records.rules:
        yield cited.source
    for trade in records.trades:
        yield from trade.bars


def _cited(part: Any) -> Iterator[str]:
    if isinstance(part, dict):
        for key, value in part.items():
            if key in ("evidence", "timeline"):
                yield from value
            else:
                yield from _cited(value)
    elif isinstance(part, (list, tuple)):
        for value in part:
            yield from _cited(value)
