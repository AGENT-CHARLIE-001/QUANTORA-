"""F01 · What one trade earned or lost, compared with its plan."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.contracts.investigations import Bar, Source
from app.contracts.results import (
    Autopsy,
    Benchmark,
    FailedSection,
    Hypothetical,
    NotRequested,
    OpenTrade,
    Unavailable,
)
from app.modules.analytics.amounts import (
    RecordError,
    distinct,
    exact,
    shown,
    shown_if_it_fits,
    visible,
)
from app.modules.analytics.position import (
    LATE_PLAN,
    NO_STOP,
    executed,
    plan_at_entry,
    planned_risk,
    read_cited,
)


@exact
def reconstruct(
    trade_id: str,
    fills: Sequence[Source],
    plan: Source | None,
    *,
    as_of: str,
    hypothetical: bool = True,
    benchmark: Benchmark | Unavailable | None = None,
) -> Autopsy | OpenTrade | FailedSection:
    """Fills and plan as read for one trade. Anything not visible at as_of is ignored.

    A plan recorded after the first purchase is no plan. Leave it out of the report's sources too,
    or the report contract takes it for the plan at entry. A plan of another trade raises
    RecordError, which the caller must answer as a failed lookup.
    """
    cutoff = datetime.fromisoformat(as_of)
    plan = plan if plan and visible(plan, cutoff) else None
    try:
        position, cited = read_cited([source for source in fills if visible(source, cutoff)])
    except RecordError as error:
        return FailedSection(status="failed", reason=str(error))
    timeline = tuple(cited[fill.fill_id] for fill in position.fills)
    left = position.bought - position.sold
    if left:
        return OpenTrade(
            trade_id=trade_id,
            open_quantity=left,
            reason=f"Open quantity {left}. Select a closed trade for a full autopsy.",
            evidence=timeline,
        )
    gross = position.gross
    recorded = plan_at_entry(trade_id, plan, executed(position.buys[0]))
    if plan is None or recorded is None or recorded.stop is None:
        risk: Decimal | str = LATE_PLAN if plan and not recorded else NO_STOP
    else:
        risk = planned_risk(position, recorded.stop)

    planned: str | Unavailable
    beyond: str | Unavailable
    sale: Hypothetical | Unavailable | NotRequested
    if plan is None or recorded is None or recorded.stop is None or isinstance(risk, str):
        planned = beyond = sale = Unavailable(state="unavailable", reason=str(risk))
    else:
        planned, beyond = shown(risk), shown(max(Decimal(0), -gross - risk))
        # Selling everything at the stop loses exactly the planned risk.
        sale = Hypothetical(
            assumed_exit=recorded.stop,
            gross_pnl=shown(-risk),
            execution_uncertainty="Execution at the planned stop was not guaranteed.",
            evidence=distinct(*(cited[fill.fill_id] for fill in position.buys), plan.id),
        )
    if not hypothetical:
        sale = NotRequested(state="not_requested")
    # An optional contract field is left out, never set to None.
    optional: dict[str, Any] = {} if benchmark is None else {"benchmark": benchmark}
    return Autopsy(
        trade_id=trade_id,
        timeline=timeline,
        gross_pnl=shown(gross),
        planned_risk=planned,
        loss_beyond_plan=beyond,
        hypothetical_sale=sale,
        **optional,
    )


@exact
def compare_benchmark(
    instrument_id: str, benchmark_id: str, bars: Sequence[Source], *, as_of: str
) -> Benchmark | Unavailable:
    """Close-to-close returns over the same bars. The caller chooses the window."""
    cutoff = datetime.fromisoformat(as_of)
    closes: dict[str, dict[datetime, Decimal]] = {instrument_id: {}, benchmark_id: {}}
    cited: list[str] = []
    bases = set()

    def unavailable(reason: str) -> Unavailable:
        return Unavailable(state="unavailable", reason=reason)

    if instrument_id == benchmark_id:
        return unavailable("The benchmark is the traded instrument itself.")
    for source in bars:
        if not visible(source, cutoff):
            continue
        bar = source.details
        if not isinstance(bar, Bar):
            raise TypeError("a bar source needs bar details")
        if bar.instrument_id not in closes:
            continue
        series, at = closes[bar.instrument_id], datetime.fromisoformat(source.at)
        if at in series:
            return unavailable("Two bars are recorded for one close.")
        series[at] = Decimal(bar.close)
        cited.append(source.id)
        bases.add((bar.interval, bar.adjustment_basis))
    stock, index = closes[instrument_id], closes[benchmark_id]
    if not stock or not index:
        return unavailable("No benchmark comparison without bars for both instruments.")
    if len(bases) != 1:
        return unavailable("The bars differ in interval or price adjustment.")
    if stock.keys() != index.keys() or len(stock) < 2:
        return unavailable("The bars do not cover the same times.")
    first, last = min(stock), max(stock)
    returns = [shown_if_it_fits((s[last] / s[first] - 1) * 100) for s in (stock, index)]
    if returns[0] is None or returns[1] is None:
        return unavailable("A return exceeds the supported range.")
    return Benchmark(
        instrument_id=benchmark_id,
        stock_return_pct=returns[0],
        benchmark_return_pct=returns[1],
        evidence=tuple(cited),
    )
