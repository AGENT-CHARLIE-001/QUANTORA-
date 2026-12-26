"""Read-only workflow outcomes for the report envelope. No execution capabilities."""

from bisect import bisect_right
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .common import (
    MAX_LINES,
    MAX_RECORDS,
    Array,
    ByWorkflow,
    Count,
    DateRange,
    Day,
    Id,
    Instant,
    Money,
    NonNegativeMoney,
    Omit,
    Positive,
    Price,
    Text,
    Unique,
    Wire,
    session_date,
)
from .paper import (
    ENTRY_RULES,
    MAX_CHECKS,
    AmountCheck,
    CountCheck,
    PositionBlock,
    validate_stop_dependencies,
)

# Citations resolve to distinct sources in the same report.
Citations = Annotated[Array[Id], Field(max_length=MAX_RECORDS), Unique()]
References = Annotated[Array[Id], Field(min_length=1, max_length=MAX_RECORDS), Unique()]
Lines = Annotated[Array[Text], Field(max_length=MAX_LINES)]


class Unavailable(Wire):
    state: Literal["unavailable"]
    reason: Text


class FailedSection(Wire):
    status: Literal["failed"]
    reason: Text


class Result(Wire):
    # Required work that failed within an otherwise useful section. An unknown
    # verdict after successful checking does not belong in this list.
    failed_work: Lines = ()

    def incomplete(self) -> bool:
        return bool(self.failed_work)

    def useful(self) -> bool:
        """Whether a verified result survives any failed work."""
        return True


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
    benchmark: Omit[Benchmark | Unavailable] = None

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
    reason: Omit[Text] = None


class RiskRule(Rule):
    rule: Literal["planned_risk"]
    observed: Money | None
    threshold: Price
    limit_excess: NonNegativeMoney | Unavailable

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


class Unassessed(Wire):
    """An eligible trade without an assessment.

    no_applicable_rule: the lookup succeeded and no rule was active at entry.
    lookup_failed: the trade, its rules or its plan could not be read, so the section is incomplete.
    """

    trade_id: Id
    outcome: Literal["no_applicable_rule", "lookup_failed"]
    reason: Text


class Strategy(Result, DateRange):
    """One outcome for every eligible trade, in assessments or in unassessed, never both.

    Coverage is assessed / eligible, where assessed means pass or violation and eligible means
    every trade in both lists. Compliance is passes / assessed. A zero denominator is unavailable.
    from_date and to_date give the applied entry-session range, when F02 had one. Trades outside
    it are not eligible and are not listed.
    """

    assessments: Annotated[Array[TradeAssessment], Field(max_length=100)]
    unassessed: Annotated[Array[Unassessed], Field(max_length=100)] = ()
    compliance: Fraction | Unavailable
    coverage: Fraction | Unavailable

    @model_validator(mode="after")
    def counts(self) -> Self:
        trades = [t.trade_id for t in self.assessments] + [t.trade_id for t in self.unassessed]
        eligible = len(trades)
        if len(set(trades)) != eligible or eligible > 100:
            raise ValueError("each of up to 100 eligible trades has exactly one outcome")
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

    def incomplete(self) -> bool:
        return super().incomplete() or any(t.outcome == "lookup_failed" for t in self.unassessed)

    def useful(self) -> bool:
        checked = any(t.outcome == "no_applicable_rule" for t in self.unassessed)
        return bool(self.assessments) or checked or not self.incomplete()


class Group(Wire):
    count: Count
    median: Money | None


class Comparison(Wire):
    metric: Literal["holding_seconds", "next_entry_inr"]
    after_win: Group
    after_loss: Group
    sample: Literal["sufficient", "insufficient"]
    difference_pct: Money | Unavailable
    evidence: Citations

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


class FrequencyCheck(Wire):
    """The daily entry limit in force for one session. The limit is inclusive.

    The version effective when the session opened judges the whole session, even if another
    version takes effect during it.
    """

    state: Literal["pass", "violation", "unknown"]
    observed: Count | None
    threshold: Positive | None
    rule_version: Positive | None
    rule_effective_at: Instant | None
    session_opens_at: Instant | None
    evidence: Citations
    reason: Omit[Text] = None

    @model_validator(mode="after")
    def verdict(self) -> Self:
        rule = (self.threshold, self.rule_version, self.rule_effective_at)
        if None in rule and any(value is not None for value in rule):
            raise ValueError("a limit, its version and its effective time are known together")
        if (
            self.rule_effective_at
            and self.session_opens_at
            and datetime.fromisoformat(self.rule_effective_at)
            > datetime.fromisoformat(self.session_opens_at)
        ):
            raise ValueError("the rule was not effective when the session opened")
        if self.observed is None or self.threshold is None or self.session_opens_at is None:
            if self.state != "unknown" or not self.reason:
                raise ValueError("explain an unknown entry limit check")
            return self
        if self.state != ("violation" if self.observed > self.threshold else "pass"):
            raise ValueError("frequency state contradicts the inclusive limit")
        if not self.evidence:
            raise ValueError("frequency decision requires the cited rule")
        return self


