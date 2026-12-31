"""F03. Expected values are worked out by hand from Feature Specifications section 3 and LLD 5."""

import json
from typing import Any

import pytest

from app.contracts.investigations import Report, Source
from app.contracts.portfolio import Fill
from app.contracts.results import Behaviour, Comparison, Frequency, Unavailable
from app.modules.analytics.behaviour import CitedTrade, compare_groups
from app.modules.rules.versions import CitedRule
from tests.analytics.records import DAY, NOON, at, fill, rule, trade

OPENS = {DAY: at("09:15"), "2026-12-14": at("2026-12-14T09:15")}


def run(
    trades: list[CitedTrade],
    entries: list[Source] | None = None,
    rules: list[CitedRule] | None = None,
    **options: Any,
) -> Behaviour:
    given: dict[str, Any] = {"openings": OPENS, "as_of": NOON} | options
    return compare_groups(trades, entries, rules, **given)


def holding(result: Behaviour) -> Comparison:
    return result.comparisons[0]


def sizes(result: Behaviour) -> Comparison:
    return result.comparisons[1]


def counts(comparison: Comparison) -> tuple[int, int]:
    return comparison.after_win.count, comparison.after_loss.count


def alternating(number: int, after_loss: str = "36000.00", win: str = "100.00") -> list[CitedTrade]:
    """Loss, win, loss ... every three minutes. Wins last 60 s and losses 120 s."""
    rows = []
    for n in range(number):
        start = 20 + 3 * n
        lost = n % 2 == 0
        opened = f"{9 + start // 60:02d}:{start % 60:02d}"
        end = start + (2 if lost else 1)
        rows.append(
            trade(
                f"H{n:02d}",
                opened,
                f"{9 + end // 60:02d}:{end % 60:02d}",
                "-100.00" if lost else win,
                value="20000.00" if lost else after_loss,
            )
        )
    return rows


@pytest.mark.parametrize(
    ("after_loss", "difference"),
    [("36000.00", "80.00"), ("20000.00", "0.00"), ("15000.00", "-25.00"), ("20000.10", "0.0005")],
)
def test_entry_values_after_losses_and_wins(after_loss: str, difference: str) -> None:
    result = run(alternating(11, after_loss))
    compared = sizes(result)
    assert counts(compared) == (5, 5)
    assert (compared.after_loss.median, compared.after_win.median) == (after_loss, "20000.00")
    assert (compared.sample, compared.difference_pct) == ("sufficient", difference)
    assert set(compared.evidence) == {f"T-H{n:02d}" for n in range(11)}
    assert result.excluded == 0


def test_holding_times_of_winners_and_losers() -> None:
    compared = holding(run(alternating(10)))
    assert counts(compared) == (5, 5)
    assert (compared.after_win.median, compared.after_loss.median) == ("60", "120")
    assert compared.difference_pct == "100.00"


def test_four_observations_are_not_enough() -> None:
    compared = holding(run(alternating(9)))
    assert counts(compared) == (4, 5)
    assert compared.sample == "insufficient" and compared.after_win.median == "60"
    assert isinstance(compared.difference_pct, Unavailable)


def test_median_of_an_even_group_and_a_rounded_ratio() -> None:
    wins = [
        trade(f"W{n}", f"10:{n:02d}", f"10:{n:02d}:{seconds}")
        for n, seconds in enumerate(("02", "03", "03", "03", "04", "05"))
    ]
    losses = [
        trade(f"L{n}", f"11:{n:02d}", f"11:{n:02d}:{seconds}", "-1.00")
        for n, seconds in enumerate(("01", "02", "03", "04", "05", "06"))
    ]
    compared = holding(run(wins + losses))
    # Middle values 3 and 3, then 3 and 4. 3.5 / 3 - 1 = 16.6666...%
    assert (compared.after_win.median, compared.after_loss.median) == ("3", "3.5")
    assert compared.difference_pct == "16.666667"


def test_zero_median_suppresses_the_ratio() -> None:
    wins = [trade(f"W{n}", f"10:{n:02d}", f"10:{n:02d}") for n in range(5)]
    losses = [trade(f"L{n}", f"11:{n:02d}", f"11:{n:02d}:05", "-1.00") for n in range(5)]
    compared = holding(run(wins + losses))
    assert (compared.sample, compared.after_win.median) == ("sufficient", "0")
    assert isinstance(compared.difference_pct, Unavailable)


