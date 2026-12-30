"""P1-02-C05: the contract accepts only text, times and amounts that PostgreSQL can hold.

Each rejection sits beside a close valid value.
"""

import copy
import json
import re
import time
from decimal import Decimal
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from pydantic import BaseModel, ValidationError

from app.contracts import common as c
from app.contracts import investigations as jobs
from app.contracts import paper as p
from app.contracts import portfolio as a
from app.contracts import results as r
from app.contracts.events import Event
from tests.contracts.test_corrections import MISSING, accept, guard
from tests.contracts.test_openapi import DOCUMENT, valid
from tests.contracts.test_wire import BLOCKS, BUY, F05, NOW, ROOT, example, reject

TOP = "99999999999999.999999"

# Text


def set_path(data: Any, path: str, value: object) -> Any:
    data = copy.deepcopy(data)
    *parents, last = [int(key) if key.isdigit() else key for key in path.split(".")]
    node = data
    for key in parents:
        node = node[key]
    node[last] = value
    return data


CLAIMS = {"workflows": ["F04"], "inputs": {"F04": {"claims": ["Up 1%?", "Down 2%?"]}}}
TEXTS: list[tuple[type[BaseModel], str, Any, str]] = [
    (jobs.InvestigationCommand, "InvestigationCommand", {"question": "x"}, "question"),
    (jobs.InvestigationCommand, "InvestigationCommand", CLAIMS, "inputs.F04.claims.1"),
    (
        jobs.InvestigationCommand,
        "InvestigationCommand",
        {"workflows": ["F04"], "inputs": {"F04": {"claim": "Up?"}}},
        "inputs.F04.claim",
    ),
    (
        jobs.ClarifyCommand,
        "ClarifyCommand",
        {"expected_revision": 1, "field": "claim", "value": "Up?"},
        "value",
    ),
    (c.Login, "Login", {"login": "learner", "password": "synthetic"}, "login"),
    (c.Login, "Login", {"login": "learner", "password": "synthetic"}, "password"),
    (c.Error, "Error", json.loads(BLOCKS[9]), "message"),
    (jobs.Investigation, "Investigation", example("completed"), "limitations.0"),
    (
        jobs.Investigation,
        "Investigation",
        example("completed"),
        "workflow_results.F01.hypothetical_sale.execution_uncertainty",
    ),
    (
        jobs.Investigation,
        "Investigation",
        example("missing-stop"),
        "workflow_results.F02.assessments.0.rules.0.limit_excess.reason",
    ),
]


@pytest.mark.parametrize(("model", "name", "data", "path"), TEXTS)
def test_text_rejects_nul_at_any_depth(
    model: type[BaseModel], name: str, data: Any, path: str
) -> None:
    for good in ("a", "é 漢字 😀", "one\n\ttwo\r\n", " a ", "\u2028a", "\ufffd"):
        changed = set_path(data, path, good)
        accept(model, changed)
        assert valid(name, changed), good
    for bad in ("a\0b", "\0", "\0a", "a\0", "a\n\0", "😀\0"):
        changed = set_path(data, path, bad)
        reject(model, changed)
        assert not valid(name, changed), bad


def test_nul_cannot_enter_through_identifiers_or_keys() -> None:
    accept(jobs.InvestigationPath, {"id": "inv_é"})
    reject(jobs.InvestigationPath, {"id": "inv\0"})
    reject(a.TradesQuery, {"symbol": "ABC\0"})
    reject(a.TradesQuery, {"cursor": "\0"})
    reject(jobs.InvestigationCommand, {"question": "x", "a\0": 1})


@pytest.mark.parametrize("value", ["a\ud800", "\udfff", "a\ud800b"])
def test_lone_surrogates_are_rejected_before_storage(value: str) -> None:
    """Text that UTF-8 cannot encode. A complete pair is ordinary text."""
    for model, data in (
        (jobs.InvestigationCommand, {"question": value}),
        (jobs.InvestigationPath, {"id": value}),
        (c.Login, {"login": value, "password": "synthetic"}),
        (c.Login, {"login": "learner", "password": value}),
    ):
        with pytest.raises(ValidationError):
            model.model_validate(data)
        reject(model, data)
    command = jobs.InvestigationCommand.model_validate_json('{"question":"\\ud83d\\ude00"}')
    assert command.question == "😀"


