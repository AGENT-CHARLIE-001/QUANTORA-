"""F03 · Observable patterns in closed trades. Counts and medians, never a motive."""

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from statistics import median
from typing import Any, Literal

from app.contracts.common import Segment, Wire, session_date
from app.contracts.investigations import Source
from app.contracts.portfolio import Fill, Trade
from app.contracts.results import (
    Behaviour,
    Comparison,
    Frequency,
    FrequencyCheck,
    Group,
    References,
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
    Position,
    distinct_fills,
    executed,
    first_available,
    read_position,
)
from app.modules.rules.versions import CitedRule, effective_rule

WINDOW_DAYS = 30
MINIMUM = 5
NEVER = datetime.max.replace(tzinfo=UTC)
# One reason per trade. The reasons add up to the reported number of excluded trades.
EXCLUSIONS = {
    "break_even": "Excluded, broke even: {}.",
    "tie": "Excluded from next entry values, order tied with the previous trade: {}.",
    "overlap": "Excluded from next entry values, another trade was open: {}.",
    "after_break_even": "Excluded from next entry values, the previous trade broke even: {}.",
}


class CitedTrade(Wire):
    """evidence names the report sources that support this trade."""

    trade: Trade
    evidence: References


def _at(instant: str) -> datetime:
    return datetime.fromisoformat(instant)


@dataclass(frozen=True)
class _Known:
    """One trade cut to what was known at as_of. Nothing after the cut sees the original.

    The state is left out, because it may have changed later. Copies that are equal here are one
    record, whatever happened to them afterwards.

    A trade sold out by as_of but not recorded as closed by then is failed work, also when it is
    bought again later. So whoever stores a close must give the last sale and closed_at the same
    instant.
    """

    id: str
    segment: Segment
    names: tuple[str, str]
    opened_at: str | None
    closed_at: str | None
    gross: str | None
    fills: tuple[Fill, ...]
    evidence: References = field(compare=False)

    @property
    def openings(self) -> set[str]:
        """The recorded opening, first fill and first purchase. In a sound record they are one."""
        groups = (self.fills, [fill for fill in self.fills if fill.side == "buy"])
        first = {min(group, key=executed).executed_at for group in groups if group}
        return first | {self.opened_at} if self.opened_at else first

    @cached_property
    def sessions(self) -> set[str]:
        return {session_date(time) for time in self.openings}

    @cached_property
    def opened(self) -> datetime:
        return min(map(_at, self.openings))

    @cached_property
    def closed(self) -> datetime:
        """The latest closing the record allows. NEVER with shares left or no recorded end."""
        shares = {f.fill_id: f.quantity if f.side == "buy" else -f.quantity for f in self.fills}
        left = sum(shares.values())
        if left or not self.closed_at:
            return NEVER
        return max(_at(self.closed_at), *map(executed, self.fills))


def _cut(cited: CitedTrade, cutoff: datetime) -> _Known:
    trade = cited.trade
    closed = trade.closed_at if trade.closed_at and _at(trade.closed_at) <= cutoff else None
    return _Known(
        id=trade.trade_id,
        segment=trade.segment,
        names=(trade.instrument_id, trade.symbol),
        opened_at=trade.opened_at if _at(trade.opened_at) <= cutoff else None,
        closed_at=closed,
        gross=trade.gross_pnl if closed else None,
        fills=tuple(fill for fill in trade.fills if executed(fill) <= cutoff),
        evidence=cited.evidence,
    )


def _read_closed(trade: _Known) -> Position | None:
    """The position of a closed trade, or None for an open one. Any other record is refused."""
    position = read_position(trade.fills)
    left = position.bought - position.sold
    if not trade.opened_at or _at(trade.opened_at) != executed(position.buys[0]):
        raise RecordError("The opening time does not match the first purchase.")
    if not trade.closed_at:
        if left:
            return None
        raise RecordError("All shares are sold, but the trade is not recorded as closed.")
    if left or not trade.gross or position.gross != Decimal(trade.gross):
        raise RecordError("The fills do not match the recorded result.")
    if _at(trade.closed_at) != executed(position.fills[-1]):
        raise RecordError("The closing time does not match the last sale.")
    return position


