"""Paper-only commands. Quote, version and ledger checks require service state."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, RootModel, model_validator

from .common import (
    MAX_RECORDS,
    Array,
    Count,
    ExplicitTrue,
    Id,
    Instant,
    Money,
    NonNegativeMoney,
    Positive,
    Price,
    Segment,
    Wire,
    require_money,
)


class PreviewFields(Wire):
    instrument_id: Id
    segment: Segment
    quantity: Positive


class Entry(PreviewFields):
    side: Literal["buy"]
    stop: Price


class Exit(PreviewFields):
    side: Literal["sell"]
    trade_id: Id


class PreviewCommand(RootModel[Annotated[Entry | Exit, Field(discriminator="side")]]):
    pass


class Quote(Wire):
    id: Id
    price: Price
    source: Id
    at: Instant


class Check(Wire):
    state: Literal["pass", "violation", "unknown"]


class AmountCheck(Check):
    rule: Literal[
        "stop_below_entry",
        "planned_risk",
        "projected_daily_loss",
        "exposure_pct",
        "cash_required",
        "fill_price",
    ]
    actual: Money | None
    threshold: Money | None


class CountCheck(Check):
    rule: Literal["daily_entries", "quantity"]
    actual: Count | None
    threshold: Positive | None


class ExitCheck(Check):
    rule: Literal["ownership", "session"]
    actual: bool | None
    threshold: bool | None


def _false(value: object) -> Literal[False]:
    if value is not False:
        raise ValueError("a blocking position must be absent")
    return False


class PositionBlock(Wire):
    """An existing or unresolved long blocks a new dependent entry only."""

    rule: Literal["existing_position", "unresolved_position"]
    state: Literal["violation"]
    actual: ExplicitTrue
    threshold: Annotated[Literal[False], BeforeValidator(_false)]


RuleCheck = Annotated[
    AmountCheck | CountCheck | ExitCheck | PositionBlock, Field(discriminator="rule")
]
ENTRY_RULES = frozenset(
    {
        "stop_below_entry",
        "planned_risk",
        "projected_daily_loss",
        "daily_entries",
        "exposure_pct",
        "cash_required",
    }
)
BLOCK_RULES = frozenset({"existing_position", "unresolved_position"})
EXIT_RULES = frozenset({"ownership", "quantity", "session", "fill_price"})
# Rules never repeat, so a check list cannot exceed every entry rule plus both position blocks.
MAX_CHECKS = len(ENTRY_RULES | BLOCK_RULES)


def validate_stop_dependencies(checks: tuple[RuleCheck, ...]) -> None:
    """Invalid stops have no risk amount. Cash, count and exposure stay independent."""
    by_rule = {check.rule: check for check in checks}
    stop = by_rule.get("stop_below_entry")
    if isinstance(stop, AmountCheck) and stop.actual is not None and stop.threshold is not None:
        valid = 0 < Decimal(stop.actual) < Decimal(stop.threshold)
        if (not valid and stop.state != "violation") or (valid and stop.state == "violation"):
            raise ValueError("stop state contradicts the stated entry threshold")
    if stop and stop.state == "violation":
        for key in ("planned_risk", "projected_daily_loss"):
            check = by_rule.get(key)
            if check is None or check.state != "unknown" or check.actual is not None:
                raise ValueError("invalid stop leaves dependent amounts unavailable")


class Preview(Wire):
    status: Literal["compliant", "violation", "incomplete"]
    preview_id: Id | None
    expires_at: Instant | None
    replay_at: Instant
    quote: Quote | None
    rule_version: Positive | None
    checks: Annotated[Array[RuleCheck], Field(max_length=MAX_CHECKS)]
    evidence: Annotated[Array[Id], Field(max_length=MAX_RECORDS)]

    @model_validator(mode="after")
    def executable_only_when_complete(self) -> Self:
        if self.quote and datetime.fromisoformat(self.quote.at) > datetime.fromisoformat(
            self.replay_at
        ):
            raise ValueError("future quote")
        executable = self.status == "compliant"
        if (self.preview_id is not None) != executable or (
            self.expires_at is not None
        ) != executable:
            raise ValueError("only compliant previews may carry execution fields")
        if any(
            c.state != "unknown" and (c.actual is None or c.threshold is None) for c in self.checks
        ):
            raise ValueError("missing check values")
        if (self.status == "violation") != any(c.state == "violation" for c in self.checks):
            raise ValueError("violation takes precedence")
        rules = {c.rule for c in self.checks}
        if len(rules) != len(self.checks) or (rules & EXIT_RULES and rules - EXIT_RULES):
            raise ValueError("duplicate or mixed entry and exit checks")
        validate_stop_dependencies(self.checks)
        if executable:
            if rules not in (ENTRY_RULES, EXIT_RULES):
                raise ValueError("incomplete check set")
            if (
                not self.quote
                or self.quote.id not in self.evidence
                or any(c.state != "pass" for c in self.checks)
            ):
                raise ValueError("missing evidence or non-passing check")
            if rules == ENTRY_RULES and not self.rule_version:
                raise ValueError("missing entry rules")
        return self


class Confirm(Wire):
    preview_id: Id
    confirmed: ExplicitTrue


class Receipt(Wire):
    order_id: Id
    trade_id: Id
    fill_id: Id
    status: Literal["filled"]
    simulated: ExplicitTrue
    quantity: Positive
    price: Price
    cash_after: NonNegativeMoney
    account_revision: Positive

    @model_validator(mode="after")
    def value_fits(self) -> Self:
        require_money((self.quantity, self.price))
        return self


class Advance(Wire):
    expected_revision: Positive
    to: Instant


class Advanced(Wire):
    replay_at: Instant
    account_revision: Positive
    auto_closed_trade_ids: Annotated[Array[Id], Field(max_length=MAX_RECORDS)]
    unresolved_trade_ids: Annotated[Array[Id], Field(max_length=MAX_RECORDS)]
