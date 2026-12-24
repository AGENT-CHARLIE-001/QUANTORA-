"""Verify every published JSON block and the HTTP/SSE inventory independently."""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from app.contracts import common as c
from app.contracts import investigations as jobs
from app.contracts import paper as p
from app.contracts import portfolio as a
from app.contracts.events import Event
from app.contracts.routes import PORTFOLIO_WORKFLOWS, PREFIX, ROUTES

ROOT = Path(__file__).resolve().parents[3]
DOC = (ROOT / "docs/API_CONTRACTS.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"\x60{3}json\n(.*?)\x60{3}", DOC, re.S)
NOW = "2026-12-15T10:00:00+05:30"
KEY = {"X-API-Key": "synthetic"}
BUY = json.loads(BLOCKS[3])
F05 = {
    "instrument_id": "sim_abc",
    "segment": "delivery",
    "entry": "200",
    "stop": "190",
    "quantity": 100,
}


def example(name: str) -> dict[str, Any]:
    return json.loads((ROOT / f"contracts/examples/q-001-{name}.json").read_text(encoding="utf-8"))


def reject(model: type[BaseModel], data: object) -> None:
    with pytest.raises(ValidationError):
        model.model_validate_json(json.dumps(data))


def test_inventory() -> None:
    rows = re.findall(r"^\| (GET|POST) \| (\S+) \| ([^|]+) \| (\d+)", DOC, re.M)
    assert len(ROUTES) == len(rows) == 13
    assert PREFIX == "/api/v1"
    assert PORTFOLIO_WORKFLOWS == {"F01", "F02", "F03", "F05"}
    assert c.ERROR_STATUSES == (401, 403, 404, 409, 413, 422, 429, 500, 503)
    for r, (method, path, scope, status) in zip(ROUTES, rows, strict=True):
        public = scope in {"Public", "Local login"}
        assert (r.method, r.path, r.scope, r.status) == (
            method,
            path,
            None if public else scope,
            int(status),
        )
        assert (r.headers is None) == public
        assert (r.headers is c.WriteHeaders) == (path in {"/paper/orders", "/paper/advance"})
        assert (r.params is jobs.InvestigationPath) == ("{id}" in path)
        assert (r.body is not None) == (method == "POST" and not path.endswith("/cancel"))
        assert (r.media_type == "text/event-stream") == path.endswith("/events")
        for model in [r.body, r.query, r.params, r.headers, r.response]:
            if model:
                assert model.model_json_schema()


def test_documented_payloads() -> None:
    models: list[type[BaseModel]] = [
        a.Portfolio,
        a.TradePage,
        a.RuleCommand,
        p.PreviewCommand,
        p.Preview,
        p.Receipt,
        jobs.InvestigationCommand,
        jobs.Accepted,
        jobs.Investigation,
        c.Error,
    ]
    for model, raw in zip(models, BLOCKS, strict=True):
        assert json.loads(
            model.model_validate_json(raw).model_dump_json(exclude_unset=True)
        ) == json.loads(raw)
    assert c.Health.model_validate({"status": "ready"})
    assert c.Login.model_validate({"login": "learner", "password": "synthetic"})
    assert c.Token.model_validate(
        {"access_token": "synthetic", "token_type": "Bearer", "expires_in": 900}
    )
    assert c.PrivateHeaders.model_validate({"Cache-Control": "no-store", "X-Request-ID": "req"})
    assert c.ThrottleHeaders.model_validate({"X-Request-ID": "req", "Retry-After": "5"})
    assert c.ResponseHeaders.model_validate({"X-Request-ID": "req"})
    assert jobs.InvestigationPath.model_validate({"id": "inv"})
    assert a.PortfolioQuery.model_validate({"as_of": NOW})
    rule = json.loads(BLOCKS[2])
    del rule["expected_version"]
    assert a.RuleVersion.model_validate(dict(rule, rule_id="r", version=2))
    assert p.Advance.model_validate({"expected_revision": 8, "to": NOW})
    assert p.Advanced.model_validate(
        {
            "account_revision": 9,
            "replay_at": NOW,
            "auto_closed_trade_ids": ["t"],
            "unresolved_trade_ids": [],
        }
    )
    assert jobs.CancelResult.model_validate(
        {"investigation_id": "inv", "revision": 3, "status": "completed"}
    )


def test_q001() -> None:
    assert jobs.InvestigationCommand.model_validate(example("request")).workflows == ("F01", "F02")
    queued = jobs.Accepted.model_validate(example("accepted"))
    report = jobs.Report.model_validate(example("completed"))
    assert (report.investigation_id, report.thread_id, report.trace_id) == (
        queued.investigation_id,
        queued.thread_id,
        queued.trace_id,
    )
    assert report.revision > queued.revision
    buy, sell, plan = [s.details for s in report.sources]
    assert isinstance(buy, a.Fill) and isinstance(sell, a.Fill) and isinstance(plan, jobs.Plan)
    assert buy.quantity == sell.quantity == 100 and plan.stop
    gross = (Decimal(sell.price) - Decimal(buy.price)) * buy.quantity
    risk = (Decimal(buy.price) - Decimal(plan.stop)) * buy.quantity
    assert (gross, risk, risk - Decimal(plan.max_risk), -gross - risk) == (-4500, 2000, 1000, 2500)
    assert [
        (f.kind, f.inr, f.evidence) for f in report.findings if isinstance(f, jobs.MonetaryFinding)
    ] == [
        ("gross_pnl", "-4500.00", ("E1", "E2")),
        ("planned_risk", "2000.00", ("E1", "E3")),
        ("limit_excess", "1000.00", ("E1", "E3")),
        ("loss_beyond_plan", "2500.00", ("E1", "E2", "E3")),
    ]
    missing = jobs.Report.model_validate(example("missing-stop"))
    assert missing.findings == report.findings[:1]
    assert missing.sources[2].ref != report.sources[2].ref
    assert (
        isinstance(missing.sources[2].details, jobs.Plan)
        and missing.sources[2].details.stop is None
    )
    assert "unavailable" in " ".join(missing.limitations)
    denied = example("denied-404")
    assert c.Error.model_validate(denied).code == "NOT_FOUND"
    assert set(denied) == {"code", "message", "retryable", "trace_id"}
    assert not any(v in json.dumps(denied) for v in ("Q-001", "acct", "E1", "inv_001", "fixture"))
    reject(c.Error, dict(denied, owner="extra"))


def test_source_integrity() -> None:
    data = example("completed")
    first = data["sources"][0]
    for bad in (
        {"ref": "https://invalid/"},
        {"ref": "../file"},
        {"id": "E2"},
        {"id": "other"},
        {"available_at": "2027-01-01T00:00:00Z"},
    ):
        reject(jobs.Investigation, dict(data, sources=[dict(first, **bad), *data["sources"][1:]]))
    reject(jobs.Investigation, dict(data, status="partial", limitations=[]))
    reject(
        jobs.Accepted,
        dict(example("accepted"), stream_url="/api/v1/investigations/inv_001/events?token=x"),
    )


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"Authorization": "Bearer x", **KEY},
        {"Authorization": "Basic x"},
        {"Authorization": "Bearer "},
        {"X-API-Key": "x\ny"},
        {"X-API-Key": 123},
    ],
)
def test_bad_auth(bad: dict[str, object]) -> None:
    reject(c.AuthHeaders, bad)