@exact
def compare_groups(
    trades: Sequence[CitedTrade],
    entries: Sequence[Source] | None,
    rules: Sequence[CitedRule] | None,
    openings: Mapping[str, str],
    *,
    as_of: str,
    from_date: str | None = None,
    to_date: str | None = None,
    segment: Segment | None = None,
    incomplete_sessions: Collection[str] = (),
) -> Behaviour:
    """Compare holding times and next entry values, and count entry orders for each session.

    trades: every trade of the account entered in the range, in both segments, open ones too. The
        range is by entry session. The segment limits the comparisons only. A repeat of the same
        record counts once. A record that contradicts itself or another copy is failed work.
        Pass only copies known at as_of. A later copy changes no figure, but if it is the one
        cited, the Report model refuses the whole report.
    entries: every entry fill of the account in the range, whatever the segment. None if unknown.
        Name a session in incomplete_sessions when its fills are not all there.
    rules: every rule version of the account up to as_of. None if they could not be read.
    openings: session date to opening time. Leave out a session whose opening is unknown.

    Nothing after as_of changes the result. It is cut from every input before the first use.
    """
    cutoff = _at(as_of)
    last = to_date or session_date(as_of)
    first = from_date or _days_before(last, WINDOW_DAYS - 1)
    given: defaultdict[str, list[_Known]] = defaultdict(list)
    for cited in sorted(trades, key=lambda cited: (cited.trade.trade_id, cited.evidence)):
        cut = _cut(cited, cutoff)
        if cut.openings and cut not in given[cut.id]:
            given[cut.id].append(cut)
    entries = entries and [source for source in entries if visible(source, cutoff)]
    rules = rules and [cited for cited in rules if visible(cited.source, cutoff)]
    openings = {day: time for day, time in openings.items() if _at(time) <= cutoff}
    incomplete_sessions = {day for day in incomplete_sessions if day <= session_date(as_of)}

    # Differing records of one trade all stay here, so each still blocks the pairs around it.
    known = [trade for copies in given.values() for trade in copies]
    failed: list[str] = []
    limitations: list[str] = []
    closed: list[tuple[_Known, Position]] = []
    for trade in known:
        if segment not in (None, trade.segment) or not any(
            first <= day <= last for day in trade.sessions
        ):
            continue
        if len(given[trade.id]) > 1:
            failed.append(f"Trade {trade.id} is recorded twice with different details.")
            continue
        try:
            if position := _read_closed(trade):
                closed.append((trade, position))
        except RecordError as error:
            failed.append(f"Trade {trade.id}: {error}")
    closed.sort(key=lambda row: (row[0].opened, row[0].closed, row[0].id))

    excluded = {trade.id: "break_even" for trade, position in closed if not position.gross}
    # Keys: did the trade, or for sizes the previous trade, win?
    holding: dict[bool, list[Decimal]] = {True: [], False: []}
    held: list[str] = []
    for trade, position in closed:
        if position.gross:
            microseconds = (trade.closed - trade.opened) // timedelta(microseconds=1)
            holding[position.gross > 0].append(Decimal(microseconds) / 1_000_000)
            held += trade.evidence

    sizes: dict[bool, list[Decimal]] = {True: [], False: []}
    paired: list[str] = []
    across = 0
    intraday = [trade for trade in known if trade.segment == "intraday"]
    pairs = pairwise(row for row in closed if row[0].segment == "intraday")
    for (previous, before), (after, position) in pairs:
        if previous.sessions != after.sessions:
            across += 1
        elif refusal := _refusal(previous, after, intraday):
            excluded.setdefault(after.id, refusal)
        elif not before.gross:
            excluded.setdefault(after.id, "after_break_even")
        else:
            sizes[before.gross > 0].append(position.cost)
            paired += [*previous.evidence, *after.evidence]

    counted = Counter(excluded.values())
    limitations += [text.format(counted[key]) for key, text in EXCLUSIONS.items() if counted[key]]
    if across:
        limitations.append(f"Not paired, trades in different sessions: {across}.")
    if not closed:
        limitations.append("No closed trade was found in this period.")
    frequency: list[Frequency] = []
    try:
        frequency = _frequency(
            known, entries, rules, openings, (first, last), incomplete_sessions, limitations
        )
    except RecordError as error:
        failed.append(str(error))
    return Behaviour(
        from_date=first,
        to_date=last,
        excluded=len(excluded),
        comparisons=(
            _comparison("holding_seconds", holding, held, places=0),
            _comparison("next_entry_inr", sizes, paired, places=2),
        ),
        frequency=tuple(frequency),
        sample_limitations=tuple(limitations),
        failed_work=distinct(*failed),
    )


def _days_before(day: str, days: int) -> str:
    return (date.fromisoformat(day) - timedelta(days)).isoformat()


