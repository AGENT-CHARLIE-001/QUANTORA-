"""Exact decimals and visibility, shared by the pure calculations."""

from collections.abc import Callable
from datetime import datetime
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from functools import wraps

from app.contracts.common import MAX_MONEY
from app.contracts.investigations import Source
from app.contracts.portfolio import Fill

SIX_PLACES = Decimal("0.000001")


class RecordError(ValueError):
    """Stored records that contradict each other or cannot be used. The message is for the user."""


def exact[**P, R](calculate: Callable[P, R]) -> Callable[P, R]:
    """Run with 60 digits, whatever decimal context the caller has set."""

    @wraps(calculate)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with localcontext(Context(prec=60, rounding=ROUND_HALF_UP)):
            return calculate(*args, **kwargs)

    return run


@exact
def shown(value: Decimal, places: int = 2) -> str:
    """Contract text with at least this many decimals and, half-up, at most six.

    Sums of price times quantity never need rounding. Only quotients do.
    """
    rounded = value.quantize(SIX_PLACES) + 0  # Adding zero turns -0 into 0.
    if abs(rounded) > MAX_MONEY:
        raise OverflowError("amount exceeds the supported money range")
    whole, fraction = f"{rounded:f}".split(".")
    fraction = fraction.rstrip("0").ljust(places, "0")
    return f"{whole}.{fraction}" if fraction else whole


def shown_if_it_fits(value: Decimal) -> str | None:
    try:
        return shown(value)
    except OverflowError:
        return None


def visible(source: Source, at: datetime) -> bool:
    """Observed, available and, for a fill, executed by this instant."""
    executed_at = source.details.executed_at if isinstance(source.details, Fill) else None
    times = (source.at, source.available_at, executed_at)
    return all(datetime.fromisoformat(time) <= at for time in times if time)


def distinct(*ids: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ids))