def test_credentials() -> None:
    for credential in (KEY, {"Authorization": "Bearer synthetic"}):
        assert "synthetic" not in repr(c.AuthHeaders.model_validate(credential))
        for n in (16, 128):
            assert c.WriteHeaders.model_validate({**credential, "Idempotency-Key": "x" * n})
        for n in (15, 129):
            reject(c.WriteHeaders, {**credential, "Idempotency-Key": "x" * n})
    reject(c.WriteHeaders, KEY)
    reject(c.Login, {"login": "learner", "password": "", "role": "reviewer"})
    reject(c.Login, {"login": "learner", "password": ""})


def test_consent() -> None:
    assert p.Confirm.model_validate({"preview_id": "p", "confirmed": True})
    for cls, key, data in [
        (p.Confirm, "confirmed", {"preview_id": "p"}),
        (p.Receipt, "simulated", json.loads(BLOCKS[5])),
        (a.Portfolio, "simulated", json.loads(BLOCKS[0])),
    ]:
        assert cls.model_json_schema()["properties"][key]["const"] is True
        for invalid in (1, "true", False, None):
            reject(cls, {**data, key: invalid})
    reject(p.Confirm, {"preview_id": "p", "confirmed": True, "price": "1"})


@pytest.mark.parametrize(
    "invalid", [1, 1.1, "1e3", "NaN", "Infinity", "0", "-1", "1.0000001", "100000000000000", True]
)
def test_bad_amount(invalid: object) -> None:
    reject(p.PreviewCommand, dict(BUY, stop=invalid))


