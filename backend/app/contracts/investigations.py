"""Investigation commands, lifecycle envelopes and report-local references."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, RootModel, model_validator

from .common import (
    Array,
    Count,
    DateRange,
    Day,
    Error,
    Id,
    Instant,
    Money,
    Positive,
    Price,
    Question,
    Segment,
    Text,
    Wire,
    Workflow,
)
from .portfolio import Fill
from .results import (
    Autopsy,
    Behaviour,
    Benchmark,
    Claims,
    FailedSection,
    Guard,
    Hypothetical,
    OpenTrade,
    References,
    RiskRule,
    Strategy,
    Unavailable,
    WorkflowResults,
)

TerminalStatus = Literal["completed", "partial", "failed", "cancelled"]
Selection = Annotated[Array[Id], Field(min_length=1, max_length=100)]


class AutopsyInput(Wire):
    benchmark: Id | None = None
    hypothetical: bool | None = None


class StrategyInput(DateRange):
    rule_id: Id | None = None


class BehaviourInput(DateRange):
    segment: Segment | None = None


class ClaimInput(Wire):
    claim: Question | None = None
    symbol: Id | None = None
    claims: Annotated[Array[Question], Field(min_length=1, max_length=5)] | None = None

    @model_validator(mode="after")
    def single_form(self) -> Self:
        if self.claim and self.claims:
            raise ValueError("use one claim representation")
        return self


class GuardInput(Wire):
    instrument_id: Id | None = None
    entry: Price
    quantity: Positive
    segment: Segment
    stop: Money


class Inputs(Wire):
    """The workflow key discriminates the input type, including for multi-intent jobs."""

    F01: AutopsyInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F02: StrategyInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F03: BehaviourInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F04: ClaimInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F05: GuardInput | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def supplied_inputs(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set
        ):
            raise ValueError("provide a typed input for each selected key")
        return self


class InvestigationCommand(Wire):
    question: Question | None = None
    workflows: Annotated[Array[Workflow], Field(min_length=1, max_length=5)] | None = None
    trade_ids: Selection | None = None
    instrument_id: Id | None = None
    as_of: Instant | None = None
    thread_id: Id | None = None
    inputs: Inputs | None = None

    @model_validator(mode="after")
    def context(self) -> Self:
        if not self.workflows and not self.question:
            raise ValueError("question or explicit workflows required")
        guard = self.inputs.F05 if self.inputs else None
        if (
            guard
            and guard.instrument_id
            and self.instrument_id
            and guard.instrument_id != self.instrument_id
        ):
            raise ValueError("conflicting F05 instrument references")
        if self.workflows:
            selected = set(self.workflows)
            if len(selected) != len(self.workflows):
                raise ValueError("duplicate workflow")
            if self.inputs and self.inputs.model_fields_set - selected:
                raise ValueError("inputs for unselected workflow")
            if (
                "F04" in selected
                and not self.question
                and not (
                    self.inputs
                    and self.inputs.F04
                    and (self.inputs.F04.claim or self.inputs.F04.claims)
                )
            ):
                raise ValueError("claim required")
            if "F05" in selected and not (guard and (self.instrument_id or guard.instrument_id)):
                raise ValueError("typed proposal required")
            # Resolve ambiguous references in the authorised context, never pick one here.
            if selected & {"F01", "F02"} and not (
                self.trade_ids
                or self.thread_id
                or self.question
                or (self.inputs and self.inputs.F02)
            ):
                raise ValueError("trade context required")
        return self


class InvestigationPath(Wire):
    id: Id


class Revision(Wire):
    investigation_id: Id
    revision: Positive


class Job(Revision):
    thread_id: Id
    trace_id: Id


class Accepted(Job):
    status: Literal["queued"]
    stream_url: Annotated[str, Field(pattern=r"^/api/v1/investigations/[A-Za-z0-9_-]+/events$")]

    @model_validator(mode="after")
    def same_stream(self) -> Self:
        if self.stream_url != f"/api/v1/investigations/{self.investigation_id}/events":
            raise ValueError("stream does not match investigation")
        return self


class CancelResult(Revision):
    status: TerminalStatus


class Clarification(Wire):
    field: Literal[
        "trade_id",
        "instrument_id",
        "instrument",
        "symbol",
        "as_of",
        "from_date",
        "to_date",
        "quantity",
        "entry",
        "stop",
        "segment",
        "claim",
        "workflow",
    ]
    question: Question


class Reply(Wire):
    expected_revision: Positive


class ReferenceReply(Reply):
    field: Literal["trade_id", "instrument_id", "instrument", "symbol"]
    value: Id


class DayReply(Reply):
    field: Literal["from_date", "to_date"]
    value: Day


class InstantReply(Reply):
    field: Literal["as_of"]
    value: Instant


class QuantityReply(Reply):
    field: Literal["quantity"]
    value: Positive


class PriceReply(Reply):
    field: Literal["entry", "stop"]
    value: Price


class SegmentReply(Reply):
    field: Literal["segment"]
    value: Segment


class ClaimReply(Reply):
    field: Literal["claim"]
    value: Question


class WorkflowReply(Reply):
    field: Literal["workflow"]
    value: Workflow


class ClarifyCommand(
    RootModel[
        Annotated[
            ReferenceReply
            | DayReply
            | InstantReply
            | QuantityReply
            | PriceReply
            | SegmentReply
            | ClaimReply
            | WorkflowReply,
            Field(discriminator="field"),
        ]
    ]
):
    pass


class State(Job):
    mode: Literal["offline_replay", "connected_evaluation"]
    as_of: Instant
    workflows: Annotated[Array[Workflow], Field(max_length=5)]

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(set(self.workflows)) != len(self.workflows):
            raise ValueError("duplicate workflow")
        return self


class Active(State):
    status: Literal["queued", "running"]
    current_stage: Text | None = None


class Paused(State):
    status: Literal["needs_clarification"]
    clarification: Clarification


class Failed(State):
    status: Literal["failed"]
    error: Error


class Cancelled(State):
    status: Literal["cancelled"]


class Plan(Wire):
    stop: Price | None
    max_risk: Price
    rule_version: Positive


class Bar(Wire):
    """Synthetic NSE candle. Source.at is bar close, not publication time."""

    exchange: Literal["NSE"]
    instrument_id: Id
    interval: Id
    adjustment_basis: Id
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Count

    @model_validator(mode="after")
    def range_valid(self) -> Self:
        if not all(
            Decimal(self.low) <= Decimal(price) <= Decimal(self.high)
            for price in (self.open, self.close)
        ):
            raise ValueError("open and close must lie within the candle range")
        return self


class Source(Wire):
    id: Id
    ref: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")]
    at: Instant
    available_at: Instant | None = None
    purpose: Literal["decision", "outcome"] | None = None
    details: Fill | Plan | Bar | None = None

    @model_validator(mode="after")
    def publication(self) -> Self:
        if isinstance(self.details, Bar) and (
            not self.available_at
            or datetime.fromisoformat(self.available_at) < datetime.fromisoformat(self.at)
        ):
            raise ValueError("bar requires availability at or after close")
        return self


class MonetaryFinding(Wire):
    kind: Id
    inr: Money
    evidence: References


class FindingNotice(Wire):
    kind: Id
    evidence: Array[Id]
    verdict: (
        Literal[
            "supported",
            "contradicted",
            "insufficient evidence",
            "conflicting evidence",
            "unverifiable",
            "pass",
            "violation",
            "unknown",
            "compliant",
            "incomplete",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def factual_support(self) -> Self:
        if not self.evidence and (
            self.kind in MONEY_KINDS
            or self.verdict
            not in {"insufficient evidence", "unverifiable", "unknown", "incomplete"}
        ):
            raise ValueError("factual finding requires evidence")
        return self


MONEY_KINDS = {"gross_pnl", "planned_risk", "limit_excess", "loss_beyond_plan"}


class Observation(FindingNotice):
    observed: Text | None

    @model_validator(mode="after")
    def supported(self) -> Self:
        if self.kind in MONEY_KINDS:
            raise ValueError("monetary finding requires INR")
        if self.observed is not None and not self.evidence:
            raise ValueError("observation requires evidence")
        return self


class _ReportEnvelope(State):
    status: Literal["completed", "partial"]
    findings: Array[MonetaryFinding | Observation]
    sources: Array[Source]
    limitations: Array[Text]

    @model_validator(mode="after")
    def references(self) -> Self:
        if self.status == "partial" and not self.limitations:
            raise ValueError("partial report must identify missing work")
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("duplicate source id")
        cutoff = datetime.fromisoformat(self.as_of)
        for s in self.sources:
            if any(datetime.fromisoformat(t) > cutoff for t in (s.at, s.available_at) if t):
                raise ValueError("source outside investigation cutoff")
            if isinstance(s.details, Fill) and datetime.fromisoformat(
                s.details.executed_at
            ) != datetime.fromisoformat(s.at):
                raise ValueError("fill and source time mismatch")
        sources = {source.id: source for source in self.sources}
        for finding in self.findings:
            _resolve(finding.evidence, sources)
        return self


class CompactReport(_ReportEnvelope):
    """Read-only compatibility for the API section 5 illustration. Never used by ROUTES."""

    status: Literal["completed"]

    @model_validator(mode="after")
    def compact(self) -> Self:
        facts = {f.kind: set(f.evidence) for f in self.findings if isinstance(f, MonetaryFinding)}
        if (
            set(self.workflows) != {"F01", "F02"}
            or set(facts) != MONEY_KINDS
            or len(self.findings) != len(facts)
        ):
            raise ValueError("typed results required for selected workflows")
        gross, planned = facts["gross_pnl"], facts["planned_risk"]
        if (
            len(gross) < 2
            or not (gross & planned)
            or not (planned - gross)
            or facts["limit_excess"] != planned
            or facts["loss_beyond_plan"] != gross | planned
        ):
            raise ValueError("incomplete monetary evidence")
        if len(self.sources) != 3 or any(s.details is not None for s in self.sources):
            raise ValueError("compatibility input accepts only the three compact source references")
        return self


class Report(_ReportEnvelope):
    """New producers always account for each selected workflow."""

    workflow_results: WorkflowResults

    @model_validator(mode="after")
    def validate_results(self) -> Self:
        self._sections(self.workflow_results, {s.id: s for s in self.sources})
        return self

    def _sections(self, results: WorkflowResults, sources: dict[str, Source]) -> None:
        if not self.workflows or set(self.workflows) != results.model_fields_set:
            raise ValueError("each selected workflow requires exactly one result")
        failed = False
        surviving = False
        for section in (results.F01, results.F02, results.F03, results.F04, results.F05):
            if isinstance(section, FailedSection):
                failed = True
            elif section is not None:
                surviving = True
                failed = failed or bool(section.failed_work)
        if (self.status == "partial") != failed or not surviving:
            raise ValueError("partial requires failed work and surviving results")

        # Keep assumptions in the typed F01 section, separate from actual
        # monetary findings and free-text observation projections.
        if any(f.kind.casefold().startswith("hypothetical") for f in self.findings):
            raise ValueError("hypothetical outcomes belong in the separate F01 section")
        autopsy = results.F01
        facts = {
            f.kind: f
            for f in self.findings
            if isinstance(f, MonetaryFinding) and f.kind in MONEY_KINDS
        }
        if len(facts) != sum(f.kind in MONEY_KINDS for f in self.findings):
            raise ValueError("duplicate core monetary finding")
        if isinstance(autopsy, Autopsy):
            plans = [source for source in self.sources if isinstance(source.details, Plan)]
            if (
                len(plans) == 1
                and isinstance(plans[0].details, Plan)
                and plans[0].details.stop is None
                and not isinstance(autopsy.planned_risk, Unavailable)
            ):
                raise ValueError("cannot use a missing stop")
            if (
                len(plans) == 1
                and isinstance(results.F02, Strategy)
                and not (results.F02.failed_work and not results.F02.assessments)
                and not any(
                    trade.trade_id == autopsy.trade_id
                    and any(
                        isinstance(r, RiskRule) and plans[0].id in r.evidence for r in trade.rules
                    )
                    for trade in results.F02.assessments
                )
            ):
                raise ValueError("active risk rule must be assessed against its plan")

            _validate_timeline(autopsy.timeline, sources)
            gross = facts.get("gross_pnl")
            if not gross or set(gross.evidence) != set(autopsy.timeline):
                raise ValueError("gross requires the fill timeline")
            for name, value in (
                ("gross_pnl", autopsy.gross_pnl),
                ("planned_risk", autopsy.planned_risk),
                ("loss_beyond_plan", autopsy.loss_beyond_plan),
            ):
                fact = facts.get(name)
                if (isinstance(value, Unavailable) and fact) or (
                    isinstance(value, str) and (not fact or Decimal(fact.inr) != Decimal(value))
                ):
                    raise ValueError("inconsistent autopsy amount")
            if isinstance(autopsy.hypothetical_sale, Hypothetical):
                _resolve(autopsy.hypothetical_sale.evidence, sources)
            if isinstance(autopsy.benchmark, Benchmark):
                _resolve(autopsy.benchmark.evidence, sources)
                _aligned_bars(autopsy.benchmark, sources)
        elif isinstance(autopsy, OpenTrade):
            _resolve(autopsy.evidence, sources)
        if isinstance(results.F02, Strategy):
            for trade in results.F02.assessments:
                if datetime.fromisoformat(trade.decision_at) > datetime.fromisoformat(self.as_of):
                    raise ValueError("future decision")
                for rule in trade.rules:
                    _resolve(rule.evidence, sources, trade.decision_at)
                    if isinstance(rule, RiskRule):
                        if (
                            rule.state == "unknown"
                            and len(results.F02.assessments) == 1
                            and facts.keys() & {"planned_risk", "limit_excess", "loss_beyond_plan"}
                        ):
                            raise ValueError("unknown risk cannot produce monetary findings")
                        for ref in rule.evidence:
                            plan = sources[ref].details
                            if isinstance(plan, Plan) and (
                                plan.rule_version != rule.rule_version
                                or Decimal(plan.max_risk) != Decimal(rule.threshold)
                                or (plan.stop is None and rule.state != "unknown")
                            ):
                                raise ValueError("risk assessment contradicts its plan")
                        if isinstance(autopsy, Autopsy) and trade.trade_id == autopsy.trade_id:
                            if isinstance(autopsy.planned_risk, Unavailable):
                                if rule.state != "unknown" or "limit_excess" in facts:
                                    raise ValueError("unavailable risk must stay unknown")
                            elif rule.observed is None or Decimal(rule.observed) != Decimal(
                                autopsy.planned_risk
                            ):
                                raise ValueError("risk differs across workflows")
                            excess = facts.get("limit_excess")
                            if excess and (
                                isinstance(rule.limit_excess, Unavailable)
                                or Decimal(excess.inr) != Decimal(rule.limit_excess)
                            ):
                                raise ValueError("inconsistent excess")
        if isinstance(results.F03, Behaviour):
            for comparison in results.F03.comparisons:
                _resolve(comparison.evidence, sources)
            for day in results.F03.frequency:
                _resolve(day.evidence, sources)
        if isinstance(results.F04, Claims):
            for claim in results.F04.claims:
                _resolve(claim.evidence, sources)
                if any(isinstance(sources[i].details, (Plan, Fill)) for i in claim.evidence):
                    raise ValueError("claim evidence must be market-only")
                if claim.source_at and not any(
                    datetime.fromisoformat(claim.source_at) == datetime.fromisoformat(sources[i].at)
                    for i in claim.evidence
                ):
                    raise ValueError("unreferenced claim time")
        if isinstance(results.F05, Guard):
            for check in results.F05.checks:
                _resolve(check.evidence, sources)


def _aligned_bars(benchmark: Benchmark, sources: dict[str, Source]) -> None:
    series: dict[str, set[datetime]] = {}
    dimensions: set[tuple[str, str]] = set()
    for key in benchmark.evidence:
        source = sources[key]
        if not isinstance(source.details, Bar):
            raise ValueError("benchmark comparisons require market bars")
        bar = source.details
        dimensions.add((bar.interval, bar.adjustment_basis))
        times = series.setdefault(bar.instrument_id, set())
        t = datetime.fromisoformat(source.at)
        if t in times:
            raise ValueError("duplicate bar instant")
        times.add(t)
    if len(series) != 2 or benchmark.instrument_id not in series or len(dimensions) != 1:
        raise ValueError("benchmark series must have comparable instrument, interval and basis")
    stock, index = series.values()
    if stock != index or len(stock) < 2:
        raise ValueError("benchmark returns require aligned opening and closing observations")


def _validate_timeline(refs: tuple[str, ...], sources: dict[str, Source]) -> None:
    """The full F01 timeline contains fills in execution order, never plan snapshots."""
    _resolve(refs, sources)
    fills: list[Fill] = []
    for ref in refs:
        fill = sources[ref].details
        if not isinstance(fill, Fill):
            raise ValueError("timeline requires fill details")
        if fills and datetime.fromisoformat(fill.executed_at) < datetime.fromisoformat(
            fills[-1].executed_at
        ):
            raise ValueError("timeline is out of order")
        fills.append(fill)
    if not fills or fills[0].side != "buy" or fills[-1].side != "sell":
        raise ValueError("closed trade requires both entry and exit")
    if len({f.fill_id for f in fills}) != len(fills):
        raise ValueError("duplicate timeline fill")


def _resolve(
    refs: tuple[str, ...], sources: dict[str, Source], decision_at: str | None = None
) -> None:
    if len(set(refs)) != len(refs) or not set(refs) <= sources.keys():
        raise ValueError("duplicate or unknown report citation")
    if decision_at:
        cutoff = datetime.fromisoformat(decision_at)
        for key in refs:
            source = sources[key]
            if source.purpose == "outcome" or any(
                datetime.fromisoformat(t) > cutoff for t in (source.at, source.available_at) if t
            ):
                raise ValueError("ineligible decision evidence")


class Investigation(
    RootModel[
        Annotated[Active | Paused | Failed | Cancelled | Report, Field(discriminator="status")]
    ]
):
    pass