@pytest.mark.parametrize(
    ("opened", "reason", "pairs"),
    [("09:59:59", "another trade was open", 0), ("10:00", "tied", 0), ("10:00:01", "", 1)],
)
def test_next_trade_at_the_previous_close(opened: str, reason: str, pairs: int) -> None:
    result = run([trade("A", "09:30", "10:00"), trade("B", opened, "10:10")])
    assert (counts(sizes(result)), result.excluded) == ((pairs, 0), 1 - pairs)
    assert counts(holding(result)) == (2, 0)
    excluded = [line for line in result.sample_limitations if line.startswith("Excluded")]
    assert len(excluded) == 1 - pairs and all(reason in line for line in excluded)


def test_equal_openings_are_a_tie() -> None:
    result = run([trade("A", "09:30", "09:40"), trade("B", "09:30", "10:10")])
    assert result.excluded == 1 and "tied with the previous trade: 1" in str(result)


@pytest.mark.parametrize(
    ("third", "compared"),
    [
        (trade("X", "09:20", "09:30"), True),  # closed exactly at the previous opening
        (trade("X", "09:20", "09:30:01"), False),
        (trade("X", "09:20", None), False),
        (trade("X", "10:05", None), False),  # opened together with the next trade
        (trade("X", "10:05:01", None), True),
        (trade("X", "09:20", None, segment="delivery"), True),
        (trade("X", "2026-12-14T09:20", None), True),
        (trade("X", "09:20", "13:00"), False),  # still open at as_of
    ],
)
def test_a_third_trade_inside_the_pair(third: CitedTrade, compared: bool) -> None:
    pair = [trade("A", "09:30", "10:00"), trade("B", "10:05", "10:10")]
    compared_values = sizes(run([*pair, third]))
    # X itself may precede A only by a tie at 09:30, which never makes another pair.
    assert counts(compared_values) == (int(compared), 0)


def test_every_excluded_trade_counts_once_with_its_reason() -> None:
    result = run(
        [
            trade("A", "2026-12-14T10:00", "2026-12-14T10:10"),
            trade("B", "09:30", "09:40", "0.00"),  # break-even, and in another session than A
            trade("C", "09:45", "09:50"),  # follows a break-even trade
            trade("D", "09:50", "10:00", "0.00"),  # tied and break-even, one reason only
            trade("E", "10:05", None),
            trade("F", "10:10", "10:20", "0.00", segment="delivery"),
        ]
    )
    assert result.excluded == 4
    assert result.sample_limitations[:3] == (
        "Excluded, broke even: 3.",
        "Excluded from next entry values, the previous trade broke even: 1.",
        "Not paired, trades in different sessions: 1.",
    )
    assert counts(holding(result)) == (2, 0)


def test_an_overlap_is_the_reason_before_a_break_even_predecessor() -> None:
    pair = [trade("A", "10:00", "10:10", "0.00"), trade("B", "10:20", "10:30")]
    broke_even = "Excluded from next entry values, the previous trade broke even: 1."
    overlap = "Excluded from next entry values, another trade was open: 1."
    assert run(pair).sample_limitations[1] == broke_even
    limits = run([*pair, trade("X", "10:15", None)]).sample_limitations
    assert limits[1] == overlap and broke_even not in limits


def test_segment_limits_comparisons_but_not_the_entry_count() -> None:
    trades = [
        trade("A", "09:30", "09:40"),
        trade("B", "09:45", "09:50"),
        trade("D", "10:00", "10:20", segment="delivery"),
    ]
    entries = [fill(f"{key}-b", "buy", 1, "20000.00", "09:30") for key in "ABD"]
    delivery = run(trades, entries, [rule()], segment="delivery")
    assert (counts(holding(delivery)), counts(sizes(delivery))) == ((1, 0), (0, 0))
    intraday = run(trades, entries, [rule()], segment="intraday")
    assert (counts(holding(intraday)), counts(sizes(intraday))) == ((2, 0), (1, 0))
    assert [day.entries for result in (delivery, intraday) for day in result.frequency] == [3, 3]