class Frequency(Wire):
    """Entry orders in one session. Several fills of one order count once."""

    session: Day
    entries: Count
    evidence: References
    check: Omit[FrequencyCheck] = Field(
        default=None,
        description="Omitted only when no entry limit applied to the session. A limit that could "
        "not be read is a check with state unknown. On the day a rule takes effect, a report without "
        "the check cannot be shown to be wrong, because it carries no opening time.",
    )

    @model_validator(mode="after")
    def same_count(self) -> Self:
        if self.check and self.check.observed not in (None, self.entries):
            raise ValueError("the check must use the reported entry count")
        opens = self.check and self.check.session_opens_at
        if opens and session_date(opens) != self.session:
            raise ValueError("the opening time belongs to another session")
        return self


class Behaviour(Result):
    from_date: Day
    to_date: Day
    excluded: Count
    comparisons: Annotated[Array[Comparison], Field(max_length=2)]
    frequency: Annotated[Array[Frequency], Field(max_length=MAX_LINES)]
    sample_limitations: Lines

    @model_validator(mode="after")
    def window(self) -> Self:
        if self.from_date > self.to_date or any(
            not self.from_date <= f.session <= self.to_date for f in self.frequency
        ):
            raise ValueError("invalid observation window")
        if not self.comparisons and not self.frequency and not self.sample_limitations:
            raise ValueError("explain an empty sample")
        if len({f.session for f in self.frequency}) != len(self.frequency):
            raise ValueError("report each session once")
        return self

    @model_validator(mode="after")
    def rule_history(self) -> Self:
        """The rows together must agree on which version applied to each session."""
        versions: dict[int, tuple[datetime, int]] = {}
        for check in (f.check for f in self.frequency):
            if check and check.rule_version and check.rule_effective_at and check.threshold:
                terms = (datetime.fromisoformat(check.rule_effective_at), check.threshold)
                if versions.setdefault(check.rule_version, terms) != terms:
                    raise ValueError("one rule version has one limit and effective time")
        effective = sorted(at for at, _ in versions.values())
        for day in self.frequency:
            if day.check is None:
                # A complete rule set always limits entries, so a later session has a limit too.
                if effective and session_date(effective[0].isoformat()) < day.session:
                    raise ValueError("a known entry limit applied to this session")
            elif day.check.rule_effective_at and day.check.session_opens_at:
                opens = datetime.fromisoformat(day.check.session_opens_at)
                if effective[bisect_right(effective, opens) - 1] != datetime.fromisoformat(
                    day.check.rule_effective_at
                ):
                    raise ValueError("a later version was effective when the session opened")
        return self


class Claim(Wire):
    original: Text
    interpretation: Text
    observed: Text | None
    source_at: Instant | None
    verdict: Literal[
        "supported", "contradicted", "insufficient evidence", "conflicting evidence", "unverifiable"
    ]
    evidence: Citations
    absence_reason: Omit[Text] = None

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
    evidence: Citations


class RiskCount(CountCheck):
    evidence: Citations


class RiskPosition(PositionBlock):
    evidence: References


RiskCheck = Annotated[RiskAmount | RiskCount | RiskPosition, Field(discriminator="rule")]


class Guard(Result):
    status: Literal["compliant", "violation", "incomplete"]
    rule_version: Positive | None
    checks: Annotated[Array[RiskCheck], Field(min_length=1, max_length=MAX_CHECKS)]
    # F05 excess belongs to this proposal, independent of F02 historical excess.
    limit_excess: Omit[NonNegativeMoney | Unavailable] = None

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


class WorkflowResults(ByWorkflow):
    F01: Omit[Autopsy | OpenTrade | FailedSection] = None
    F02: Omit[Strategy | FailedSection] = None
    F03: Omit[Behaviour | FailedSection] = None
    F04: Omit[Claims | FailedSection] = None
    F05: Omit[Guard | FailedSection] = None
