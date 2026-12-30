"""Dashboard market reads: bounded queries, one visible series and safe provenance."""

import copy
import json
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from app.contracts import common as c
from app.contracts import market as mk
from tests.contracts.test_openapi import DOCUMENT, valid
from tests.contracts.test_wire import BLOCKS, ROOT, reject

QUERY = {
    "instrument_id": "sim_abc",
    "interval": "1d",
    "from_date": "2026-12-10",
    "to_date": "2026-12-15",
}


def load(name: str) -> Any:
    return json.loads((ROOT / f"contracts/examples/{name}.json").read_text(encoding="utf-8"))


CANDLES = load("market-candles")
BAR = CANDLES["bars"][0]


def with_bars(*changes: dict[str, Any], **top: Any) -> dict[str, Any]:
    bars = [BAR | {"id": f"b{n}"} | change for n, change in enumerate(changes)]
    data: dict[str, Any] = CANDLES | {"bars": bars} | top
    return data


def accept(model: type[BaseModel], data: Any) -> None:
    model.model_validate_json(json.dumps(data))


def problems(model: type[BaseModel], data: Any) -> list[tuple[Any, str]]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate_json(json.dumps(data))
    # An optional field also reports its unused null branch.
    found = [error for error in caught.value.errors() if error["type"] != "none_required"]
    return [(error["loc"][:1], error["type"]) for error in found]


def test_documented_answers_are_the_published_examples() -> None:
    names = ("market-instruments", "market-candles", "market-candles-422")
    assert [json.loads(block) for block in BLOCKS[-3:]] == [load(name) for name in names]


def test_empty_and_unavailable_answers_differ() -> None:
    empty, unavailable = load("market-candles-empty"), load("market-candles-unavailable")
    for data in (empty, unavailable):
        accept(mk.Candles, data)
        assert data["bars"] == []
    assert empty["series"] == CANDLES["series"]
    assert unavailable["series"] is None


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"to_date": "2026-12-10"},
        {"interval": "1m", "to_date": "2026-12-11"},
        {"from_date": "2026-01-01", "to_date": "2027-01-01"},
        {"as_of": "2026-12-15T12:00:00+05:30"},
        {"as_of": "2026-12-15T06:30:00Z"},
        {"from_date": "9999-12-31", "to_date": "9999-12-31"},
    ],
)
def test_candles_query_accepts(change: dict[str, Any]) -> None:
    accept(mk.CandlesQuery, QUERY | change)


@pytest.mark.parametrize("name", sorted(QUERY))
def test_candles_query_requires_every_bound(name: str) -> None:
    query = {key: value for key, value in QUERY.items() if key != name}
    assert problems(mk.CandlesQuery, query) == [((name,), "missing")]


@pytest.mark.parametrize(
    ("change", "field", "kind"),
    [
        ({"to_date": "2026-12-09"}, "to_date", "conflict"),
        ({"interval": "1m", "to_date": "2026-12-12"}, "to_date", "out_of_range"),
        ({"from_date": "2026-01-01", "to_date": "2027-01-02"}, "to_date", "out_of_range"),
        ({"interval": "5m"}, "interval", "literal_error"),
        ({"interval": "1M"}, "interval", "literal_error"),
        ({"interval": "event"}, "interval", "literal_error"),
        ({"from_date": "2026-02-30"}, "from_date", "value_error"),
        ({"as_of": "2026-12-15T12:00:00 05:30"}, "as_of", "string_pattern_mismatch"),
        ({"as_of": None}, "as_of", "value_error"),
        ({"instrument_id": "sim abc"}, "instrument_id", "string_pattern_mismatch"),
        ({"instrument_id": ""}, "instrument_id", "string_pattern_mismatch"),
        ({"provider": "x"}, "provider", "extra_forbidden"),
        ({"account_id": "x"}, "account_id", "extra_forbidden"),
        # A list is refused, but the model rarely sees one. FastAPI keeps the last value of a
        # repeated parameter by default, so the shared query check of P2-01 must refuse repeats.
        ({"interval": ["1d", "1d"]}, "interval", "literal_error"),
        ({"to_date": ["2026-12-15"] * 2}, "to_date", "string_type"),
    ],
)
def test_candles_query_refuses(change: dict[str, Any], field: str, kind: str) -> None:
    assert problems(mk.CandlesQuery, QUERY | change) == [((field,), kind)]