@pytest.mark.parametrize("invalid", [True, 1.0, "1", 0, -1, 2**63])
def test_whole_shares(invalid: object) -> None:
    reject(p.PreviewCommand, dict(BUY, quantity=invalid))


def test_preview_variants() -> None:
    sell = dict(BUY, trade_id="t", side="sell")
    reject(p.PreviewCommand, sell)
    del sell["stop"]
    assert p.PreviewCommand.model_validate(sell)
    reject(p.PreviewCommand, dict(BUY, side="sell"))
    assert p.PreviewCommand.model_validate(dict(BUY, stop="190.000001"))
    data = json.loads(BLOCKS[4])
    reject(p.Preview, dict(data, checks=[]))
    reject(p.Preview, dict(data, quote=None))
    data["checks"][0].update(state="unknown", actual=None)
    reject(p.Preview, data)
    data.update(status="incomplete", quote=None, expires_at=None, preview_id=None)
    assert p.Preview.model_validate(data)
    data["checks"][1].update(state="violation", actual="2000")
    reject(p.Preview, data)
    data.update(status="violation")
    assert p.Preview.model_validate(data)
    reject(p.Preview, dict(data, preview_id="p"))


def test_portfolio() -> None:
    data = json.loads(BLOCKS[0])
    reject(a.Portfolio, dict(data, as_of="2027-01-01T00:00:00Z"))
    position = dict(
        trade_id="t",
        instrument_id="i",
        symbol="ABC",
        segment="intraday",
        state="open",
        open_qty=1,
        average_entry="10",
        mark=None,
        mark_at=None,
        source=None,
        unrealised_gross_pnl=None,
    )
    data.update(positions=[position], missing_marks=["i"], equity=None, unrealised_gross_pnl=None)
    assert a.Portfolio.model_validate(data)
    reject(a.Portfolio, dict(data, equity="0"))
    del position["mark_at"]
    reject(a.Portfolio, data)


def test_trades_and_rules() -> None:
    assert a.TradesQuery().limit == 25
    assert a.TradesQuery.model_validate({"limit": "25"}).limit == 25
    reject(a.TradesQuery, {"limit": "25.0"})
    assert a.TradesQuery.model_validate({"limit": 100, "from_date": "2026-12-15"})
    for invalid in (
        {"limit": 0},
        {"limit": 101},
        {"from_date": "2026-02-30"},
        {"from_date": "2026-02-01", "to_date": "2026-01-01"},
    ):
        reject(a.TradesQuery, invalid)
    data = json.loads(BLOCKS[2])
    for bad in (
        {"max_entries": 0},
        {"earliest_entry_ist": "24:00"},
        {"max_exposure_pct": "100.000001"},
        {"require_above_sma20": 1},
        {"expression": "x"},
    ):
        reject(a.RuleCommand, dict(data, config={**data["config"], **bad}))


