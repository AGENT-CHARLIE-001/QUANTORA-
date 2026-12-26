"""Investigation commands, lifecycle envelopes and report-local references."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, RootModel, model_validator

from .common import (
    MAX_LINES,
    MAX_RECORDS,
    Array,
    ByWorkflow,
    Count,
    DateRange,
    Day,
    Error,
    Id,
    Instant,
    Money,
    Omit,
    Positive,
    Price,
    Question,
    Segment,
    Text,
    Unique,
    Wire,
    Workflow,
    require_money,
    session_date,
)
from .portfolio import Fill, require_fill_totals
from .results import (
    Autopsy,
    Behaviour,
    Benchmark,
    Citations,
    Claims,
    FailedSection,
    Frequency,
    Guard,
    Hypothetical,
    Lines,
    OpenTrade,
    References,
    RiskAmount,
    RiskRule,
    Strategy,
    Unavailable,
    WorkflowResults,
)

TerminalStatus = Literal["completed", "partial", "failed", "cancelled"]
Selection = Annotated[Array[Id], Field(min_length=1, max_length=100)]


class AutopsyInput(Wire):
    benchmark: Omit[Id] = None
    hypothetical: Omit[bool] = None


class StrategyInput(DateRange):
    rule_id: Omit[Id] = None


class BehaviourInput(DateRange):
    segment: Omit[Segment] = None


class ClaimInput(Wire):
    claim: Omit[Question] = None
    symbol: Omit[Id] = None
    claims: Omit[Annotated[Array[Question], Field(min_length=1, max_length=5)]] = None

    @model_validator(mode="after")
    def single_form(self) -> Self:
        if self.claim and self.claims:
            raise ValueError("use one claim representation")
        return self


class GuardInput(Wire):
    instrument_id: Omit[Id] = None
    entry: Price
    quantity: Positive
    segment: Segment
    stop: Money

    @model_validator(mode="after")
    def value_fits(self) -> Self:
        require_money((self.quantity, self.entry))
        return self


class Inputs(ByWorkflow):
    """The workflow key discriminates the input type, including for multi-intent jobs."""

    F01: Omit[AutopsyInput] = None
    F02: Omit[StrategyInput] = None
    F03: Omit[BehaviourInput] = None
    F04: Omit[ClaimInput] = None
    F05: Omit[GuardInput] = None


class InvestigationCommand(Wire):
    question: Omit[Question] = None
    workflows: Omit[Annotated[Array[Workflow], Field(min_length=1, max_length=5), Unique()]] = None
    trade_ids: Omit[Selection] = None
    instrument_id: Omit[Id] = None
    as_of: Omit[Instant] = None
    thread_id: Omit[Id] = None
    inputs: Omit[Inputs] = None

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
    # Empty until a free-text question has been routed.
    workflows: Annotated[Array[Workflow], Field(max_length=5), Unique()]


class Active(State):
    status: Literal["queued", "running"]
    current_stage: Omit[Text] = None


class Paused(State):
    status: Literal["needs_clarification"]
    clarification: Clarification


class Failed(State):
    status: Literal["failed"]
    error: Error


class Cancelled(State):
    status: Literal["cancelled"]


class Plan(Wire):
    """The plan recorded for one trade at entry.

    Send trade_id whenever the report covers other trades. The plan of the F01 trade is the one
    its planned risk finding cites, or else the plan named for that trade. Only when no plan is
    named for it is an unnamed plan that no other F02 trade cites treated as its plan.
    """

    trade_id: Omit[Id] = None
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
    available_at: Omit[Instant] = None
    purpose: Omit[Literal["decision", "outcome"]] = None
    details: Omit[Fill | Plan | Bar] = None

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
    evidence: Citations
    verdict: Omit[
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
    ] = None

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
    findings: Annotated[Array[MonetaryFinding | Observation], Field(max_length=MAX_LINES)]
    sources: Annotated[Array[Source], Field(max_length=MAX_RECORDS)]
    limitations: Lines

    @model_validator(mode="after")
    def references(self) -> Self:
        if self.status == "partial" and not self.limitations:
            raise ValueError("partial report must identify missing work")
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("duplicate source id")
        plans = [s.details for s in self.sources if isinstance(s.details, Plan)]
        owners = [plan.trade_id for plan in plans if plan.trade_id]
        if len(set(owners)) != len(owners):
            raise ValueError("a trade has only one recorded plan")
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
    workflows: Annotated[Array[Workflow], Field(min_length=2, max_length=2), Unique()]
    findings: Annotated[Array[MonetaryFinding | Observation], Field(min_length=4, max_length=4)]
    sources: Annotated[Array[Source], Field(min_length=3, max_length=3)]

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
        if any(s.details is not None for s in self.sources):
            raise ValueError("compatibility input accepts only the three compact source references")
        return self


class Report(_ReportEnvelope):
    """New producers always account for each selected workflow."""

    workflows: Annotated[Array[Workflow], Field(min_length=1, max_length=5), Unique()]
    workflow_results: WorkflowResults

    @model_validator(mode="after")
    def validate_results(self) -> Self:
        self._sections(self.workflow_results, {s.id: s for s in self.sources})
        return self

    def _sections(self, results: WorkflowResults, sources: dict[str, Source]) -> None:
        if set(self.workflows) != results.model_fields_set:
            raise ValueError("each selected workflow requires exactly one result")
        failed = False
        surviving = False
        for section in (results.F01, results.F02, results.F03, results.F04, results.F05):
            if isinstance(section, FailedSection):
                failed = True
            elif section is not None:
                surviving = surviving or section.useful()
                failed = failed or section.incomplete()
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
        for fact in facts.values():
            if not any(
                Decimal(fact.inr) == Decimal(amount) and (cited is None or cited & {*fact.evidence})
                for amount, cited in _typed_amounts(results, fact.kind)
            ):
                raise ValueError("core amount without an equal typed result")
        if isinstance(autopsy, Autopsy):
            _validate_timeline(autopsy.timeline, sources)
            gross = facts.get("gross_pnl")
            if not gross or set(gross.evidence) != set(autopsy.timeline):
                raise ValueError("gross requires the fill timeline")
            for name in ("planned_risk", "loss_beyond_plan"):
                if isinstance(getattr(autopsy, name), str) and name not in facts:
                    raise ValueError("autopsy amount without its finding")
            if isinstance(autopsy.hypothetical_sale, Hypothetical):
                _resolve(autopsy.hypothetical_sale.evidence, sources)
            if isinstance(autopsy.benchmark, Benchmark):
                _resolve(autopsy.benchmark.evidence, sources)
                _aligned_bars(autopsy.benchmark, sources)
            _plan_obligations(autopsy, results.F02, facts, sources)
        elif isinstance(autopsy, OpenTrade):
            _resolve(autopsy.evidence, sources)
        if isinstance(results.F02, Strategy):
            for trade in results.F02.assessments:
                if not _in_range(results.F02, trade.decision_at):
                    raise ValueError("assessed trade is outside the stated range")
                if datetime.fromisoformat(trade.decision_at) > datetime.fromisoformat(self.as_of):
                    raise ValueError("future decision")
                for rule in trade.rules:
                    _resolve(rule.evidence, sources, trade.decision_at)
                    for ref in rule.evidence:
                        plan = sources[ref].details
                        if isinstance(plan, Plan) and plan.trade_id not in (None, trade.trade_id):
                            raise ValueError("rule cites the plan of another trade")
                    if isinstance(rule, RiskRule):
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
                                if rule.state != "unknown":
                                    raise ValueError("unavailable risk must stay unknown")
                            elif rule.observed is None or Decimal(rule.observed) != Decimal(
                                autopsy.planned_risk
                            ):
                                raise ValueError("risk differs across workflows")
        if isinstance(results.F03, Behaviour):
            for comparison in results.F03.comparisons:
                _resolve(comparison.evidence, sources)
            for day in results.F03.frequency:
                _resolve(day.evidence, sources)
                _count_orders(day, sources)
                if day.check:
                    _resolve(day.check.evidence, sources)
                    opens = day.check.session_opens_at
                    if (
                        day.check.rule_version
                        and opens
                        and day.check.evidence
                        and not any(_visible(sources[ref], opens) for ref in day.check.evidence)
                    ):
                        raise ValueError("cited rule was not available when the session opened")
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


def _typed_amounts(results: WorkflowResults, kind: str) -> list[tuple[str, set[str] | None]]:
    """Typed values a core finding may repeat, with the citations it must share, if any.

    A finding names no trade. An F02 or F05 amount is tied to its rule by a common citation.
    F01 citations are checked against its timeline and plan instead.
    """
    autopsy, strategy, proposal = results.F01, results.F02, results.F05
    if isinstance(autopsy, Autopsy) and kind != "limit_excess":
        amount = getattr(autopsy, kind)
        return [(amount, None)] if isinstance(amount, str) else []
    if kind not in {"planned_risk", "limit_excess"}:
        return []
    # Each row holds planned risk, excess and citations.
    rows: list[tuple[str | None, str | Unavailable | None, tuple[str, ...]]] = []
    if isinstance(strategy, Strategy):
        risks = [(t.trade_id, x) for t in strategy.assessments for x in t.rules]
        # Beside F01 the finding describes the F01 trade when F02 checked its risk too.
        own = autopsy.trade_id if isinstance(autopsy, Autopsy) else None
        if any(trade == own and isinstance(x, RiskRule) for trade, x in risks):
            risks = [(trade, x) for trade, x in risks if trade == own]
        rows = [
            (x.observed, x.limit_excess, x.evidence) for _, x in risks if isinstance(x, RiskRule)
        ]
    elif isinstance(proposal, Guard) and autopsy is None and strategy is None:
        # Beside F01 or F02 these kinds describe recorded trades, never the proposal.
        rows = [
            (x.actual, proposal.limit_excess, x.evidence)
            for x in proposal.checks
            if isinstance(x, RiskAmount) and x.rule == "planned_risk"
        ]
    values = [(risk if kind == "planned_risk" else excess, cited) for risk, excess, cited in rows]
    return [(amount, set(cited)) for amount, cited in values if isinstance(amount, str)]


def _in_range(strategy: Strategy, instant: str) -> bool:
    session = session_date(instant)
    return (strategy.from_date or session) <= session <= (strategy.to_date or session)


def _plan_obligations(
    autopsy: Autopsy,
    strategy: Strategy | FailedSection | None,
    facts: dict[str, MonetaryFinding],
    sources: dict[str, Source],
) -> None:
    """Bind the F01 trade to its own plan, then require F02 to account for that trade."""
    plans = {key: s.details for key, s in sources.items() if isinstance(s.details, Plan)}
    assessments = strategy.assessments if isinstance(strategy, Strategy) else ()
    # A trade has one plan. A named owner settles which it is. Without one, a plan cited for
    # another trade is not this trade's plan, and any other plan is assumed to be.
    named_own = {key for key, plan in plans.items() if plan.trade_id == autopsy.trade_id}
    foreign = {key for key, plan in plans.items() if plan.trade_id or named_own} - named_own
    foreign |= {
        ref
        for trade in assessments
        if trade.trade_id != autopsy.trade_id
        for rule in trade.rules
        for ref in rule.evidence
    }
    risk = facts.get("planned_risk")
    cited = plans.keys() & set(risk.evidence if risk else ())
    if cited & foreign:
        raise ValueError("planned risk cites the plan of another trade")
    own = cited or plans.keys() - foreign
    if risk and plans and (not own or (not cited and len(own) > 1)):
        raise ValueError("planned risk must cite its plan")
    if risk and any(plans[key].stop is None for key in own):
        raise ValueError("cannot use a missing stop")
    if not isinstance(strategy, Strategy):
        return
    assessed = next((t for t in assessments if t.trade_id == autopsy.trade_id), None)
    named = next((t for t in strategy.unassessed if t.trade_id == autopsy.trade_id), None)
    if _in_range(strategy, sources[autopsy.timeline[0]].at) != bool(assessed or named):
        raise ValueError("F02 must account for the F01 trade exactly when it is eligible")
    if not own:
        return
    if named and named.outcome == "no_applicable_rule":
        raise ValueError("a recorded plan always has an applicable risk limit")
    if assessed and not any(
        isinstance(r, RiskRule) and own & set(r.evidence) for r in assessed.rules
    ):
        raise ValueError("active risk rule must be assessed against its plan")


def _count_orders(day: Frequency, sources: dict[str, Source]) -> None:
    """Itemised entry fills support the count by order, so partial fills count once."""
    fills = [sources[ref].details for ref in day.evidence]
    if any(isinstance(f, Fill) and session_date(f.executed_at) != day.session for f in fills):
        raise ValueError("cited fill belongs to another session")
    orders = {fill.order_id for fill in fills if isinstance(fill, Fill) and fill.side == "buy"}
    itemised = all(isinstance(fill, Fill) for fill in fills)
    if len(orders) > day.entries or (itemised and len(orders) != day.entries):
        raise ValueError("daily entries must count orders, not fills")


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
    require_fill_totals(fills)


def _resolve(
    refs: tuple[str, ...], sources: dict[str, Source], decision_at: str | None = None
) -> None:
    if len(set(refs)) != len(refs) or not set(refs) <= sources.keys():
        raise ValueError("duplicate or unknown report citation")
    if decision_at:
        for key in refs:
            if sources[key].purpose == "outcome" or not _visible(sources[key], decision_at):
                raise ValueError("ineligible decision evidence")


def _visible(source: Source, instant: str) -> bool:
    cutoff = datetime.fromisoformat(instant)
    return all(datetime.fromisoformat(t) <= cutoff for t in (source.at, source.available_at) if t)


class Investigation(
    RootModel[
        Annotated[Active | Paused | Failed | Cancelled | Report, Field(discriminator="status")]
    ]
):
    pass