def test_default_range_is_thirty_replay_days() -> None:
    result = run(
        [
            trade("OUT", "2026-11-15T10:00", "2026-11-15T10:10"),
            trade("IN", "2026-11-16T10:00", "2026-11-16T10:10"),
            trade("LATE", "11:00", "12:00:01"),
        ]
    )
    assert (result.from_date, result.to_date) == ("2026-11-16", "2026-12-15")
    assert holding(result).evidence == ("T-IN",)
    narrow = run([trade("A", "10:00", "10:10")], from_date="2026-12-01", to_date="2026-12-14")
    assert narrow.sample_limitations[0] == "No closed trade was found in this period."


def test_fills_that_contradict_the_stored_result_are_failed_work() -> None:
    wrong = trade("A", "10:00", "10:10")
    altered = wrong.trade.model_copy(update={"gross_pnl": "101.00"})
    result = run([wrong.model_copy(update={"trade": altered}), trade("B", "10:20", "10:30")])
    assert counts(holding(result)) == (1, 0)
    assert len(result.failed_work) == 1 and "Trade A" in result.failed_work[0]


def test_an_identical_repeat_changes_nothing() -> None:
    trades = alternating(9)
    entries = [
        Source(id=f"E{n}", ref="fixture/e", at=t.trade.opened_at, details=t.trade.fills[0])
        for n, t in enumerate(trades)
    ]
    once = run(trades, entries, [rule()])
    assert counts(holding(once)) == (4, 5) and len(once.frequency) == 1
    # Of two source IDs the first in sorted order is cited, whatever the input order.
    again = trades[1].model_copy(update={"evidence": ("T-H01-again",)})
    double = entries[1].model_copy(update={"id": "E1-again"})
    assert run([again, *trades], [double, *entries], [rule()]) == once
    for repeated in ([*trades, trades[1]], [*trades, again], [*trades, *trades]):
        assert run(repeated, entries, [rule()]) == once
    flat = trade("Z", "13:00", None)
    assert run([*trades, flat, flat], entries, [rule()]) == run([*trades, flat], entries, [rule()])


@pytest.mark.parametrize(
    "second",
    [
        trade("X", "10:20", "10:30", "200.00"),
        trade("X", "10:20", "10:31"),
        trade("X", "10:20", None),
        trade("X", "10:20", "10:30", segment="delivery"),
    ],
)
def test_a_conflicting_repeat_is_refused(second: CitedTrade) -> None:
    first = trade("X", "10:20", "10:30")
    others = [trade("A", "10:00", "10:10"), trade("B", "10:40", "10:50")]
    for repeated in ([first, second], [second, first], [first, second, first]):
        result = run([*others, *repeated])
        assert result.failed_work == ("Trade X is recorded twice with different details.",)
        assert counts(holding(result)) == (2, 0)
        # Trade X lies between A and B, so they are no pair either.
        assert counts(sizes(result)) == (0, 0)


def test_every_copy_of_a_conflicting_trade_blocks_pairs() -> None:
    # One copy closed before A opened, the other never closed.
    copies = [trade("X", "09:30", "09:40"), trade("X", "09:30", None)]
    others = [trade("A", "10:00", "10:10"), trade("B", "10:40", "10:50")]
    assert counts(sizes(run([*others, copies[0]]))) == (2, 0)
    for order in (copies, copies[::-1]):
        assert counts(sizes(run([*others, *order]))) == (0, 0)


def test_conflicting_copies_of_an_open_trade_are_reported() -> None:
    copies = [trade("X", "10:20", None), trade("X", "10:20", None, value="1.00")]
    assert run(copies).failed_work == ("Trade X is recorded twice with different details.",)
    assert run([copies[0], copies[0]]).failed_work == ()
    outside = run(copies, from_date="2026-12-01", to_date="2026-12-14")
    assert outside.failed_work == run(copies, segment="delivery").failed_work == ()


def restated(
    record: CitedTrade, opened: str | None = None, closed: str | None = None
) -> CitedTrade:
    """The same fills under another recorded opening or closing time."""
    times = {"opened_at": opened, "closed_at": closed}
    changes = {name: time for name, time in times.items() if time}
    return record.model_copy(update={"trade": record.trade.model_copy(update=changes)})


@pytest.mark.parametrize(
    ("closed", "problem"),
    [
        ("10:09:59", "The closing time does not match the last sale."),
        ("10:10:01", "The closing time does not match the last sale."),
        # A closing after as_of is not known yet.
        ("12:00:01", "All shares are sold, but the trade is not recorded as closed."),
        ("13:00", "All shares are sold, but the trade is not recorded as closed."),
    ],
)
def test_the_closing_time_must_match_the_last_sale(closed: str, problem: str) -> None:
    result = run([restated(trade("A", "10:00", "10:10"), closed=at(closed))])
    assert counts(holding(result)) == (0, 0)
    assert result.failed_work == (f"Trade A: {problem}",)


