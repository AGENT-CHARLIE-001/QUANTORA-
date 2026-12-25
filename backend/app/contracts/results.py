"""Read-only workflow outcomes for the report envelope. No execution capabilities."""

from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .common import Array, Count, Day, Id, Instant, Money, Positive, Price, Text, Wire
from .paper import ENTRY_RULES, AmountCheck, CountCheck, PositionBlock, validate_stop_dependencies

References = Annotated[Array[Id], Field(min_length=1)]


class Unavailable(Wire):
    state: Literal["unavailable"]
    reason: Text


class FailedSection(Wire):
    status: Literal["failed"]
    reason: Text


class Result(Wire):
    # Required work that failed within an otherwise useful section. An unknown
    # verdict after successful checking does not belong in this list.
    failed_work: Array[Text] = ()


class NotRequested(Wire):
    state: Literal["not_requested"]


class Hypothetical(Wire):
    assumed_exit: Price
    gross_pnl: Money
    execution_uncertainty: Text
    evidence: References


class Benchmark(Wire):
    instrument_id: Id
    stock_return_pct: Money
    benchmark_return_pct: Money
    evidence: References


class Autopsy(Result):
    trade_id: Id
    timeline: References
    gross_pnl: Money
    planned_risk: Money | Unavailable
    loss_beyond_plan: Money | Unavailable
    hypothetical_sale: Hypothetical | Unavailable | NotRequested
    benchmark: Benchmark | Unavailable | None = None

    @model_validator(mode="after")
    def plan_dependencies(self) -> Self:
        if isinstance(self.planned_risk, Unavailable) and (
            isinstance(self.loss_beyond_plan, str)
            or isinstance(self.hypothetical_sale, Hypothetical)
        ):
            raise ValueError("unavailable plan cannot yield a loss comparison or stop sale")
        return self


class OpenTrade(Result):
    trade_id: Id
    open_quantity: Positive
    reason: Text
    evidence: References


class Fraction(Wire):
    numerator: Count
    denominator: Positive


class Rule(Wire):
    state: Literal["pass", "violation", "unknown"]
    rule_version: Positive
    evidence: References
    reason: Text | None = None


class RiskRule(Rule):
    rule: Literal["planned_risk"]
    observed: Money | None
    threshold: Price
    limit_excess: Money | Unavailable

    @model_validator(mode="after")
    def known_excess(self) -> Self:
        if self.state == "unknown":
            if self.observed is not None or not isinstance(self.limit_excess, Unavailable):
                raise ValueError("unknown risk requires an unavailable excess")
            return self
        if self.observed is None or isinstance(self.limit_excess, Unavailable):
            raise ValueError("assessed risk requires both amounts")
        with localcontext() as ctx:
            ctx.prec = 28
            difference = Decimal(self.observed) - Decimal(self.threshold)
            if (self.state == "violation") != (difference > 0) or Decimal(self.limit_excess) != max(
                Decimal(0), difference
            ):
                raise ValueError("risk state or excess inconsistent with the stated limit")
        return self


Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class TimeRule(Rule):
    rule: Literal["earliest_entry_ist"]
    observed: Clock | None
    threshold: Clock


class MovingAverageRule(Rule):
    rule: Literal["above_sma20"]
    observed: Price | None
    threshold: Price | None


StrategyRule = Annotated[RiskRule | TimeRule | MovingAverageRule, Field(discriminator="rule")]


class TradeAssessment(Wire):
    trade_id: Id
    decision_at: Instant
    state: Literal["pass", "violation", "unknown"]
    rules: Annotated[Array[StrategyRule], Field(min_length=1, max_length=3)]

    @model_validator(mode="after")
    def consistent_rules(self) -> Self:
        if len({r.rule for r in self.rules}) != len(self.rules):
            raise ValueError("duplicate strategy rule")
        for rule in self.rules:
            missing = rule.observed is None or rule.threshold is None
            if missing != (rule.state == "unknown") or (missing and not rule.reason):
                raise ValueError(
                    "explain unknown checks and supply both values for assessed checks"
                )
        states = {r.state for r in self.rules}
        expected = (
            "violation" if "violation" in states else "unknown" if "unknown" in states else "pass"
        )
        if self.state != expected:
            raise ValueError("inconsistent trade assessment")
        return self


class Strategy(Result):
    assessments: Annotated[Array[TradeAssessment], Field(max_length=100)]
    compliance: Fraction | Unavailable
    coverage: Fraction | Unavailable

    @model_validator(mode="after")
    def counts(self) -> Self:
        eligible = len(self.assessments)
        if len({a.trade_id for a in self.assessments}) != eligible:
            raise ValueError("duplicate trade assessment")
        assessed = sum(a.state != "unknown" for a in self.assessments)
        passes = sum(a.state == "pass" for a in self.assessments)
        for metric, n, d in (
            (self.coverage, assessed, eligible),
            (self.compliance, passes, assessed),
        ):
            if d == 0:
                if not isinstance(metric, Unavailable):
                    raise ValueError("zero denominator must be unavailable")
            elif not isinstance(metric, Fraction) or (metric.numerator, metric.denominator) != (
                n,
                d,
            ):
                raise ValueError("inconsistent assessment counts")
        return self