def test_range_errors_are_issue_codes_for_to_date() -> None:
    for code in ("conflict", "out_of_range"):
        c.FieldIssue.model_validate({"path": "to_date", "code": code})
    for path in ("query", "symbol_prefix", "interval", "instrument_id", "as_of", "from_date"):
        c.FieldIssue.model_validate({"path": path, "code": "duplicate"})


def test_symbol_prefix() -> None:
    accept(mk.InstrumentsQuery, {})
    for value in ("A", "%", "A_", "M&M", "x" * 32):
        accept(mk.InstrumentsQuery, {"symbol_prefix": value})
    for bad in ("", " ", "A B", "A\0", "x" * 33, None, ["A", "A"]):
        reject(mk.InstrumentsQuery, {"symbol_prefix": bad})
    reject(mk.InstrumentsQuery, {"limit": 5})


def test_instruments_are_distinct_ordered_and_bounded() -> None:
    row = load("market-instruments")["items"][0]
    rows = [row | {"instrument_id": f"i{n:03}", "symbol": f"S{n:03}"} for n in range(101)]
    listing = load("market-instruments")
    accept(mk.InstrumentList, listing | {"items": rows[:100]})
    accept(mk.InstrumentList, listing | {"items": []})
    # Code point order puts Z before a.
    accept(
        mk.InstrumentList,
        listing | {"items": [rows[0] | {"symbol": "Z"}, rows[1] | {"symbol": "a"}]},
    )
    for bad in (rows, rows[1::-1], [row, row]):
        reject(mk.InstrumentList, listing | {"items": bad})


CLOSE = "2026-12-14T15:30:00+05:30"
LATER = "2026-12-14T15:35:00+05:30"


def test_a_daily_bar_may_close_at_any_time() -> None:
    accept(mk.Candles, with_bars({"at": LATER, "available_at": LATER}))


def test_one_minute_bars_may_share_a_date() -> None:
    bars = [{"at": at, "available_at": at} for at in (CLOSE, LATER)]
    accept(
        mk.Candles, with_bars(*bars, interval="1m", from_date="2026-12-14", to_date="2026-12-15")
    )


def minute_bars(*closes: str, **top: Any) -> dict[str, Any]:
    dates = {"from_date": "2026-12-14", "to_date": "2026-12-14"}
    bars = [{"at": at, "available_at": at} for at in closes]
    return with_bars(*bars, interval="1m", **(dates | top))


def test_two_one_minute_bars_cannot_share_a_close() -> None:
    """P200A-S1. One instant in two notations is one close."""
    accept(mk.Candles, minute_bars(CLOSE, LATER))
    for same in (CLOSE, "2026-12-14T10:00:00Z"):
        reject(mk.Candles, minute_bars(CLOSE, same))


