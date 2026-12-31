"""F05 · Check one proposed simulated entry. Reads nothing, stores nothing and places no order."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.contracts.common import Count, Money, NonNegativeMoney, Wire
from app.contracts.investigations import GuardInput
from app.contracts.results import (
    Guard,
    References,
    RiskAmount,
    RiskCheck,
    RiskCount,
    RiskPosition,
    Unavailable,
)
from app.modules.analytics.amounts import (
    RecordError,
    distinct,
    exact,
    shown,
    shown_if_it_fits,
)
from app.modules.rules.versions import CitedRule, effective_rule

State = Literal["pass", "violation", "unknown"]


class RiskSnapshot(Wire):
    """The account at one instant. None means unread, never zero or none held.

    exposure is the marked value held in the proposed instrument, in both segments.
    open_risk is the planned risk of all open trades. entries counts today's filled entry orders.
    active_position is the position already held in the same instrument and segment. "none" says
    that it was read and nothing is held.
    """

    evidence: References
    cash: Money | None
    equity: Money | None
    exposure: NonNegativeMoney | None
    realised_today: Money | None
    open_risk: NonNegativeMoney | None
    entries: Count | None
    active_position: Literal["none", "open", "unresolved"] | None


def _amount(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _state(allowed: bool | None) -> State:
    return "unknown" if allowed is None else "pass" if allowed else "violation"


def _within(actual: Decimal | None, limit: Decimal | None) -> bool | None:
    """Limits are inclusive. An amount that cannot be shown is not decided either."""
    if actual is None or limit is None or shown_if_it_fits(actual) is None:
        return None
    return actual <= limit


@exact
def evaluate_risk(
    proposal: GuardInput,
    proposal_evidence: Sequence[str],
    snapshot: RiskSnapshot,
    rules: Sequence[CitedRule],
    *,
    as_of: str,
) -> Guard:
    """Every confirmed violation and every check that could not be decided.

    An unread position raises RecordError, because the contract has no unknown state for it. So do
    two contents of one rule version. The caller answers both as a failed lookup.
    It must also refuse a stale or future price or snapshot. No time of either is given here.
    """
    if snapshot.active_position is None:
        raise RecordError("The position held in this instrument could not be read.")
    entry, stop = Decimal(proposal.entry), Decimal(proposal.stop)
    cost = entry * proposal.quantity
    equity, held = _amount(snapshot.equity), _amount(snapshot.exposure)
    realised, open_risk = _amount(snapshot.realised_today), _amount(snapshot.open_risk)
    cited = effective_rule(rules, datetime.fromisoformat(as_of))
    limits = cited.rule.config if cited else None
    policy = (cited.source.id,) if cited else ()
    account = snapshot.evidence

    valid_stop = 0 < stop < entry
    risk = (entry - stop) * proposal.quantity if valid_stop else None
    projected = None
    if risk is not None and realised is not None and open_risk is not None:
        projected = max(Decimal(0), -realised) + open_risk + risk
    invested = None if held is None else held + cost
    exposure = None
    if invested is not None and equity is not None and equity > 0:
        exposure = invested * 100 / equity
    entries = None if snapshot.entries is None else snapshot.entries + 1

    def check(
        rule: Literal[
            "stop_below_entry",
            "planned_risk",
            "projected_daily_loss",
            "exposure_pct",
            "cash_required",
        ],
        actual: Decimal | None,
        limit: str | None,
        *evidence: str,
        allowed: bool | None = None,
    ) -> RiskAmount:
        decided = _within(actual, _amount(limit)) if allowed is None else allowed
        return RiskAmount(
            rule=rule,
            actual=None if actual is None else shown_if_it_fits(actual),
            threshold=limit,
            state=_state(decided),
            evidence=distinct(*evidence),
        )

    checks: list[RiskCheck] = [
        check("stop_below_entry", stop, proposal.entry, *proposal_evidence, allowed=valid_stop),
        check(
            "planned_risk", risk, limits.max_risk if limits else None, *proposal_evidence, *policy
        ),
        check(
            "projected_daily_loss",
            projected,
            limits.max_projected_daily_loss if limits else None,
            *proposal_evidence,
            *account,
            *policy,
        ),
        RiskCount(
            rule="daily_entries",
            actual=entries,
            threshold=limits.max_entries if limits else None,
            state=_state(None if entries is None or not limits else entries <= limits.max_entries),
            evidence=distinct(*account, *policy),
        ),
        # The unrounded percentage decides. The one shown is rounded to six decimals.
        check(
            "exposure_pct",
            exposure,
            limits.max_exposure_pct if limits else None,
            *proposal_evidence,
            *account,
            *policy,
        ),
        check("cash_required", cost, snapshot.cash, *proposal_evidence, *account),
    ]
    if snapshot.active_position != "none":
        checks.append(
            RiskPosition(
                rule="existing_position"
                if snapshot.active_position == "open"
                else "unresolved_position",
                state="violation",
                actual=True,
                threshold=False,
                evidence=account,
            )
        )
    states = {item.state for item in checks}
    excess: str | Unavailable
    if risk is None:
        excess = Unavailable(state="unavailable", reason="No planned risk without a valid stop.")
    elif limits is None:
        excess = Unavailable(state="unavailable", reason="No risk limit was effective.")
    else:
        excess = shown(max(Decimal(0), risk - Decimal(limits.max_risk)))
    return Guard(
        status="violation"
        if "violation" in states
        else "incomplete"
        if "unknown" in states
        else "compliant",
        rule_version=cited.rule.version if cited else None,
        checks=tuple(checks),
        limit_excess=excess,
    )