def test_text_errors_do_not_repeat_the_value() -> None:
    for model, data in (
        (jobs.InvestigationCommand, {"question": "canary\0"}),
        (c.Login, {"login": "canary\0", "password": "synthetic"}),
        (c.Login, {"login": "learner", "password": "canary\0"}),
        (jobs.InvestigationCommand, {"question": "x", "as_of": "0001-01-01T00:00:00+05:30"}),
    ):
        with pytest.raises(ValidationError) as caught:
            model.model_validate(data)
        shown = str(caught.value) + str(caught.value.errors(include_input=False))
        assert "canary" not in shown and "0001-01-01" not in shown
    # The public error names only the field and a code.
    error = dict(json.loads(BLOCKS[9]), code="VALIDATION_ERROR")
    for path in ("question", "login", "as_of", "inputs.F04.claims", "inputs.F05.quantity"):
        accept(c.Error, dict(error, fields=[dict(path=path, code="invalid")]))


# Time: from 0001-01-01T00:00:00Z to 9999-12-31T18:29:59.999999Z


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("0001-01-01T00:00:00Z", True),
        ("0001-01-01T05:30:00+05:30", True),
        ("0001-01-01T05:29:59.999999+05:30", False),
        ("0001-01-01T00:00:00+05:30", False),
        ("0001-01-01T00:00:00-23:59", True),
        ("0001-01-01T23:58:59+23:59", False),
        ("9999-12-31T18:29:59.999999Z", True),
        ("9999-12-31T18:30:00Z", False),
        ("9999-12-31T23:59:59.999999+05:30", True),
        ("9999-12-31T23:59:59-05:30", False),
        ("9999-12-31T23:59:59.999999+23:59", True),
        ("9999-12-30T18:31:00-23:59", False),
        ("9999-12-30T18:30:59.999999-23:59", True),
        ("0000-12-31T23:59:59Z", False),
        ("1969-12-31T23:59:59-12:00", True),
        ("2024-02-29T00:00:00+14:00", True),
        ("2026-12-15T10:15:00+05:30", True),
    ],
)
def test_instants_convert_to_utc_and_india(value: str, ok: bool) -> None:
    check = accept if ok else reject
    check(jobs.InvestigationCommand, {"question": "x", "as_of": value})
    check(a.PortfolioQuery, {"as_of": value})
    check(p.Advance, {"expected_revision": 1, "to": value})
    check(a.RuleCommand, dict(json.loads(BLOCKS[2]), effective_at=value))
    if ok:
        assert c.session_date(value)


# Money: NUMERIC(20,6) holds at most 99999999999999.999999


FILL = json.loads(BLOCKS[1])["items"][0]["fills"][0]
LIMITS = [
    # Exactly the largest amount, then one step over.
    (1, TOP, True),
    (3, "33333333333333.333333", True),
    (3, "33333333333333.333334", False),
    (2, "49999999999999.999999", True),
    (2, "50000000000000", False),
    (499_999_999_999, "200.00", True),
    (500_000_000_000, "200.00", False),
    (2**53 - 1, "0.000001", True),
    # The largest quantity, just under and just over.
    (2**53 - 1, "0.011102", True),
    (2**53 - 1, "0.011103", False),
    (2**53 - 1, TOP, False),
]


@pytest.mark.parametrize(("quantity", "price", "ok"), LIMITS)
def test_quantity_times_price_must_fit(quantity: int, price: str, ok: bool) -> None:

    assert (int(Decimal(price).scaleb(6)) * quantity < 10**20) == ok
    check = accept if ok else reject
    check(a.Fill, dict(FILL, quantity=quantity, price=price))
    check(p.Receipt, dict(json.loads(BLOCKS[5]), quantity=quantity, price=price))
    proposal = dict(F05, quantity=quantity, entry=price, stop="0.000001")
    check(jobs.GuardInput, proposal)
    check(jobs.InvestigationCommand, {"workflows": ["F05"], "inputs": {"F05": proposal}})


