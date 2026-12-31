"""Nothing after as_of changes any output. Generated records with a fixed seed, plus named cases.

Many generated records contradict themselves on purpose. The rule must hold for those too.
"""

from decimal import Decimal
from random import Random
from typing import Any

import pytest

from app.contracts.investigations import Source
from app.contracts.portfolio import Fill, Trade
from app.contracts.results import Behaviour
from app.modules.analytics.amounts import RecordError
from app.modules.analytics.autopsy import compare_benchmark, reconstruct
from app.modules.analytics.behaviour import CitedTrade, compare_groups
from app.modules.analytics.strategy import StrategyTrade, evaluate_strategy
from app.modules.rules.versions import CitedRule
from tests.analytics.records import DAY, NOON, at, bar, fill, plan, rule, trade

SEEDS = range(120)
LATER = ["12:00:01", "12:15", "13:00", "14:30", "2026-12-16T10:00"]
World = dict[str, Any]


def foreign(source: Source) -> Source:
    """The same plan, recorded for another trade."""
    assert source.details
    return source.model_copy(
        update={"details": source.details.model_copy(update={"trade_id": "OTHER"})}
    )


def moment(rng: Random, first: int = 0, last: int = 330) -> str:
    """09:15 to 14:45 in five-minute steps, so that ties and exactly 12:00 are frequent."""
    minutes = 9 * 60 + 15 + 5 * rng.randint(first // 5, last // 5)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def build(key: str, orders: list[Source], segment: str, changes: dict[str, Any]) -> CitedTrade:
    """The record that these fills imply, except for the changes."""
    fills = [source.details for source in orders if isinstance(source.details, Fill)]
    signed = [(fill.quantity if fill.side == "buy" else -fill.quantity, fill) for fill in fills]
    flat = sum(quantity for quantity, _ in signed) == 0
    gross = -sum(quantity * Decimal(fill.price) for quantity, fill in signed)
    values: dict[str, Any] = {
        "trade_id": key,
        "instrument_id": "sim_abc",
        "symbol": "ABC",
        "segment": segment,
        "state": "closed" if flat else "open",
        "opened_at": orders[0].at,
        "closed_at": orders[-1].at if flat else None,
        "gross_pnl": str(gross) if flat else None,
        "fills": fills,
    }
    return CitedTrade(trade=Trade.model_validate(values | changes), evidence=(f"T-{key}",))


def orders(rng: Random, key: str, slot: int | None, *, wrong: bool) -> list[Source]:
    """Purchases and sales of one trade in time order. Some are flat for a while.

    With a slot it is one short trade in that quarter of an hour, so that next entries compare.
    """
    sides = rng.choice(["bs", "bs", "bs", "bbs", "bss", "b", "bsbs"] + ["sb", "bsb"] * wrong)
    times = sorted(rng.sample(range(0, 335, 5), len(sides)))
    if slot is not None:
        sides, times = "bs", [15 * slot, 15 * slot + rng.choice([5, 10])]
    found, held = [], 0
    for n, (side, time) in enumerate(zip(sides, times, strict=True)):
        # A sale takes everything held, unless another sale follows.
        quantity = held if side == "s" and held and sides[n + 1 : n + 2] != "s" else 1
        quantity = quantity if side == "s" else 2
        held += quantity if side == "b" else -quantity
        found.append(
            fill(
                f"{key}-{n}",
                "buy" if side == "b" else "sell",
                quantity,
                f"{rng.randint(95, 105)}.00",
                moment(rng, time, time),
            )
        )
    return found


def rebought_later(filled: list[Source]) -> bool:
    """Flat at as_of and bought again later. Sound in itself, but at as_of it is not."""
    return len(filled) == 4 and filled[1].at <= NOON < filled[3].at and filled[2].at > NOON


def damage(rng: Random, record: CitedTrade) -> CitedTrade:
    """Another time, result or state, or a repeated fill, as long as the contract accepts it."""
    values = record.trade.model_dump()
    kind = rng.randrange(6)
    if kind == 0:
        values["opened_at"] = at(moment(rng))
    elif kind == 1 and values["closed_at"]:
        values["closed_at"] = at(moment(rng))
    elif kind == 2:
        values |= {"state": "open", "closed_at": None, "gross_pnl": None}
    elif kind == 3:
        values |= {"state": "closed", "closed_at": at("12:00"), "gross_pnl": "5.00"}
    elif kind == 4:
        values["fills"] += (values["fills"][0] | {"price": "99.00"},)
    else:
        values["fills"] += (values["fills"][-1],)
    try:
        return CitedTrade(trade=Trade.model_validate(values), evidence=record.evidence)
    except ValueError:
        return record


def world(rng: Random, *, wrong: bool = True) -> World:
    """Inputs of all three functions. Without wrong every record is consistent."""
    trades, strategies, entries = [], [], []
    quiet = rng.random() < 0.5
    for n in range(14 if quiet else rng.randint(1, 14)):
        key = f"X{n:02d}"
        filled = orders(rng, key, n if quiet else None, wrong=wrong)
        while not wrong and rebought_later(filled):
            filled = orders(rng, key, None, wrong=False)
        record = build(key, filled, rng.choice(["intraday"] * 4 + ["delivery"]), {})
        trades.append(record)
        if wrong and rng.random() < (0.02 if quiet else 0.3):
            trades[-1] = damage(rng, record)
        if wrong and rng.random() < (0.02 if quiet else 0.15):
            trades.append(damage(rng, record))
        cited = [
            source.model_copy(update={"available_at": at(rng.choice(LATER))})
            if wrong and rng.random() < 0.1
            else source
            for source in filled
        ]
        entries += [s for s in cited if isinstance(s.details, Fill) and s.details.side == "buy"]
        recorded = plan("90.00", moment(rng, 0, 200), version=rng.choice([1, 1, 2]))
        if wrong and rng.random() < 0.2:
            recorded = foreign(recorded)
        strategies.append(
            StrategyTrade(
                trade_id=key,
                instrument_id="sim_abc",
                fills=tuple(cited),
                plan=rng.choice([recorded, None]),
                bars=tuple(
                    bar(f"B{day}", f"{rng.randint(95, 105)}.00", f"2026-11-{day}T15:30")
                    for day in range(10, 31)
                ),
            )
        )
    rules = [rule(max_entries=3, require_above_sma20=rng.random() < 0.5)]
    if rng.random() < 0.5:
        rules.append(rule(2, rng.choice(["09:15", moment(rng)]), max_entries=8))
    openings = {DAY: at("09:15")} if rng.random() < 0.8 else {}
    return {
        "trades": trades,
        "entries": entries,
        "rules": rules,
        "openings": openings,
        "incomplete": [],
        "strategies": strategies,
    }


def is_later(*times: str | None) -> bool:
    """Same day or the next, and one notation, so the text decides."""
    return any(time is not None and time > NOON for time in times)


def future_source(source: Source) -> bool:
    return is_later(source.at, source.available_at)


def other_trade(rng: Random, record: CitedTrade) -> CitedTrade | None:
    """The same record with another future. None if it was not there yet at as_of."""
    values = record.trade.model_dump()
    kept = [f for f in values["fills"] if not is_later(f["executed_at"])]
    if not kept and is_later(values["opened_at"]) and rng.random() < 0.5:
        return None
    key = record.trade.trade_id
    for n in range(rng.randint(0 if kept else 1, 2)):
        side = rng.choice(["buy", "sell"])
        new = fill(f"{key}-later{n}", "buy", rng.randint(1, 3), "500.00", rng.choice(LATER))
        assert new.details
        kept.insert(rng.randint(0, len(kept)), new.details.model_dump() | {"side": side})
    values["fills"] = tuple(kept)
    if is_later(values["opened_at"]):
        values["opened_at"] = at(rng.choice(LATER))
    if values["closed_at"] is None or is_later(values["closed_at"]):
        values |= rng.choice(
            [
                {"state": "open", "closed_at": None, "gross_pnl": None},
                {"state": "unresolved", "closed_at": None, "gross_pnl": None},
                {"state": "closed", "closed_at": at(LATER[-1]), "gross_pnl": "777.00"},
            ]
        )
    return CitedTrade(trade=Trade.model_validate(values), evidence=record.evidence)


def other_sources(rng: Random, given: tuple[Source, ...], key: str) -> tuple[Source, ...]:
    """Every source not known at as_of is replaced by another. At least one source stays."""
    kept = [source for source in given if not future_source(source)]
    for n in range(rng.randint(0 if kept else 1, 2)):
        kept.append(fill(f"{key}-late{n}", "buy", 2, "500.00", rng.choice(LATER)))
    if kept and rng.random() < 0.3:
        # A known fill ID, seen again later with other details.
        copy = kept[0].model_copy(update={"id": "A-copy", "available_at": at("12:15")})
        assert copy.details
        kept.append(
            copy.model_copy(update={"details": copy.details.model_copy(update={"quantity": 9})})
        )
    return tuple(kept)


def other_future(rng: Random, given: World) -> World:
    trades = []
    for record in given["trades"]:
        copies = [other_trade(rng, record) for _ in range(rng.choice([1, 1, 1, 2]))]
        trades += [copy for copy in copies if copy]
    if rng.random() < 0.5:
        trades.append(trade("NEW", rng.choice(LATER[:2]), "14:40"))
    strategies = []
    for item in given["strategies"]:
        recorded = item.plan
        if recorded is None or future_source(recorded):
            unseen = plan("80.00", rng.choice(LATER), version=5)
            recorded = rng.choice([None, unseen, foreign(unseen)])
        if not all(map(future_source, item.fills)) or rng.random() < 0.5:
            fills = other_sources(rng, item.fills, item.trade_id)
            later = bar("LATE", "900.00", rng.choice(LATER))
            strategies.append(
                item.model_copy(
                    update={"fills": fills, "plan": recorded, "bars": (*item.bars, later)}
                )
            )
    if rng.random() < 0.5:
        strategies.append(
            StrategyTrade(
                trade_id="NEW",
                instrument_id="sim_abc",
                fills=(fill("NEW", "buy", 1, "10.00", "12:15"),),
                plan=None,
            )
        )
    rules = [cited for cited in given["rules"] if not future_source(cited.source)]
    for version in rng.sample([1, 2, 3, 5], rng.randint(0, 2)):
        late = rule(version, rng.choice(LATER), max_entries=1)
        if rng.random() < 0.5:
            # In force long ago, but published only after as_of.
            source = late.source.model_copy(
                update={"at": at("09:15"), "available_at": at("12:15"), "id": "A-late"}
            )
            effective = late.rule.model_copy(update={"effective_at": at("09:15")})
            late = CitedRule(source=source, rule=effective)
        rules.append(late)
    entries = other_sources(rng, tuple(given["entries"]), "E") if given["entries"] else ()
    return {
        "trades": trades,
        "entries": list(entries),
        "rules": rules,
        "openings": given["openings"] | {"2026-12-16": at("2026-12-16T09:15")},
        "incomplete": rng.choice([[], ["2026-12-16"]]),
        "strategies": strategies,
    }


def shuffled(rng: Random, given: World) -> World:
    result = {
        name: rng.sample(rows, len(rows)) if isinstance(rows, list) else rows
        for name, rows in given.items()
    }
    result["strategies"] = [
        item.model_copy(update={"fills": tuple(rng.sample(item.fills, len(item.fills)))})
        for item in result["strategies"]
    ]
    return result


def behaviour(given: World, **options: Any) -> Behaviour:
    return compare_groups(
        given["trades"],
        given["entries"],
        given["rules"],
        given["openings"],
        as_of=NOON,
        incomplete_sessions=given["incomplete"],
        **options,
    )


def outputs(given: World) -> dict[str, Any]:
    """The complete results. F02 lists its trades in input order, so they are sorted here."""
    options: list[dict[str, Any]] = [{}, {"segment": "intraday"}, {"to_date": "2026-12-16"}]
    found: dict[str, Any] = {f"F03 {o}": behaviour(given, **o).model_dump() for o in options}
    strategy = evaluate_strategy(given["strategies"], given["rules"], as_of=NOON).model_dump()
    for name in ("assessments", "unassessed"):
        strategy[name] = sorted(strategy[name], key=lambda row: str(row["trade_id"]))
    found["F02"] = strategy
    for item in given["strategies"]:
        if item.trade_id != "NEW" and not all(map(future_source, item.fills)):
            try:
                result = reconstruct(item.trade_id, item.fills, item.plan, as_of=NOON)
                found[f"F01 {item.trade_id}"] = result.model_dump()
            except RecordError as error:
                found[f"F01 {item.trade_id}"] = str(error)
    return found


def test_nothing_after_as_of_changes_any_output() -> None:
    seen = {"compared": 0, "failed": 0, "sufficient": 0}
    for seed in SEEDS:
        rng = Random(seed)
        given = world(rng)
        expected = outputs(given)
        for _ in range(2):
            changed = shuffled(rng, other_future(rng, given))
            assert outputs(changed) == expected, f"seed {seed}"
        section = expected["F03 {}"]
        seen["compared"] += bool(section["comparisons"][0]["after_win"]["count"])
        seen["failed"] += bool(section["failed_work"])
        seen["sufficient"] += section["comparisons"][0]["sample"] == "sufficient"
    # The generator reaches the interesting states often enough to mean something.
    assert min(seen.values()) >= 5, seen


def rebought(closed: str | None, last: str = "13:00") -> CitedTrade:
    filled = [
        fill("b1", "buy", 1, "100.00", "10:00"),
        fill("s1", "sell", 1, "90.00", "11:00"),
        fill("b2", "buy", 1, "100.00", "11:30" if last < "12:00" else "12:30"),
        fill("s2", "sell", 1, "500.00", last),
    ]
    open_now = {"state": "open", "closed_at": None, "gross_pnl": None}
    return build("X", filled, "intraday", {} if closed else open_now)


def section(*trades: CitedTrade, **options: Any) -> Behaviour:
    return compare_groups(trades, None, None, {}, as_of=NOON, **options)


def figures(result: Behaviour) -> tuple[int, int]:
    return result.comparisons[0].after_win.count, result.comparisons[0].after_loss.count


SOLD = "Trade X: All shares are sold, but the trade is not recorded as closed."


def test_a_trade_flat_at_as_of_and_bought_again_gives_no_figure() -> None:
    result = section(rebought("13:00"))
    assert (figures(result), result.failed_work) == ((0, 0), (SOLD,))
    # What was known at noon is the same whether or not the trade ends later.
    assert section(rebought(None)) == result


@pytest.mark.parametrize("last", ["11:45", "12:00"])
def test_a_trade_flat_for_a_while_and_closed_by_as_of_counts(last: str) -> None:
    filled = [
        fill("b1", "buy", 1, "100.00", "10:00"),
        fill("s1", "sell", 1, "90.00", "11:00"),
        fill("b2", "buy", 1, "100.00", "11:30"),
        fill("s2", "sell", 1, "500.00", last),
    ]
    result = section(build("X", filled, "intraday", {}))
    assert (figures(result), result.failed_work) == ((1, 0), ())
    assert result.comparisons[0].after_win.median == ("6300" if last == "11:45" else "7200")


@pytest.mark.parametrize("state", ["open", "unresolved"])
@pytest.mark.parametrize("sold", ["11:00", "12:00"])
def test_a_sold_trade_not_recorded_as_closed_is_failed_work(state: str, sold: str) -> None:
    filled = [fill("b", "buy", 1, "100.00", "10:00"), fill("s", "sell", 1, "90.00", sold)]
    changes = {"state": state, "closed_at": None, "gross_pnl": None}
    result = section(build("X", filled, "intraday", changes))
    assert (figures(result), result.failed_work) == ((0, 0), (SOLD,))
    # A repeat of the sale is no second sale.
    again = build("X", [*filled, filled[1]], "intraday", changes)
    assert section(again).failed_work == (SOLD,)


@pytest.mark.parametrize("state", ["open", "unresolved"])
def test_a_trade_open_at_as_of_is_silent_with_and_without_its_later_fills(state: str) -> None:
    bought = fill("b", "buy", 2, "100.00", "10:00")
    part = fill("s1", "sell", 1, "90.00", "11:00")
    rest = fill("s2", "sell", 1, "90.00", "12:00:01")
    changes = {"state": state, "closed_at": None, "gross_pnl": None}
    now = section(build("X", [bought, part], "intraday", changes))
    assert (figures(now), now.failed_work) == ((0, 0), ())
    assert section(build("X", [bought, part, rest], "intraday", {})) == now
    assert section(build("X", [bought, part, rest], "intraday", changes)) == now


def test_an_opening_after_as_of_with_shares_held_is_failed_work() -> None:
    held = trade("X", "10:00", None).trade.model_copy(update={"opened_at": at("12:30")})
    result = section(CitedTrade(trade=held, evidence=("T-X",)))
    problem = "Trade X: The opening time does not match the first purchase."
    assert (figures(result), result.failed_work) == ((0, 0), (problem,))


def test_a_sold_trade_not_recorded_as_closed_blocks_every_later_pair() -> None:
    filled = [fill("b", "buy", 1, "100.00", "10:00"), fill("s", "sell", 1, "90.00", "10:05")]
    unclosed = build(
        "X", filled, "intraday", {"state": "open", "closed_at": None, "gross_pnl": None}
    )
    others = [trade("A", "11:00", "11:01"), trade("B", "11:10", "11:11")]
    assert section(*others, build("X", filled, "intraday", {})).comparisons[1].after_win.count == 1
    assert section(*others, unclosed).comparisons[1].after_win.count == 0


@pytest.mark.parametrize("name", ["instrument_id", "symbol"])
def test_copies_that_name_different_instruments_are_a_conflict(name: str) -> None:
    first = trade("X", "10:00", "10:10")
    other = first.model_copy(update={"trade": first.trade.model_copy(update={name: "OTHER"})})
    result = section(first, other)
    assert figures(result) == (0, 0)
    assert result.failed_work == ("Trade X is recorded twice with different details.",)


def test_copies_that_differ_only_after_as_of_are_one_trade() -> None:
    early, late = trade("X", "10:00", None), trade("X", "10:00", "12:30")
    for given in ((early, late), (late, early)):
        assert section(*given) == section(early)
    # A copy that begins after as_of is not there yet.
    done = trade("X", "10:00", "10:30")
    assert section(done, trade("X", "12:30", "13:00")) == section(done)


def test_a_trade_that_begins_after_as_of_is_not_there_yet() -> None:
    assert section(trade("X", "12:00:01", "13:00")) == section()
    assert section(trade("X", "12:00", None)).failed_work == ()
    # The record says it began at noon, but no purchase is known.
    early = trade("X", "12:00:01", None).trade.model_copy(update={"opened_at": NOON})
    result = section(CitedTrade(trade=early, evidence=("T",)))
    assert result.failed_work == ("Trade X: No purchase is recorded.",)
    entered = StrategyTrade(
        trade_id="X",
        instrument_id="sim_abc",
        plan=None,
        fills=(fill("b", "buy", 1, "1.00", "13:00"),),
    )
    none = evaluate_strategy([], [rule()], as_of=NOON)
    assert evaluate_strategy([entered], [rule()], as_of=NOON) == none
    unread = entered.model_copy(update={"fills": ()})
    assert len(evaluate_strategy([unread], [rule()], as_of=NOON).unassessed) == 1


def test_no_reason_mentions_a_later_plan_or_rule() -> None:
    fills = (fill("b", "buy", 1, "100.00", "10:15"), fill("s", "sell", 1, "90.00", "11:00"))
    late = plan("90.00", "12:00:01")
    assert reconstruct("X", fills, late, as_of=NOON) == reconstruct("X", fills, None, as_of=NOON)
    known = StrategyTrade(trade_id="X", instrument_id="sim_abc", fills=fills, plan=None)
    planned = known.model_copy(update={"plan": late})
    assert evaluate_strategy([planned], [rule()], as_of=NOON) == evaluate_strategy(
        [known], [rule()], as_of=NOON
    )
    named = known.model_copy(update={"plan": plan("90.00", "10:00", version=2)})
    for rules in ([rule()], [rule(), rule(2, "12:00:01")]):
        (failed,) = evaluate_strategy([named], rules, as_of=NOON).unassessed
        assert failed.reason == "Rule version 2 of the plan could not be read."
    # A purchase whose execution time lies after as_of is not known, whatever the source says.
    odd = fills[0].model_copy(update={"details": fill("b2", "buy", 1, "1.00", "13:00").details})
    assert reconstruct("X", (*fills, odd), None, as_of=NOON) == reconstruct(
        "X", fills, None, as_of=NOON
    )


@pytest.mark.parametrize(("time", "refused"), [("12:00", True), ("12:00:01", False)])
def test_a_later_plan_of_another_trade_has_the_effect_of_no_plan(time: str, refused: bool) -> None:
    # Bought at 09:20, before the earliest time of 09:30, so the trade is a violation.
    fills = (fill("b", "buy", 1, "100.00", "09:20"), fill("s", "sell", 1, "90.00", "11:00"))
    bare = StrategyTrade(trade_id="X", instrument_id="sim_abc", fills=fills, plan=None)
    recorded = foreign(plan("90.00", time))
    planned = bare.model_copy(update={"plan": recorded})
    result = evaluate_strategy([planned], [rule()], as_of=NOON)
    if refused:
        assert [item.outcome for item in result.unassessed] == ["lookup_failed"]
        with pytest.raises(RecordError, match="another trade"):
            reconstruct("X", fills, recorded, as_of=NOON)
    else:
        assert result == evaluate_strategy([bare], [rule()], as_of=NOON)
        assert [item.state for item in result.assessments] == ["violation"]
        assert reconstruct("X", fills, recorded, as_of=NOON) == reconstruct(
            "X", fills, None, as_of=NOON
        )


@pytest.mark.parametrize(
    ("time", "refused"), [("10:00", True), ("11:00", True), ("12:00", True), ("12:00:01", False)]
)
def test_a_later_source_that_is_no_bar_is_ignored(time: str, refused: bool) -> None:
    # Bought at 10:15. A wrong source from after that, but known at as_of, is not skipped.
    fills = (fill("b", "buy", 1, "100.00", "10:15"), fill("s", "sell", 1, "90.00", "11:00"))
    bars = [
        bar(f"{name}{day}", "100.00", f"2026-12-{day}T15:30", instrument=name)
        for name in ("sim_abc", "sim_index", "sim_other")
        for day in (10, 11)
    ]
    odd = [*bars, plan(None, time)]
    average = [rule(require_above_sma20=True)]

    def strategy(given: list[Source]) -> object:
        item = StrategyTrade(
            trade_id="X", instrument_id="sim_abc", fills=fills, plan=None, bars=tuple(given)
        )
        return evaluate_strategy([item], average, as_of=NOON)

    def benchmark(given: list[Source]) -> object:
        return compare_benchmark("sim_abc", "sim_index", given, as_of=NOON)

    for calculate in (strategy, benchmark):
        if refused:
            with pytest.raises(TypeError, match="bar details"):
                calculate(odd)
        else:
            assert calculate(odd) == calculate(bars)


def observed_later(source: Source) -> Source:
    """Available at 11:00, but its own time is 12:30, after as_of. A fill keeps its execution."""
    return source.model_copy(update={"at": at("12:30"), "available_at": at("11:00")})


@pytest.mark.parametrize("function", ["F01 plan", "F02 plan", "F02 rule", "F03 rule", "F03 entry"])
def test_a_source_dated_after_as_of_is_unknown_even_if_available_before(function: str) -> None:
    # Bought at 11:15, so that a source available at 11:00 would count at entry.
    fills = (fill("b", "buy", 1, "100.00", "11:15"), fill("s", "sell", 1, "90.00", "11:45"))
    bare = StrategyTrade(trade_id="X", instrument_id="sim_abc", fills=fills, plan=None)
    late_plan = observed_later(plan("90.00", "10:00"))
    stricter = rule(2, "09:15", max_entries=1, earliest_entry_ist="11:30")
    late_rule = stricter.model_copy(update={"source": observed_later(stricter.source)})
    first = fill("e1", "buy", 1, "1.00", "10:00")
    late_entry = observed_later(fill("e2", "buy", 1, "1.00", "10:30"))

    def limits(entries: list[Source], rules: list[CitedRule]) -> object:
        return compare_groups([], entries, rules, {}, as_of=NOON)

    results: dict[str, tuple[object, object]] = {
        "F01 plan": (
            reconstruct("X", fills, late_plan, as_of=NOON),
            reconstruct("X", fills, None, as_of=NOON),
        ),
        "F02 plan": (
            evaluate_strategy([bare.model_copy(update={"plan": late_plan})], [rule()], as_of=NOON),
            evaluate_strategy([bare], [rule()], as_of=NOON),
        ),
        "F02 rule": (
            evaluate_strategy([bare], [rule(), late_rule], as_of=NOON),
            evaluate_strategy([bare], [rule()], as_of=NOON),
        ),
        "F03 rule": (limits([first], [late_rule]), limits([first], [])),
        "F03 entry": (limits([first, late_entry], []), limits([first], [])),
    }
    given, without = results[function]
    assert given == without


def test_a_later_rule_does_not_create_an_entry_limit() -> None:
    entries = [fill("b", "buy", 1, "1.00", "10:00")]
    later = rule(1, "12:00:01")
    for rules in ([], [later]):
        (row,) = compare_groups([], entries, rules, {}, as_of=NOON).frequency
        assert row.check is None
    # An opening after as_of is not known either.
    late_opening = compare_groups([], entries, [rule()], {DAY: at("12:30")}, as_of=NOON)
    assert late_opening == compare_groups([], entries, [rule()], {}, as_of=NOON)
