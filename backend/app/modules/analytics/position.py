"""One long trade rebuilt from its fills, and the plan in force when it was entered."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.contracts.common import require_money
from app.contracts.investigations import Plan, Source
from app.contracts.portfolio import Fill
from app.modules.analytics.amounts import RecordError, exact, shown, visible


@dataclass(frozen=True, slots=True)
class Position:
    """Distinct fills in execution order. weighted_entry is not rounded."""

    fills: tuple[Fill, ...]
    bought: int
    sold: int
    cost: Decimal
    proceeds: Decimal
    weighted_entry: Decimal

    @property
    def gross(self) -> Decimal:
        return self.proceeds - self.cost

    @property
    def buys(self) -> tuple[Fill, ...]:
        return tuple(fill for fill in self.fills if fill.side == "buy")


def executed(fill: Fill) -> datetime:
    return datetime.fromisoformat(fill.executed_at)


def distinct_fills(fills: Iterable[Fill]) -> list[Fill]:
    """Drop repeats of a fill ID. Refuse one ID with two meanings.

    At one instant purchases come first, because a long trade cannot sell before it buys.
    """
    known: dict[str, Fill] = {}
    for fill in fills:
        first = known.setdefault(fill.fill_id, fill)
        if _meaning(first) != _meaning(fill):
            raise RecordError(f"Fill {fill.fill_id} is recorded twice with different details.")
    return sorted(known.values(), key=lambda f: (executed(f), f.side == "sell", f.fill_id))


def _meaning(fill: Fill) -> tuple[object, ...]:
    return fill.order_id, fill.side, fill.quantity, Decimal(fill.price), executed(fill)


@exact
def read_position(fills: Iterable[Fill]) -> Position:
    ordered = distinct_fills(fills)
    held = 0
    shares = {"buy": 0, "sell": 0}
    value = {"buy": Decimal(0), "sell": Decimal(0)}
    for fill in ordered:
        held += fill.quantity if fill.side == "buy" else -fill.quantity
        if held < 0:
            raise RecordError("The recorded sales exceed the shares held.")
        shares[fill.side] += fill.quantity
        value[fill.side] += fill.quantity * Decimal(fill.price)
    if not shares["buy"]:
        raise RecordError("No purchase is recorded.")
    try:
        for side in ("buy", "sell"):
            require_money(*((f.quantity, f.price) for f in ordered if f.side == side))
    except ValueError:
        raise RecordError("The recorded value exceeds the supported money range.") from None
    return Position(
        fills=tuple(ordered),
        bought=shares["buy"],
        sold=shares["sell"],
        cost=value["buy"],
        proceeds=value["sell"],
        weighted_entry=value["buy"] / shares["buy"],
    )


def first_available(source: Source) -> tuple[datetime, str]:
    """Sort key. Of several copies the one available first is cited, then the lowest source ID."""
    return datetime.fromisoformat(source.available_at or source.at), source.id


def read_cited(fills: Sequence[Source]) -> tuple[Position, dict[str, str]]:
    """The position of these fills, and the source ID that cites each of them.

    When a fill is given twice, the copy available first is cited.
    """
    cited: dict[str, str] = {}
    seen: list[Fill] = []
    for source in sorted(fills, key=first_available):
        if not isinstance(source.details, Fill):
            raise TypeError("a fill source needs fill details")
        cited.setdefault(source.details.fill_id, source.id)
        seen.append(source.details)
    return read_position(seen), cited


def plan_at_entry(trade_id: str, plan: Source | None, entry: datetime) -> Plan | None:
    """The recorded plan, unless it became known only after the first purchase."""
    if plan is None:
        return None
    if not isinstance(plan.details, Plan):
        raise TypeError("a plan source needs plan details")
    if plan.details.trade_id not in (None, trade_id):
        raise RecordError("The plan belongs to another trade.")
    return plan.details if visible(plan, entry) else None


NO_STOP = "No recorded stop at entry."
LATE_PLAN = "The plan was recorded after the first purchase, so no plan was in force at entry."


@exact
def planned_risk(position: Position, stop: str) -> Decimal | str:
    """(weighted entry - stop) x quantity without dividing first, or why there is none."""
    risk = position.cost - Decimal(stop) * position.bought
    if risk <= 0:
        entry = shown(position.weighted_entry)
        return f"The recorded stop {stop} is not below the weighted entry {entry}."
    return risk