def position(**changes: Any) -> dict[str, Any]:
    row = dict(
        trade_id="t",
        instrument_id="i",
        symbol="ABC",
        segment="delivery",
        state="open",
        open_qty=2,
        average_entry="10",
        mark="10",
        mark_at=NOW,
        source="simulator-v1",
        unrealised_gross_pnl="0",
    )
    return {**row, **changes}


def test_position_values_must_fit() -> None:
    accept(a.Position, position())
    for key in ("mark", "average_entry"):
        accept(a.Position, position(**{key: "49999999999999.999999"}))
        reject(a.Position, position(**{key: "50000000000000"}))
    unknown = dict(mark=None, mark_at=None, source=None, unrealised_gross_pnl=None)
    accept(a.Position, position(**unknown))
    reject(a.Position, position(**unknown, average_entry="50000000000000"))


def test_trade_totals_must_fit() -> None:
    trade = json.loads(BLOCKS[1])["items"][0]
    buy, sell = trade["fills"]
    half = dict(buy, quantity=1, price="50000000000000")
    under = dict(half, price="49999999999999.999999", fill_id="f3")
    accept(a.Trade, dict(trade, fills=[half, under, sell]))
    reject(a.Trade, dict(trade, fills=[half, dict(half, fill_id="f3"), sell]))
    # Purchases and proceeds are separate totals.
    accept(a.Trade, dict(trade, fills=[half, dict(half, fill_id="f3", side="sell")]))
    both = [dict(half, fill_id=f"s{i}", side="sell") for i in range(2)]
    reject(a.Trade, dict(trade, fills=[buy, *both]))


def test_report_timeline_totals_must_fit() -> None:
    data = example("missing-stop")
    accept(jobs.Report, data)
    extra = copy.deepcopy(data["sources"][0])
    extra["id"] = "E4"
    extra["details"].update(fill_id="f4", quantity=1, price="99999999850000")
    data["sources"].append(extra)
    data["workflow_results"]["F01"]["timeline"] = ["E1", "E4", "E2"]
    data["findings"][0]["evidence"] = ["E1", "E4", "E2"]
    reject(jobs.Report, data)
    extra["details"]["price"] = "99999999849999.999999"
    accept(jobs.Report, data)


def test_preview_command_has_no_invented_limit() -> None:
    """The price is unknown here. API section 4 gives the service check and its 422."""
    accept(p.PreviewCommand, dict(BUY, quantity=2**53 - 1))
    reject(p.PreviewCommand, dict(BUY, quantity=2**53))
    error = dict(json.loads(BLOCKS[9]), code="VALIDATION_ERROR")
    accept(c.Error, dict(error, fields=[dict(path="quantity", code="out_of_range")]))


def test_an_amount_that_does_not_fit_is_unavailable_not_missing() -> None:
    section = guard(None, "unknown", MISSING)
    accept(r.Guard, section)
    checks = section["checks"]
    reject(r.Guard, dict(section, checks=[c for c in checks if c["rule"] != "planned_risk"]))
    without = [{k: v for k, v in c.items() if k != "actual"} for c in checks]
    reject(r.Guard, dict(section, checks=without))
    reject(r.Guard, guard("100000000000000", "violation", "99999999999000"))
    accept(r.Guard, guard(TOP, "violation", "99999999998999.999999"))


# W03-D1: stored errors


def test_error_lengths_count_code_points() -> None:
    error = json.loads(BLOCKS[9])
    for key, limit in (("code", 64), ("message", 500)):
        for letter in ("A", "é", "😀"):
            good, bad = (dict(error, **{key: letter * size}) for size in (limit, limit + 1))
            accept(c.Error, good)
            reject(c.Error, bad)
            assert valid("Error", good) and not valid("Error", bad)
    for change in ({"code": "A B"}, {"code": ""}, {"message": " \n"}, {"message": ""}):
        reject(c.Error, {**error, **change})


# The exported document


def test_export_states_the_storage_limits() -> None:
    about = DOCUMENT["info"]["description"]
    for text in (
        "0001-01-01T00:00:00Z",
        "9999-12-31T18:29:59.999999Z",
        "U+0000",
        "surrogate",
        "99999999999999.999999",
    ):
        assert text in about
    plan = DOCUMENT["components"]["schemas"]["Plan"]["description"]
    assert "Only when no plan is named for it" in " ".join(plan.split())


