"""F02 · Which entry rules a trade followed, judged only on what was visible at entry."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.contracts.common import IST, Array, Id, Wire
from app.contracts.investigations import Bar, Plan, Source
from app.contracts.results import (
    Fraction,
    MovingAverageRule,
    RiskRule,
    Strategy,
    TimeRule,
    TradeAssessment,
    Unassessed,
    Unavailable,
)
from app.modules.analytics.amounts import RecordError, distinct, exact, shown, visible
from app.modules.analytics.position import (
    LATE_PLAN,
    NO_STOP,
    Position,
    executed,
    plan_at_entry,
    planned_risk,
    read_cited,
)
from app.modules.rules.versions import CitedRule, effective_rule

PERIOD = 20
LATER_PURCHASES = "Later purchases exist. Only the first fill counts for this rule."


class StrategyTrade(Wire):
    """One eligible closed trade. bars may hold more than the rule needs, from one stored series."""

    trade_id: Id
    instrument_id: Id
    fills: Array[Source]
    plan: Source | None
    bars: Array[Source] = ()


@exact
def evaluate_strategy(
    trades: Sequence[StrategyTrade],
    rules: Sequence[CitedRule],
    *,
    as_of: str,
    lookup_failures: Sequence[Unassessed] = (),
) -> Strategy:
    """One outcome for every trade entered by as_of. The caller applies any date range before.

    Anything not visible at as_of is ignored. A trade whose fills all come later is left out.
    Leave out a trade that has no fill by as_of. An empty list means that the fills could not be
    read.

    rules holds every version of the account that a plan names or that was effective at an entry.
    A trade that is not closed at as_of, or with an entry fill that became available only after its
    decision_at, is a failed lookup. The report contract refuses such a fill as evidence.
    Pass a trade whose fills, plan, rules or bars could not be read as a lookup failure instead.
    """
    cutoff = datetime.fromisoformat(as_of)
    assessments: list[TradeAssessment] = []
    unassessed = list(lookup_failures)
    rules = [cited for cited in rules if visible(cited.source, cutoff)]
    for trade in trades:
        fills = tuple(source for source in trade.fills if visible(source, cutoff))
        if trade.fills and not fills:
            continue
        plan = trade.plan if trade.plan and visible(trade.plan, cutoff) else None
        bars = tuple(source for source in trade.bars if visible(source, cutoff))
        known = trade.model_copy(update={"fills": fills, "plan": plan, "bars": bars})
        try:
            outcome = _assess(known, rules)
        except RecordError as error:
            outcome = Unassessed(
                trade_id=trade.trade_id, outcome="lookup_failed", reason=str(error)
            )
        if isinstance(outcome, Unassessed):
            unassessed.append(outcome)
        else:
            assessments.append(outcome)
    assessed = sum(item.state != "unknown" for item in assessments)
    passed = sum(item.state == "pass" for item in assessments)
    return Strategy(
        assessments=tuple(assessments),
        unassessed=tuple(unassessed),
        compliance=_fraction(passed, assessed, "No assessed trades."),
        coverage=_fraction(assessed, len(assessments) + len(unassessed), "No eligible trades."),
    )


def _fraction(numerator: int, denominator: int, empty: str) -> Fraction | Unavailable:
    if not denominator:
        return Unavailable(state="unavailable", reason=empty)
    return Fraction(numerator=numerator, denominator=denominator)


def _assess(trade: StrategyTrade, rules: Sequence[CitedRule]) -> TradeAssessment | Unassessed:
    position, cited = read_cited(trade.fills)
    if position.bought != position.sold:
        raise RecordError("The trade is not closed.")
    decision = position.buys[-1]
    entries = {cited[fill.fill_id] for fill in position.buys}
    if not all(visible(s, executed(decision)) for s in trade.fills if s.id in entries):
        raise RecordError("An entry fill became available only after the entry decision.")
    first = position.buys[0]
    entry = executed(first)
    plan = plan_at_entry(trade.trade_id, trade.plan, entry)
    if plan is None:
        rule = effective_rule(rules, entry)
        if rule is None:
            return Unassessed(
                trade_id=trade.trade_id,
                outcome="no_applicable_rule",
                reason="No rule version was effective at entry.",
            )
    else:
        # The plan froze its version, so a rule edited later cannot change this result.
        rule = effective_rule(rules, entry, plan.rule_version)
        if rule is None:
            given = any(cited.rule.version == plan.rule_version for cited in rules)
            problem = "was not in force and known at entry" if given else "could not be read"
            raise RecordError(f"Rule version {plan.rule_version} of the plan {problem}.")
        if Decimal(plan.max_risk) != Decimal(rule.rule.config.max_risk):
            raise RecordError("The plan and its rule version state different risk limits.")
    found: list[Any] = [
        _risk_rule(trade.plan, plan, position, cited, rule),
        _time_rule(position, cited, rule),
    ]
    if rule.rule.config.require_above_sma20:
        found.append(_average_rule(trade, position, cited, rule))
    states = {item.state for item in found}
    return TradeAssessment(
        trade_id=trade.trade_id,
        decision_at=decision.executed_at,
        state="violation"
        if "violation" in states
        else "unknown"
        if "unknown" in states
        else "pass",
        rules=tuple(found),
    )


def _risk_rule(
    source: Source | None,
    plan: Plan | None,
    position: Position,
    cited: dict[str, str],
    rule: CitedRule,
) -> RiskRule:
    """source is the plan as read. plan is empty when that was too late to be in force."""
    limit = rule.rule.config.max_risk
    if plan is None:
        risk: Decimal | str = LATE_PLAN if source else NO_STOP
    elif plan.stop is None:
        risk = NO_STOP
    else:
        risk = planned_risk(position, plan.stop)
    basis = source.id if source and plan else rule.source.id
    known: dict[str, Any] = {
        "rule": "planned_risk",
        "rule_version": rule.rule.version,
        "threshold": limit,
        "evidence": distinct(*(cited[fill.fill_id] for fill in position.buys), basis),
    }
    if isinstance(risk, str):
        unknown = Unavailable(state="unavailable", reason=risk)
        return RiskRule(**known, state="unknown", observed=None, limit_excess=unknown, reason=risk)
    excess = risk - Decimal(limit)
    return RiskRule(
        **known,
        state="violation" if excess > 0 else "pass",
        observed=shown(risk),
        limit_excess=shown(max(Decimal(0), excess)),
    )


def _reason(*parts: str | None) -> dict[str, Any]:
    """An optional contract field is left out, never set to None."""
    text = " ".join(part for part in parts if part)
    return {"reason": text} if text else {}


def _time_rule(position: Position, cited: dict[str, str], rule: CitedRule) -> TimeRule:
    first = position.buys[0]
    # Dropping the seconds cannot change the comparison, because the limit is a whole minute.
    observed = executed(first).astimezone(IST).strftime("%H:%M")
    earliest = rule.rule.config.earliest_entry_ist
    return TimeRule(
        rule="earliest_entry_ist",
        state="pass" if observed >= earliest else "violation",
        rule_version=rule.rule.version,
        observed=observed,
        threshold=earliest,
        evidence=distinct(cited[first.fill_id], rule.source.id),
        **_reason(LATER_PURCHASES if len(position.buys) > 1 else None),
    )


def _average_rule(
    trade: StrategyTrade, position: Position, cited: dict[str, str], rule: CitedRule
) -> MovingAverageRule:
    first = position.buys[0]
    later = LATER_PURCHASES if len(position.buys) > 1 else None
    window, problem = _window(trade, executed(first))
    known: dict[str, Any] = {
        "rule": "above_sma20",
        "rule_version": rule.rule.version,
        "observed": first.price,
        "evidence": distinct(
            cited[first.fill_id], rule.source.id, *(source.id for source, _ in window)
        ),
    }
    if problem:
        return MovingAverageRule(
            **known, state="unknown", threshold=None, **_reason(problem, later)
        )
    price, total = Decimal(first.price), sum((close for _, close in window), Decimal(0))
    above = price * PERIOD > total
    average = shown(total / PERIOD)
    hidden = Decimal(average) == price and price * PERIOD != total
    note = (
        f"The unrounded average is {'below' if above else 'above'} the entry." if hidden else None
    )
    return MovingAverageRule(
        **known,
        state="pass" if above else "violation",
        threshold=average,
        **_reason(note, later),
    )


def _window(trade: StrategyTrade, entry: datetime) -> tuple[list[tuple[Source, Decimal]], str]:
    """The last 20 closes known at entry, or fewer with the reason why they do not suffice."""
    eligible: dict[datetime, tuple[Source, Decimal]] = {}
    series = set()
    for source in trade.bars:
        bar = source.details
        if not isinstance(bar, Bar):
            raise TypeError("a bar source needs bar details")
        if bar.instrument_id != trade.instrument_id or not visible(source, entry):
            continue
        at = datetime.fromisoformat(source.at)
        if at in eligible:
            return [], "Two bars are recorded for one close."
        eligible[at] = source, Decimal(bar.close)
        series.add((bar.interval, bar.adjustment_basis))
    if len(series) > 1:
        return [], "The bars differ in interval or price adjustment."
    window = [eligible[at] for at in sorted(eligible)[-PERIOD:]]
    if len(window) < PERIOD:
        return window, f"Only {len(window)} of {PERIOD} earlier closes were available at entry."
    return window, ""