class Group(Wire):
    count: Count
    median: Money | None


class Comparison(Wire):
    metric: Literal["holding_seconds", "next_entry_inr"]
    after_win: Group
    after_loss: Group
    sample: Literal["sufficient", "insufficient"]
    difference_pct: Money | Unavailable
    evidence: Array[Id]

    @model_validator(mode="after")
    def samples(self) -> Self:
        groups = (self.after_win, self.after_loss)
        enough = all(g.count >= 5 for g in groups)
        if enough != (self.sample == "sufficient"):
            raise ValueError("sample threshold is five per group")
        if any(g.count for g in groups) and not self.evidence:
            raise ValueError("group data requires evidence")
        if any((g.count == 0) != (g.median is None) for g in groups):
            raise ValueError("median requires observations")
        if isinstance(self.difference_pct, str) and (
            not enough or not self.after_win.median or not Decimal(self.after_win.median)
        ):
            raise ValueError("unsupported comparison")
        return self


class Frequency(Wire):
    session: Day
    entries: Count
    evidence: References


class Behaviour(Result):
    from_date: Day
    to_date: Day
    excluded: Count
    comparisons: Annotated[Array[Comparison], Field(max_length=2)]
    frequency: Array[Frequency]
    sample_limitations: Array[Text]

    @model_validator(mode="after")
    def window(self) -> Self:
        if self.from_date > self.to_date or any(
            not self.from_date <= f.session <= self.to_date for f in self.frequency
        ):
            raise ValueError("invalid observation window")
        if not self.comparisons and not self.frequency and not self.sample_limitations:
            raise ValueError("explain an empty sample")
        return self


class Claim(Wire):
    original: Text
    interpretation: Text
    observed: Text | None
    source_at: Instant | None
    verdict: Literal[
        "supported", "contradicted", "insufficient evidence", "conflicting evidence", "unverifiable"
    ]
    evidence: Array[Id]
    absence_reason: Text | None = None

    @model_validator(mode="after")
    def support(self) -> Self:
        if self.verdict in {"supported", "contradicted"} and self.observed is None:
            raise ValueError("factual verdict requires observation")
        if self.verdict == "conflicting evidence" and len(set(self.evidence)) < 2:
            raise ValueError("retain both conflicting sources")
        if self.observed is not None and (not self.evidence or not self.source_at):
            raise ValueError("uncited observation")
        if self.observed is None and not self.absence_reason:
            raise ValueError("explain unavailable observations")
        return self


class Claims(Result):
    claims: Annotated[Array[Claim], Field(min_length=1, max_length=5)]


class RiskAmount(AmountCheck):
    evidence: Array[Id]


class RiskCount(CountCheck):
    evidence: Array[Id]


class RiskPosition(PositionBlock):
    evidence: References


RiskCheck = Annotated[RiskAmount | RiskCount | RiskPosition, Field(discriminator="rule")]


class Guard(Result):
    status: Literal["compliant", "violation", "incomplete"]
    rule_version: Positive | None
    checks: Annotated[Array[RiskCheck], Field(min_length=1)]
    # F05 excess belongs to this proposal, independent of F02 historical excess.
    limit_excess: Money | Unavailable | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def risk_checks(self) -> Self:
        rules = {c.rule for c in self.checks}
        if (
            not ENTRY_RULES <= rules
            or rules & {"quantity", "fill_price"}
            or len(rules) != len(self.checks)
        ):
            raise ValueError("report every entry risk check exactly once")
        validate_stop_dependencies(self.checks)
        for check in self.checks:
            if (
                isinstance(check, RiskAmount)
                and check.rule == "planned_risk"
                and self.limit_excess is not None
            ):
                if check.state == "unknown":
                    if not isinstance(self.limit_excess, Unavailable):
                        raise ValueError("unavailable proposal risk cannot yield excess")
                elif check.actual is not None and check.threshold is not None:
                    with localcontext() as ctx:
                        ctx.prec = 28
                        excess = max(Decimal(0), Decimal(check.actual) - Decimal(check.threshold))
                        if (
                            isinstance(self.limit_excess, Unavailable)
                            or Decimal(self.limit_excess) != excess
                        ):
                            raise ValueError("proposal excess contradicts planned risk")
            if check.actual is not None and not check.evidence:
                raise ValueError("observed amount requires evidence")
            if check.state != "unknown" and (
                check.actual is None or check.threshold is None or not check.evidence
            ):
                raise ValueError("risk decision requires cited values")
        states = {c.state for c in self.checks}
        incomplete = "unknown" in states or self.rule_version is None
        expected = (
            "violation" if "violation" in states else "incomplete" if incomplete else "compliant"
        )
        if self.status != expected:
            raise ValueError("inconsistent risk assessment")
        return self


class WorkflowResults(Wire):
    F01: Autopsy | OpenTrade | FailedSection | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    F02: Strategy | FailedSection | None = Field(default=None, exclude_if=lambda v: v is None)
    F03: Behaviour | FailedSection | None = Field(default=None, exclude_if=lambda v: v is None)
    F04: Claims | FailedSection | None = Field(default=None, exclude_if=lambda v: v is None)
    F05: Guard | FailedSection | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def not_null(self) -> Self:
        if any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("a workflow result cannot be null")
        return self