def test_every_exported_string_excludes_nul() -> None:
    """A new text field cannot leave the rule out, however deeply it is nested."""

    def strings(node: Any) -> Any:
        if isinstance(node, dict):
            if node.get("type") == "string" and not {"enum", "const"} & node.keys():
                yield node
            for child in node.values():
                yield from strings(child)
        elif isinstance(node, list):
            for child in node:
                yield from strings(child)

    found = [s for schema in DOCUMENT["components"]["schemas"].values() for s in strings(schema)]
    assert len(found) > 100
    for node in found:
        for value in ("\0", "a\0", "\0a", "1\0"):
            assert not Draft202012Validator(node).is_valid(value), node


def test_no_exported_pattern_backtracks_quadratically() -> None:
    """Browsers use a backtracking engine like this one, and response text has no length limit.

    At this length a quadratic pattern takes seconds and a linear one a few milliseconds.
    """
    patterns = {
        json.loads(found)
        for found in re.findall(r'"pattern": ("(?:[^"\\]|\\.)*")', json.dumps(DOCUMENT))
    }
    assert len(patterns) > 10
    stream = "/api/v1/investigations/"
    for pattern in patterns:
        for start, unit in (("", "a"), ("", "0"), ("", "1"), ("", " "), ("", "a/"), (stream, "a")):
            text = start + unit * (20_000 // len(unit)) + "\0"
            began = time.process_time()
            assert not re.search(pattern, text)
            assert time.process_time() - began < 1, pattern


def _shown(model: type[BaseModel], data: Any) -> str:
    """Everything an exception says, except the keys in loc and the input that errors() returns."""
    with pytest.raises(ValidationError) as caught:
        model.model_validate_json(json.dumps(data))
    errors = caught.value.errors()
    return str(caught.value) + "".join(f"{e['msg']}{e.get('ctx')}" for e in errors)


CANARY = "CANARY-7f"
COMPLETED, F05_REPORT = (
    example("completed"),
    json.loads((ROOT / "contracts/examples/f05-violation.json").read_text(encoding="utf-8")),
)
UNKNOWN_RULE = copy.deepcopy(COMPLETED)
UNKNOWN_RULE["workflow_results"]["F02"]["assessments"][0]["rules"][0]["rule"] = CANARY
UNKNOWN_CHECK = copy.deepcopy(F05_REPORT)
UNKNOWN_CHECK["workflow_results"]["F05"]["checks"][0]["rule"] = CANARY
FRAME = {"id": 1, "event": "queued", "data": {"investigation_id": "inv"}}


@pytest.mark.parametrize(
    ("model", "data"),
    [
        (p.PreviewCommand, BUY | {"side": CANARY}),
        (p.PreviewCommand, BUY | {"stop": CANARY}),
        (p.PreviewCommand, {"instrument_id": CANARY}),
        (p.PreviewCommand, CANARY),
        (jobs.ClarifyCommand, {"expected_revision": 1, "field": CANARY, "value": "x"}),
        (jobs.ClarifyCommand, {"expected_revision": 1, "field": "as_of", "value": CANARY}),
        (jobs.ClarifyCommand, [CANARY]),
        (jobs.Investigation, COMPLETED | {"status": CANARY}),
        (jobs.Investigation, UNKNOWN_RULE),
        (jobs.Investigation, UNKNOWN_CHECK),
        (jobs.Investigation, CANARY),
        (Event, FRAME | {"event": CANARY}),
        (Event, FRAME | {"data": CANARY}),
        (Event, CANARY),
        (p.Preview, {"checks": [{"rule": CANARY}]}),
    ],
)
def test_refused_values_are_absent_from_exception_text(model: type[BaseModel], data: Any) -> None:
    assert CANARY not in _shown(model, data)


def test_an_unknown_key_still_appears_in_exception_text() -> None:
    """A known limit. The access layer must never log or return a validation exception as text."""
    assert CANARY in _shown(p.PreviewCommand, BUY | {CANARY: 1})