def _refusal(previous: _Known, after: _Known, intraday: Sequence[_Known]) -> str | None:
    """Why this pair of one session cannot be compared. intraday holds every intraday trade."""
    if after.opened in (previous.opened, previous.closed):
        return "tie"
    # Another trade of the session, open at any instant from the previous opening to the next one,
    # both included. A trade that closed exactly at the previous opening does not count.
    if after.opened < previous.closed or any(
        other.opened <= after.opened and other.closed > previous.opened
        for other in intraday
        if other.id not in (previous.id, after.id) and other.sessions & after.sessions
    ):
        return "overlap"
    return None


def _comparison(
    metric: Literal["holding_seconds", "next_entry_inr"],
    values: Mapping[bool, Sequence[Decimal]],
    evidence: Sequence[str],
    *,
    places: int,
) -> Comparison:
    middle = {won: median(rows) if rows else None for won, rows in values.items()}
    win, loss = middle[True], middle[False]
    enough = min(len(rows) for rows in values.values()) >= MINIMUM
    difference: str | None = None
    if not enough:
        reason = f"Each group needs at least {MINIMUM} observations."
    elif not win or loss is None:
        reason = "The median after wins is zero."
    else:
        reason = "The difference exceeds the supported range."
        difference = shown_if_it_fits((loss / win - 1) * 100)
    return Comparison(
        metric=metric,
        after_win=_group(values[True], win, places),
        after_loss=_group(values[False], loss, places),
        sample="sufficient" if enough else "insufficient",
        difference_pct=difference or Unavailable(state="unavailable", reason=reason),
        evidence=distinct(*evidence),
    )


def _group(values: Sequence[Decimal], middle: Decimal | None, places: int) -> Group:
    return Group(count=len(values), median=None if middle is None else shown(middle, places))


def _frequency(
    trades: Sequence[_Known],
    entries: Sequence[Source] | None,
    rules: Sequence[CitedRule] | None,
    openings: Mapping[str, str],
    window: tuple[str, str],
    incomplete: Collection[str],
    limitations: list[str],
) -> list[Frequency]:
    """Entry orders for each session. A session without a complete list is named, not counted."""
    if entries is None:
        limitations.append("Daily entries are not shown. The entry orders could not be read.")
        return []
    cited: dict[str, str] = {}
    seen: list[Fill] = []
    for source in sorted(entries, key=first_available):
        if not isinstance(source.details, Fill):
            raise TypeError("an entry source needs fill details")
        if source.details.side == "buy":
            cited.setdefault(source.details.fill_id, source.id)
            seen.append(source.details)
    days: defaultdict[str, list[Fill]] = defaultdict(list)
    for fill in distinct_fills(seen):
        days[session_date(fill.executed_at)].append(fill)
    # A trade whose own entry fill is absent proves that the list has a gap.
    missing = {
        session_date(fill.executed_at)
        for trade in trades
        for fill in trade.fills
        if fill.side == "buy" and fill.fill_id not in cited
    } | set(incomplete)
    rows = []
    for day in sorted(days.keys() | missing):
        if not window[0] <= day <= window[1]:
            continue
        if day in missing:
            limitations.append(f"Daily entries for {day} are not shown. The list is incomplete.")
            continue
        count = len({fill.order_id for fill in days[day]})
        check = _limit_check(day, count, rules, openings.get(day))
        optional: dict[str, Any] = {} if check is None else {"check": check}
        rows.append(
            Frequency(
                session=day,
                entries=count,
                evidence=tuple(cited[fill.fill_id] for fill in days[day]),
                **optional,
            )
        )
    return rows


def _limit_check(
    day: str, count: int, rules: Sequence[CitedRule] | None, opens_at: str | None
) -> FrequencyCheck | None:
    """The version effective at the open judges the whole session. None when no limit applied."""

    def unknown(reason: str) -> FrequencyCheck:
        return FrequencyCheck(
            state="unknown",
            observed=count,
            threshold=None,
            rule_version=None,
            rule_effective_at=None,
            session_opens_at=opens_at,
            evidence=(),
            reason=reason,
        )

    if rules is None:
        return unknown("The entry limits could not be read.")
    if opens_at is None:
        if all(session_date(cited.rule.effective_at) > day for cited in rules):
            return None
        return unknown("The opening time of this session is unknown.")
    try:
        cited = effective_rule(rules, _at(opens_at))
    except RecordError as error:
        return unknown(str(error))
    if cited is None:
        return None
    limit = cited.rule.config.max_entries
    return FrequencyCheck(
        state="violation" if count > limit else "pass",
        observed=count,
        threshold=limit,
        rule_version=cited.rule.version,
        rule_effective_at=cited.rule.effective_at,
        session_opens_at=opens_at,
        evidence=(cited.source.id,),
    )