@pytest.mark.parametrize("closed", ["11:50", "12:00"])
def test_a_sale_after_as_of_never_closes_a_trade(closed: str) -> None:
    result = run([restated(trade("A", "11:40", "12:30"), closed=at(closed))])
    assert counts(holding(result)) == (0, 0) and len(result.failed_work) == 1
    # A consistent record is simply still open at as_of.
    assert run([trade("A", "11:40", "12:30")]).failed_work == ()


def test_a_trade_bought_and_sold_in_steps_uses_its_first_and_last_fill() -> None:
    record = trade("A", "10:00", "10:10")
    fills = [
        fill("b1", "buy", 1, "10.00", "10:00"),
        fill("b2", "buy", 1, "10.00", "10:02"),
        fill("s1", "sell", 1, "60.00", "10:05"),
        fill("s2", "sell", 1, "60.00", "10:10"),
    ]
    steps = record.trade.model_copy(update={"fills": tuple(source.details for source in fills)})
    for item in (steps, steps.model_copy(update={"fills": steps.fills[::-1]})):
        # 04:40 UTC is 10:10 in India, the same instant.
        result = run([restated(CitedTrade(trade=item, evidence=("T",)), closed=f"{DAY}T04:40:00Z")])
        assert result.failed_work == () and counts(holding(result)) == (1, 0)
        assert holding(result).after_win.median == "600"


@pytest.mark.parametrize(
    ("opened", "closed"),
    [
        ("10:30", None),  # really opened at 10:20
        ("10:45", "10:55"),
        ("12:30", "12:40"),  # after as_of
        ("2026-12-14T10:20", None),  # another session
        ("10:15", "10:16"),
    ],
)
def test_a_trade_with_wrong_times_still_blocks_the_pair(opened: str, closed: str | None) -> None:
    others = [trade("A", "10:18", "10:19"), trade("B", "10:28", "10:29")]
    wrong = restated(trade("X", "10:20", "10:50"), at(opened), closed and at(closed))
    result = run([*others, wrong])
    assert len(result.failed_work) == 1 and "Trade X" in result.failed_work[0]
    assert counts(holding(result)) == (2, 0) and counts(sizes(result)) == (0, 0)


def test_the_earlier_of_two_opening_times_blocks_the_pair() -> None:
    others = [trade("A", "10:18", "10:19"), trade("B", "10:28", "10:29")]
    wrong = restated(trade("X", "10:35", "10:50"), at("10:25"))
    assert counts(sizes(run([*others, wrong]))) == (0, 0)


def test_a_failed_trade_blocks_until_the_later_of_its_two_ends() -> None:
    others = [trade("A", "10:20", "10:21"), trade("B", "10:30", "10:31")]
    sound = trade("X", "10:00", "10:10")
    late = run([*others, restated(sound, closed=at("10:50"))])
    assert len(late.failed_work) == 1 and counts(sizes(late)) == (0, 0)
    # A wrong result says nothing about time, and a repeated sale is no second sale.
    twice = (*sound.trade.fills, sound.trade.fills[-1])
    wrong = sound.trade.model_copy(update={"gross_pnl": "1.00", "fills": twice})
    ended = run([*others, sound.model_copy(update={"trade": wrong})])
    assert len(ended.failed_work) == 1 and counts(sizes(ended)) == (1, 0)


def test_a_trade_recorded_closed_with_shares_left_is_refused_and_still_blocks() -> None:
    others = [trade("A", "10:20", "10:21"), trade("B", "10:30", "10:31")]
    future = restated(trade("X", "10:00", "12:30"), closed=at("10:10"))
    # Two bought at 10, one sold at 120. The cash flow of 100 equals the recorded result.
    fills = (fill("b", "buy", 2, "10.00", "10:00"), fill("s", "sell", 1, "120.00", "10:10"))
    left = trade("X", "10:00", "10:10").trade.model_copy(
        update={"fills": tuple(source.details for source in fills)}
    )
    for wrong in (future, CitedTrade(trade=left, evidence=("T-X",))):
        result = run([*others, wrong])
        assert result.failed_work == ("Trade X: The fills do not match the recorded result.",)
        assert counts(holding(result)) == (2, 0) and counts(sizes(result)) == (0, 0)


