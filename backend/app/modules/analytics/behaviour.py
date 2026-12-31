"""F03 · Observable patterns in closed trades. Counts and medians, never a motive."""

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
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
    distinct_fills,
    executed,
    first_available,
    read_position,
)
from app.modules.rules.versions import CitedRule, effective_rule

WINDOW_DAYS = 30
MINIMUM = 5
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


class _Closed:
    """A closed trade, recalculated from distinct fills. A record that differs is refused."""

    def __init__(self, cited: CitedTrade, closed_at: str) -> None:
        trade = cited.trade
        position = read_position(trade.fills)
        self.gross = position.proceeds - position.cost
        if position.bought != position.sold or self.gross != Decimal(trade.gross_pnl or "NaN"):
            raise RecordError(f"The fills of trade {trade.trade_id} do not match its result.")
        self.trade, self.id, self.evidence = trade, trade.trade_id, cited.evidence
        self.entry_value = position.cost
        self.opened, self.closed = _at(trade.opened_at), _at(closed_at)
        self.session = session_date(trade.opened_at)
        if self.opened != executed(position.buys[0]):
            raise RecordError(
                f"The opening time of trade {self.id} does not match its first purchase."
            )
        if self.closed != executed(position.fills[-1]):
            raise RecordError(f"The closing time of trade {self.id} does not match its last sale.")


def _at(instant: str) -> datetime:
    return datetime.fromisoformat(instant)


def _openings(trade: Trade) -> set[str]:
    """The recorded opening and the first purchase. In a wrong record they are two instants."""
    bought = [fill.executed_at for fill in trade.fills if fill.side == "buy"]
    return {trade.opened_at, min(bought, key=_at, default=trade.opened_at)}


def _opened(trade: Trade) -> datetime:
    return min(map(_at, _openings(trade)))


def _sessions(trade: Trade) -> set[str]:
    return set(map(session_date, _openings(trade)))


def _ended(trade: Trade, cutoff: datetime) -> bool:
    """Closed by the cutoff according to the record or, if that names a later time, the fills."""
    if not trade.closed_at or _at(trade.closed_at) <= cutoff:
        return bool(trade.closed_at)
    shares = {
        fill.fill_id: fill.quantity if fill.side == "buy" else -fill.quantity
        for fill in trade.fills
        if executed(fill) <= cutoff
    }
    return bool(shares) and not sum(shares.values())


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
        record counts once. Differing records of one trade are failed work.
    entries: every entry fill of the account in the range, whatever the segment. None if unknown.
        Name a session in incomplete_sessions when its fills are not all there.
    rules: every rule version of the account up to as_of. None if they could not be read.
    openings: session date to opening time. Leave out a session whose opening is unknown.
    """
    cutoff = _at(as_of)
    last = to_date or session_date(as_of)
    first = from_date or _days_before(last, WINDOW_DAYS - 1)
    given: defaultdict[str, list[CitedTrade]] = defaultdict(list)
    for cited in sorted(trades, key=lambda cited: (cited.trade.trade_id, cited.evidence)):
        if all(cited.trade != other.trade for other in given[cited.trade.trade_id]):
            given[cited.trade.trade_id].append(cited)
    # Differing records of one trade all stay here, so each still blocks the pairs around it.
    known = [c for same in given.values() for c in same if _opened(c.trade) <= cutoff]
    failed: list[str] = []
    limitations: list[str] = []
    closed: list[_Closed] = []
    for cited in known:
        record = cited.trade
        if segment not in (None, record.segment) or not any(
            first <= day <= last for day in _sessions(record)
        ):
            continue
        if len(given[record.trade_id]) > 1:
            failed.append(f"Trade {record.trade_id} is recorded twice with different details.")
            continue
        if not record.closed_at or not _ended(record, cutoff):
            continue
        try:
            closed.append(_Closed(cited, record.closed_at))
        except RecordError as error:
            failed.append(str(error))
    closed.sort(key=lambda t: (t.opened, t.closed, t.id))

    excluded = {trade.id: "break_even" for trade in closed if not trade.gross}
    # Keys: did the trade, or for sizes the previous trade, win?
    holding: dict[bool, list[Decimal]] = {True: [], False: []}
    held: list[str] = []
    for trade in closed:
        if trade.gross:
            microseconds = (trade.closed - trade.opened) // timedelta(microseconds=1)
            holding[trade.gross > 0].append(Decimal(microseconds) / 1_000_000)
            held += trade.evidence

    sizes: dict[bool, list[Decimal]] = {True: [], False: []}
    paired: list[str] = []
    across = 0
    intraday: defaultdict[str, list[Trade]] = defaultdict(list)
    for cited in known:
        if cited.trade.segment == "intraday":
            for day in _sessions(cited.trade):
                intraday[day].append(cited.trade)
    for previous, after in pairwise(t for t in closed if t.trade.segment == "intraday"):
        if previous.session != after.session:
            across += 1
        elif refusal := _refusal(previous, after, intraday[after.session]):
            excluded.setdefault(after.id, refusal)
        else:
            sizes[previous.gross > 0].append(after.entry_value)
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
            known, entries, rules, openings, cutoff, (first, last), incomplete_sessions, limitations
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


def _refusal(previous: _Closed, following: _Closed, session: Sequence[Trade]) -> str | None:
    """Why the pair cannot be compared. session holds every intraday trade of that session."""
    if following.opened in (previous.opened, previous.closed):
        return "tie"
    if following.opened < previous.closed:
        return "overlap"
    for other in session:
        if other.trade_id in (previous.id, following.id):
            continue
        # Open at any instant from the previous opening to the next one, both included. A trade
        # that closed exactly at the previous opening does not count. A record and fills that
        # differ block the longest time that either allows.
        if _opened(other) <= following.opened and not (
            other.closed_at
            and max(_at(other.closed_at), *map(executed, other.fills)) <= previous.opened
        ):
            return "overlap"
    return None if previous.gross else "after_break_even"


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
    trades: Sequence[CitedTrade],
    entries: Sequence[Source] | None,
    rules: Sequence[CitedRule] | None,
    openings: Mapping[str, str],
    cutoff: datetime,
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
        if source.details.side == "buy" and visible(source, cutoff):
            cited.setdefault(source.details.fill_id, source.id)
            seen.append(source.details)
    days: defaultdict[str, list[Fill]] = defaultdict(list)
    for fill in distinct_fills(seen):
        days[session_date(fill.executed_at)].append(fill)
    # A trade whose own entry fill is absent proves that the list has a gap.
    missing = {
        session_date(fill.executed_at)
        for item in trades
        for fill in item.trade.fills
        if fill.side == "buy" and executed(fill) <= cutoff and fill.fill_id not in cited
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