def test_a_bar_belongs_to_its_date_in_india() -> None:
    """P200A-S1. 18:30 UTC is midnight in India, so the UTC date is a day behind."""
    late = {"at": "2026-12-10T19:00:00Z", "available_at": "2026-12-10T19:00:00Z"}
    accept(mk.Candles, with_bars(late, from_date="2026-12-11", to_date="2026-12-11"))
    reject(mk.Candles, with_bars(late, from_date="2026-12-10", to_date="2026-12-10"))
    before, midnight = "2026-12-14T18:29:59Z", "2026-12-14T18:30:00Z"
    fifteenth = {"from_date": "2026-12-15", "to_date": "2026-12-15"}
    accept(mk.Candles, minute_bars(before))
    accept(mk.Candles, minute_bars(midnight, **fifteenth))
    reject(mk.Candles, minute_bars(midnight))
    reject(mk.Candles, minute_bars(before, **fifteenth))
    # Two daily bars on one UTC date but on two dates in India.
    pair = [{"at": at, "available_at": at} for at in (before, midnight)]
    accept(mk.Candles, with_bars(*pair))


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(CANDLES | {"as_of": "2026-12-15T12:00:01+05:30"}, id="as_of after clock"),
        pytest.param(CANDLES | {"as_of": "2026-12-14T15:29:59+05:30"}, id="close after as_of"),
        pytest.param(
            with_bars({"available_at": "2026-12-15T12:00:01+05:30"}), id="published after as_of"
        ),
        pytest.param(with_bars({"available_at": "2026-12-10T10:00:00+05:30"}), id="early"),
        pytest.param(CANDLES | {"bars": CANDLES["bars"][::-1]}, id="reversed"),
        pytest.param(with_bars({}, {}), id="same close"),
        pytest.param(with_bars({}, {"at": "2026-12-10T10:00:00Z"}), id="same instant"),
        pytest.param(
            with_bars({"at": CLOSE, "available_at": CLOSE}, {"at": LATER, "available_at": LATER}),
            id="two daily bars on one date",
        ),
        pytest.param(
            with_bars({"id": "b"}, {"id": "b", "at": CLOSE, "available_at": CLOSE}), id="same id"
        ),
        pytest.param(CANDLES | {"from_date": "2026-12-11"}, id="before range"),
        pytest.param(CANDLES | {"to_date": "2026-12-11"}, id="after range"),
        pytest.param(CANDLES | {"series": None}, id="bars without series"),
        pytest.param({k: v for k, v in CANDLES.items() if k != "series"}, id="series absent"),
        pytest.param(with_bars({"open": "1500.01"}), id="open above high"),
        pytest.param(with_bars({"close": "1467.99"}), id="close below low"),
        pytest.param(with_bars({"low": "1500.01"}), id="low above high"),
        pytest.param(CANDLES | {"interval": "1m"}, id="range too long"),
    ],
)
def test_inconsistent_candles_are_refused(data: Any) -> None:
    reject(mk.Candles, data)


@pytest.mark.parametrize(
    "change",
    [{"open": 1474.0}, {"volume": 2**53}, {"volume": -1}, {"volume": "1"}, {"close": "0"}],
)
def test_bar_values_are_refused_by_model_and_schema(change: dict[str, Any]) -> None:
    data = with_bars(change)
    reject(mk.Candles, data)
    assert not valid("Candles", data)
    accept(mk.Candles, with_bars({"volume": 2**53 - 1}))


@pytest.mark.parametrize("mode", ["live", "personal_live", "connected_evaluation"])
def test_no_mode_but_replay_is_on_the_wire(mode: str) -> None:
    data = copy.deepcopy(CANDLES)
    data["series"]["mode"] = mode
    reject(mk.Candles, data)
    assert not valid("Candles", data)


def test_the_bar_limit_is_exact() -> None:
    # Two dates hold 2,880 minutes, so only the array limit can refuse the last bar.
    times = [f"2026-12-14T{n // 60:02}:{n % 60:02}:00+05:30" for n in range(1001)]
    bars = [{"at": at, "available_at": at} for at in times]
    top = {"interval": "1m", "from_date": "2026-12-14", "to_date": "2026-12-15"}
    accept(mk.Candles, with_bars(*bars[:1000], **top))
    reject(mk.Candles, with_bars(*bars, **top))
    assert not valid("Candles", with_bars(*bars, **top))


def test_exported_operations() -> None:
    paths = DOCUMENT["paths"]
    assert DOCUMENT["info"]["version"] == "1.0.0-draft.6"
    assert sum(len(methods) for methods in paths.values()) == 15
    notes: dict[str, Any] = {}
    for path, statuses in {
        "/api/v1/market/instruments": "200 401 403 422 500 503",
        "/api/v1/market/candles": "200 401 403 404 422 500 503",
    }.items():
        item = paths[path]["get"]
        assert " ".join(item["responses"]) == statuses
        assert item["security"] == [
            {"bearerAuth": ["portfolio:read"]},
            {"apiKeyAuth": ["portfolio:read"]},
        ]
        assert "Cache-Control" in item["responses"]["200"]["headers"]
        notes |= {p["name"]: p for p in item["parameters"]}
    assert {name for name, p in notes.items() if p["required"]} == set(QUERY)
    for name in ("from_date", "to_date"):
        assert "a bar closes" in notes[name]["description"]
    trades = paths["/api/v1/trades"]["get"]["parameters"]
    assert "by entry session" in next(p for p in trades if p["name"] == "to_date")["description"]