def test_the_first_purchase_is_found_by_time_and_not_by_text() -> None:
    # 04:30 UTC is 10:00 in India. As text it sorts before 09:50.
    others = [trade("A", "09:45", "09:46"), trade("B", "09:55", "09:56")]
    first = fill("b1", "buy", 1, "10.00", "09:50").details
    again = fill("b2", "buy", 1, "10.00", "10:00").details
    assert isinstance(first, Fill) and isinstance(again, Fill)
    again = again.model_copy(update={"executed_at": f"{DAY}T04:30:00Z"})
    held = trade("X", "10:05", None).trade.model_copy(update={"fills": (again, first)})
    result = run([*others, CitedTrade(trade=held, evidence=("T-X",))])
    assert len(result.failed_work) == 1 and counts(sizes(result)) == (0, 0)


def test_a_sale_before_the_purchase_counts_as_a_possible_opening() -> None:
    others = [trade("A", "09:45", "09:46"), trade("B", "09:55", "09:56")]
    sold = fill("s", "sell", 1, "10.00", "09:50").details
    bought = fill("b", "buy", 2, "10.00", "10:05").details
    held = trade("X", "10:05", None).trade.model_copy(update={"fills": (sold, bought)})
    result = run([*others, CitedTrade(trade=held, evidence=("T-X",))])
    assert len(result.failed_work) == 1 and counts(sizes(result)) == (0, 0)


def test_a_failure_is_reported_when_only_the_first_purchase_lies_in_the_range() -> None:
    sold = fill("s", "sell", 1, "10.00", "2026-12-10T10:00").details
    bought = fill("b", "buy", 2, "10.00", "2026-12-12T10:00").details
    record = trade("X", "2026-12-14T10:05", None).trade.model_copy(update={"fills": (sold, bought)})
    given = [CitedTrade(trade=record, evidence=("T-X",))]
    assert len(run(given, from_date="2026-12-12", to_date="2026-12-12").failed_work) == 1
    assert run(given, from_date="2026-12-11", to_date="2026-12-11").failed_work == ()


def test_a_wrong_opening_date_does_not_hide_the_failure() -> None:
    wrong = restated(trade("X", "10:20", "10:50"), at("2026-11-01T10:20"))
    assert len(run([wrong]).failed_work) == 1


def test_a_delivery_trade_never_joins_a_pair() -> None:
    delivery = trade("D", "10:20", "10:30", segment="delivery")
    result = run([trade("A", "10:00", "10:10"), delivery, trade("B", "10:40", "10:50")])
    assert counts(holding(result)) == (3, 0)
    assert counts(sizes(result)) == (1, 0) and set(sizes(result).evidence) == {"T-A", "T-B"}


def test_the_opening_time_must_match_the_first_purchase() -> None:
    record = trade("A", "10:00", "10:10")
    for wrong in ("09:00", "10:05"):
        result = run([restated(record, at(wrong))])
        assert counts(holding(result)) == (0, 0)
        assert result.failed_work == (
            "Trade A: The opening time does not match the first purchase.",
        )
    # The same instant in another notation is no difference.
    assert counts(holding(run([restated(record, "2026-12-15T04:30:00Z")]))) == (1, 0)


def orders(number: int, time: str = "10:00") -> list[Source]:
    return [fill(f"e{n}", "buy", 1, "10.00", time) for n in range(number)]


def day(result: Behaviour) -> Frequency:
    (row,) = result.frequency
    return row


def test_one_order_in_three_fills_is_one_entry() -> None:
    parts = [fill(f"e{n}", "buy", 1, "10.00", f"10:0{n}", order="one") for n in range(3)]
    row = day(run([], [*parts, parts[0], fill("s", "sell", 3, "10.00", "11:00")], [rule()]))
    assert (row.entries, row.evidence) == (1, ("S-e0", "S-e1", "S-e2"))


@pytest.mark.parametrize(("number", "state"), [(4, "pass"), (5, "pass"), (6, "violation")])
def test_entry_limit_is_inclusive(number: int, state: str) -> None:
    check = day(run([], orders(number), [rule()])).check
    assert check and (check.state, check.observed, check.threshold) == (state, number, 5)
    assert (check.rule_version, check.evidence) == (1, ("R1",))