@pytest.mark.parametrize(
    "invalid",
    [
        {},
        {"question": " "},
        {"question": "x" * 4001},
        {"workflows": ["F01", "F01"], "trade_ids": ["t"]},
        {"workflows": ["F06"]},
        {"question": "x", "trade_ids": ["t"] * 101},
        {"workflows": ["F05"]},
        {"workflows": ["F05"], "inputs": {"F05": dict(F05, preview_id="x")}},
        {"workflows": ["F03"], "inputs": {"F05": F05}},
        {"workflows": ["F04"], "inputs": {"F04": {"claims": ["x"] * 6}}},
        {"workflows": ["F04"], "inputs": {"F04": {"claims": ["x"], "claim": "x"}}},
    ],
)
def test_invalid_jobs(invalid: object) -> None:
    reject(jobs.InvestigationCommand, invalid)


def test_typed_inputs() -> None:
    for key in ("owner", "role", "provider_url", "tool", "mode", "account_id", "checkpoint_id"):
        reject(jobs.InvestigationCommand, {"question": "x", key: "extra"})
    for invalid in (0, "2026-12-15T10:00:00", "2026-12-15T10:00:00+05:99"):
        reject(jobs.InvestigationCommand, dict(question="x", as_of=invalid))
    assert jobs.InvestigationCommand.model_validate({"question": "x" * 4000})
    for inputs in (
        {"F05": F05},
        {
            "F01": {"hypothetical": True},
            "F02": {"rule_id": "r"},
            "F03": {"segment": "intraday"},
            "F04": {"claim": "up 10%?"},
        },
    ):
        job = jobs.InvestigationCommand.model_validate(
            {"inputs": inputs, "workflows": list(inputs), "trade_ids": ["t"]}
        )
        assert jobs.InvestigationCommand.model_validate_json(job.model_dump_json()) == job


def test_lifecycle() -> None:
    state = example("completed")
    for key in ("findings", "sources", "limitations"):
        del state[key]
    for status, extra in (
        ("queued", {}),
        ("running", {}),
        ("cancelled", {}),
        ("failed", {"error": json.loads(BLOCKS[9])}),
        ("needs_clarification", {"clarification": {"field": "trade_id", "question": "Which?"}}),
    ):
        assert jobs.Investigation.model_validate(dict(state, status=status, **extra))
    reject(jobs.Investigation, dict(state, status="failed"))
    reject(jobs.Investigation, dict(state, status="needs_clarification"))
    reply = dict(field="trade_id", value="Q-001", expected_revision=4)
    assert jobs.ClarifyCommand.model_validate(reply)
    for bad in (
        {"owner": "x"},
        {"field": "owner"},
        {"value": {}},
        {"field": "quantity"},
        {"expected_revision": 0},
    ):
        reject(jobs.ClarifyCommand, {**reply, **bad})


def test_sse() -> None:
    headers = {**KEY, "Accept": "text/event-stream", "Last-Event-ID": "5"}
    assert c.StreamHeaders.model_validate(headers)
    reject(c.StreamHeaders, {**headers, "Last-Event-ID": "-1"})
    frames = re.findall(r"id: (\d+)\nevent: (\w+)\ndata: (.+)", DOC)
    assert len(frames) == 6
    for i, (seq, event, data) in enumerate(frames, start=1):
        assert (
            Event.model_validate(dict(id=int(seq), event=event, data=json.loads(data))).root.id == i
        )
    assert Event.model_validate(
        dict(
            id=7,
            event="needs_clarification",
            data=dict(question="Which?", field="trade_id", revision=3),
        )
    )
    reject(Event, dict(id=1, event="terminal", data=dict(status="running", investigation_id="i")))
    reject(
        Event,
        dict(id=1, event="tool_completed", data=dict(tool="submit", outcome="ok", elapsed_ms=2)),
    )
    reject(Event, dict(id=0, event="queued", data=dict(investigation_id="i")))