@pytest.mark.parametrize(("time", "version"), [("09:15", 2), ("09:15:01", 1)])
def test_the_version_at_the_open_judges_the_session(time: str, version: int) -> None:
    check = day(run([], orders(3), [rule(), rule(2, time, max_entries=2)])).check
    assert check and check.rule_version == version
    assert check.state == ("violation" if version == 2 else "pass")


def test_a_version_announced_early_waits_until_it_is_effective() -> None:
    later = rule(2, "09:15:01", max_entries=2)
    source = later.source.model_copy(update={"at": at("2026-12-14T09:15")})
    check = day(run([], orders(3), [rule(), later.model_copy(update={"source": source})])).check
    assert check and check.rule_version == 1


def test_two_contents_of_one_rule_version_leave_the_limit_unknown() -> None:
    rules = [rule(), rule(max_entries=2)]
    for order in (rules, rules[::-1]):
        row = day(run([], orders(3), order))
        assert row.check and (row.entries, row.check.state) == (3, "unknown")
        assert "recorded twice" in str(row.check)


def test_unknown_limits_differ_from_no_limit() -> None:
    unread = day(run([], orders(9), None)).check
    assert unread and (unread.state, unread.observed) == ("unknown", 9)
    closed_book = day(run([], orders(9), [rule()], openings={})).check
    assert closed_book and closed_book.state == "unknown" and "opening time" in str(closed_book)
    assert day(run([], orders(9), [])).check is None
    assert day(run([], orders(9), [rule(time="09:16")])).check is None
    assert day(run([], orders(9), [rule(time="2026-12-16T09:15")], openings={})).check is None


def test_an_incomplete_session_is_named_and_never_counted() -> None:
    open_trade = trade("A", "2026-12-14T10:00", None)
    entries = [*orders(2), fill("other", "buy", 1, "10.00", "2026-12-14T09:30")]
    result = run([open_trade], entries, [rule()])
    assert [row.session for row in result.frequency] == [DAY]
    assert "2026-12-14 are not shown" in str(result.sample_limitations)
    named = run([], orders(2), [rule()], incomplete_sessions=[DAY])
    assert named.frequency == () and f"{DAY} are not shown" in str(named.sample_limitations)
    unread = run([open_trade], None, [rule()])
    assert unread.frequency == () and "could not be read" in str(unread.sample_limitations)


def test_open_trades_count_as_entries() -> None:
    entries = [fill("A-b", "buy", 1, "20000.00", "10:00")]
    assert day(run([trade("A", "10:00", None)], entries, [rule()])).entries == 1


def test_sessions_use_the_india_date_and_only_the_range() -> None:
    late = fill("n", "buy", 1, "10.00", "10:00")
    assert late.details
    moved = late.details.model_copy(update={"executed_at": "2026-12-13T19:00:00Z"})
    source = late.model_copy(update={"details": moved, "at": "2026-12-13T19:00:00Z"})
    source = source.model_copy(update={"available_at": None})
    assert day(run([], [source], [rule()])).session == "2026-12-14"
    assert run([], [source], [rule()], from_date=DAY).frequency == ()
    assert run([], orders(1, "12:00:01"), [rule()]).frequency == ()


def test_result_fits_the_full_report_contract_and_names_no_motive() -> None:
    trades = alternating(11)
    entries = [fill(f"H{n:02d}-b", "buy", 1, "1.00", "10:00") for n in range(11)]
    result = run(trades, entries, [rule()])
    cited = [s.model_dump(mode="json") for s in (*entries, rule().source)]
    cited += [
        {"id": f"T-H{n:02d}", "ref": f"fixture/H{n:02d}", "at": at("10:00")} for n in range(11)
    ]
    report = {
        "investigation_id": "inv",
        "thread_id": "th",
        "trace_id": "tr",
        "revision": 1,
        "status": "completed",
        "mode": "offline_replay",
        "as_of": NOON,
        "workflows": ["F03"],
        "findings": [],
        "sources": cited,
        "limitations": [],
        "workflow_results": {"F03": result.model_dump(mode="json")},
    }
    Report.model_validate_json(json.dumps(report))
    text = json.dumps(report).lower()
    for word in ("because", "revenge", "emotion", "fear", "greed", "caused", "tilt"):
        assert word not in text
