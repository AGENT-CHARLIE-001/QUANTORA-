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
from app.contracts import market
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
    data = json.loads((ROOT / f"contracts/examples/q-001-{name}.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def reject(model: type[BaseModel], data: object) -> None:
    with pytest.raises(ValidationError):
        model.model_validate_json(json.dumps(data))


def test_inventory() -> None:
    rows = re.findall(r"^\| (GET|POST) \| (\S+) \| ([^|]+) \| (\d+)", DOC, re.M)
    assert len(ROUTES) == len(rows) == 15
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
        jobs.CompactReport,
        c.Error,
        market.InstrumentList,
        market.Candles,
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
    assert (gross, risk, risk - Decimal(plan.max_risk), -gross - risk) == tuple(
        map(Decimal, (-4500, 2000, 1000, 2500))
    )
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
    cases: list[tuple[type[BaseModel], str, dict[str, Any]]] = [
        (p.Confirm, "confirmed", {"preview_id": "p"}),
        (p.Receipt, "simulated", json.loads(BLOCKS[5])),
        (a.Portfolio, "simulated", json.loads(BLOCKS[0])),
    ]
    for cls, key, data in cases:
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
    for key in ("findings", "sources", "limitations", "workflow_results"):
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
    bad: dict[str, Any]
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


def test_all_array_schemas() -> None:
    # Exercise both modes the schema publisher will consume.
    def inspect(node: object) -> None:
        if isinstance(node, dict):
            if node.get("type") == "array":
                assert "minLength" not in node and "maxLength" not in node
                assert "maxItems" in node
            for value in node.values():
                inspect(value)
        elif isinstance(node, list):
            for item in node:
                inspect(item)

    for route in ROUTES:
        for model in [route.body, route.query, route.params, route.headers, route.response]:
            if model:
                inspect(model.model_json_schema(mode="validation"))
                inspect(model.model_json_schema(mode="serialization"))
    for cls, key, minimum, maximum in (
        (jobs.InvestigationCommand, "workflows", 1, 5),
        (jobs.InvestigationCommand, "trade_ids", 1, 100),
        (jobs.ClaimInput, "claims", 1, 5),
        (jobs.State, "workflows", None, 5),
        (jobs.MonetaryFinding, "evidence", 1, 10_000),
        (a.Trade, "fills", 1, 10_000),
    ):
        node = cls.model_json_schema()["properties"][key]
        array = node["anyOf"][0] if "anyOf" in node else node
        assert (array.get("minItems"), array.get("maxItems")) == (minimum, maximum)


def test_f05_instrument_resolution() -> None:
    outer = dict(workflows=["F05"], instrument_id="sim_abc")
    no_id = {k: v for k, v in F05.items() if k != "instrument_id"}
    for data in (
        dict(outer, inputs={"F05": no_id}),
        dict(outer, inputs={"F05": F05}),
        dict(workflows=["F05"], inputs={"F05": F05}),
    ):
        assert jobs.InvestigationCommand.model_validate(data)
    reject(jobs.InvestigationCommand, dict(workflows=["F05"], inputs={"F05": no_id}))
    reject(
        jobs.InvestigationCommand, dict(outer, inputs={"F05": dict(F05, instrument_id="sim_xyz")})
    )
    for key in ("entry", "quantity", "segment", "stop"):
        reject(
            jobs.InvestigationCommand,
            dict(outer, inputs={"F05": {k: v for k, v in F05.items() if k != key}}),
        )
    assert jobs.InvestigationCommand.model_validate({"question": "Can I risk that other stock?"})
    mixed = dict(
        workflows=["F04", "F05"],
        inputs={"F04": {"symbol": "XYZ", "claim": "XYZ rose 5%"}, "F05": F05},
    )
    assert jobs.InvestigationCommand.model_validate(mixed)
    reject(jobs.InvestigationCommand, dict(mixed, instrument_id="sim_other"))


def test_missing_stop_preserves_both_workflows() -> None:
    data = example("missing-stop")
    assert json.loads(jobs.Report.model_validate(data).model_dump_json(exclude_unset=True)) == data
    results = data["workflow_results"]
    f01 = results["F01"]
    f02 = results["F02"]
    assert f01["gross_pnl"] == "-4500.00"
    for key in ("planned_risk", "hypothetical_sale", "loss_beyond_plan"):
        assert f01[key]["state"] == "unavailable"
        reject(
            jobs.Report, dict(data, workflow_results=dict(results, F01=dict(f01, **{key: "0.00"})))
        )
    assessment = f02["assessments"][0]
    rule = assessment["rules"][0]
    assert rule["rule_version"] == 1 and rule["evidence"] == ["E1", "E3"]
    assert assessment["state"] == rule["state"] == "unknown"
    assert (
        rule["observed"] is None
        and rule["limit_excess"]["state"] == "unavailable"
        and rule["limit_excess"]["reason"]
    )
    assert f02["coverage"] == {"numerator": 0, "denominator": 1}
    assert f02["compliance"]["state"] == "unavailable"
    for fields in (
        {"limit_excess": "0.00"},
        {"limit_excess": "unknown"},
        {"observed": "0.00"},
        {"rule_version": 2},
        {"evidence": ["E1"]},
        {"evidence": ["E2", "E3"]},
        {"evidence": ["E3", "foreign"]},
    ):
        bad = dict(assessment, rules=[dict(rule, **fields)])
        reject(
            jobs.Report,
            dict(data, workflow_results=dict(results, F02=dict(f02, assessments=[bad]))),
        )
    for metric in ("compliance", "coverage"):
        reject(
            jobs.Report,
            dict(
                data,
                workflow_results=dict(
                    results, F02=dict(f02, **{metric: {"numerator": 1, "denominator": 1}})
                ),
            ),
        )
    bad_f02: dict[str, Any] | None
    for bad_f02 in (None, dict(f02, assessments=[], coverage=f02["compliance"])):
        reject(jobs.Report, dict(data, workflow_results=dict(results, F02=bad_f02)))
    reject(jobs.Report, dict(data, workflow_results={"F01": f01}))
    reject(jobs.Report, dict(data, workflow_results=None))
    reject(jobs.Report, dict(data, findings=[]))
    reject(
        jobs.Report, dict(data, findings=data["findings"] + [dict(data["findings"][0], inr="0")])
    )
    full = example("completed")
    reject(jobs.Report, dict(data, findings=full["findings"]))
    reject(jobs.Report, dict(data, findings=full["findings"], workflow_results=None))
    reject(jobs.Report, dict(data, findings=[*data["findings"], full["findings"][2]]))


def test_partial_requires_failure_and_verified_survivor() -> None:
    data = example("completed")
    failed = {"status": "failed", "reason": "Read timeout"}
    reject(jobs.Report, dict(data, findings=[], sources=[], limitations=[], workflow_results=None))
    reject(jobs.Report, dict(data, status="partial"))
    reject(jobs.Report, dict(data, workflows=["F01"]))
    reject(jobs.Report, dict(data, workflows=["F01", "F02", "F03"]))
    data["workflow_results"]["F02"] = failed
    data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    reject(jobs.Report, data)
    data.update(status="partial", limitations=["F02 timed out."])
    assert jobs.Report.model_validate(data)
    data["workflow_results"]["F01"] = failed
    reject(jobs.Report, data)


def test_cutoff_and_invalid_facts() -> None:
    data = example("completed")
    for key in ("at", "available_at"):
        changed = dict(data["sources"][2], **{key: "2026-12-15T10:16:00+05:30"})
        reject(jobs.Report, dict(data, sources=[*data["sources"][:2], changed]))
    for bad in ("2026-02-30T00:00:00Z", "2026-12-15T10:00:00", "2026-12-15T10:00:00+24:00", 123):
        reject(jobs.Report, dict(data, as_of=bad))
    for bad in ("NaN", "1e10", "0.1234567", -4500, True):
        reject(jobs.MonetaryFinding, dict(data["findings"][0], inr=bad))
    data["workflow_results"]["F02"]["assessments"][0]["decision_at"] = "2026-12-16T12:00:00Z"
    reject(jobs.Report, data)


def single_result(workflow: str, result: dict[str, Any]) -> dict[str, Any]:
    return dict(
        example("completed"),
        workflows=[workflow],
        findings=[],
        sources=[dict(id="M", ref="fixture-v1/market", at=NOW)],
        workflow_results={workflow: result},
    )


def test_empty_assessment_and_small_sample() -> None:
    missing = dict(state="unavailable", reason="No assessed trades.")
    empty = single_result("F02", dict(assessments=[], coverage=missing, compliance=missing))
    assert jobs.Report.model_validate(empty)
    comparison: dict[str, Any] = dict(
        metric="next_entry_inr",
        after_loss=dict(count=4, median="36000"),
        after_win=dict(count=5, median="20000"),
        difference_pct=missing,
        sample="insufficient",
        evidence=["M"],
    )
    result = dict(
        from_date="2026-12-01",
        to_date="2026-12-15",
        excluded=1,
        comparisons=[comparison],
        frequency=[dict(session="2026-12-15", entries=1, evidence=["M"])],
        sample_limitations=["Fewer than five after losses."],
    )
    data = single_result("F03", result)
    assert jobs.Report.model_validate(data)
    comparison["difference_pct"] = "80"
    reject(jobs.Report, data)
    comparison["after_loss"]["count"] = 5
    comparison["sample"] = "sufficient"
    assert jobs.Report.model_validate(data)


def test_claims_and_unknown_sse() -> None:
    claim: dict[str, Any] = dict(
        original="Guaranteed tomorrow?",
        interpretation="Future guarantee",
        observed=None,
        verdict="unverifiable",
        source_at=None,
        absence_reason="Future event",
        evidence=[],
    )
    data = single_result("F04", dict(claims=[claim]))
    notice = dict(kind="claim", verdict="unverifiable", evidence=[])
    data.update(findings=[dict(notice, observed=None)], sources=[])
    assert jobs.Report.model_validate(data)
    for verdict in ("unverifiable", "unknown", "insufficient evidence", "incomplete"):
        event: dict[str, Any] = dict(id=4, event="finding", data=dict(notice, verdict=verdict))
        assert Event.model_validate(event)
        assert jobs.Observation.model_validate(dict(event["data"], observed=None))
        reject(jobs.Observation, dict(event["data"], observed="10%"))
    for bad in (
        {"kind": "gross_pnl"},
        {"verdict": "supported"},
        {"verdict": "contradicted"},
        {"verdict": None},
        {"token": "synthetic"},
    ):
        reject(Event, dict(id=4, event="finding", data={**notice, **bad}))
    claim["verdict"] = "supported"
    reject(jobs.Report, data)
    claim.update(
        original="Up 10%?",
        interpretation="Close change",
        observed="10%",
        source_at=NOW,
        evidence=["M"],
    )
    del claim["absence_reason"]
    factual = single_result("F04", dict(claims=[claim]))
    assert jobs.Report.model_validate(factual)
    claim["source_at"] = "2027-01-01T00:00:00Z"
    reject(jobs.Report, factual)
    claim.update(verdict="conflicting evidence", source_at=NOW)
    reject(jobs.Report, factual)


def test_guard_is_read_only_and_invalid_stop_propagates() -> None:
    checks = [dict(c, evidence=["M"]) for c in json.loads(BLOCKS[4])["checks"]]
    guard = dict(status="compliant", rule_version=1, checks=checks)
    assert jobs.Report.model_validate(single_result("F05", guard))
    reject(jobs.Report, single_result("F05", dict(guard, preview_id="pv")))
    checks[0].update(state="violation", actual="200.00")
    guard["status"] = "violation"
    data = single_result("F05", guard)
    reject(jobs.Report, data)
    for i in (1, 2):
        checks[i].update(state="unknown", actual=None)
    assert jobs.Report.model_validate(data)
    for i in (1, 2):
        for bad in ("0.00", "-1.00"):
            checks[i]["actual"] = bad
            reject(jobs.Report, data)
        checks[i]["actual"] = None
    checks[4].update(state="unknown", evidence=[])
    reject(jobs.Report, data)


def test_position_blocks_and_valid_exit() -> None:
    original = json.loads(BLOCKS[4])
    for rule in ("existing_position", "unresolved_position"):
        blocked = dict(rule=rule, state="violation", actual=True, threshold=False)
        data = dict(original, checks=[*original["checks"], blocked])
        reject(p.Preview, data)
        data.update(status="violation", preview_id=None, expires_at=None)
        assert p.Preview.model_validate(data)
        reject(p.Preview, dict(data, preview_id="p"))
        reject(p.Preview, dict(data, expires_at=original["expires_at"]))
        reject(p.Preview, dict(data, status="incomplete"))
    checks = [
        dict(rule=k, state="pass", actual=v, threshold=v)
        for k, v in (
            ("ownership", True),
            ("quantity", 100),
            ("session", True),
            ("fill_price", "200.00"),
        )
    ]
    assert p.Preview.model_validate(dict(original, checks=checks, rule_version=None))
    reject(p.Preview, dict(original, checks=checks + [original["checks"][0]]))


def test_mutated_command_boundaries() -> None:
    reject(p.Confirm, {"preview_id": "p"})
    reject(p.Confirm, {"preview_id": "p", "confirmed": 1.0})
    reject(
        c.WriteHeaders, {"Idempotency-Key": "a" * 16, "Authorization": "Bearer synthetic", **KEY}
    )
    reject(
        c.StreamHeaders, {"Authorization": "Bearer synthetic", **KEY, "Accept": "text/event-stream"}
    )
    reject(
        jobs.InvestigationCommand,
        dict(workflows=["F05"], inputs={"F05": dict(F05, account_id="other")}),
    )
    reject(jobs.InvestigationCommand, dict(workflows=["F05"], inputs={"F05": dict(F05, entry=200)}))
    reject(
        jobs.InvestigationCommand, dict(workflows=["F05"], inputs={"F05": dict(F05, quantity=True)})
    )


@pytest.mark.parametrize(
    "kind", ["hypothetical_gross", "hypothetical_sale", "hypothetical_gross_pnl"]
)
@pytest.mark.parametrize("value_field", ["inr", "observed"])
def test_missing_stop_cannot_gain_a_hypothetical_finding(kind: str, value_field: str) -> None:
    data = example("missing-stop")
    data["findings"].append({"kind": kind, value_field: "0.00", "evidence": ["E1", "E3"]})
    reject(jobs.Report, data)


@pytest.mark.parametrize("timeline", [["E1", "E3"], ["E1"], ["E2", "E1"]])
def test_gross_cannot_relabel_evidence_as_closed_fills(timeline: list[str]) -> None:
    data = example("missing-stop")
    data["findings"][0]["evidence"] = timeline
    data["workflow_results"]["F01"]["timeline"] = timeline
    reject(jobs.Investigation, data)


def test_typed_timeline_requires_distinct_supported_fills() -> None:
    data = example("completed")
    data["sources"][1]["details"]["fill_id"] = data["sources"][0]["details"]["fill_id"]
    reject(jobs.Report, data)
    del data["sources"][1]["details"]
    reject(jobs.Report, data)
    assert jobs.CompactReport.model_validate_json(BLOCKS[8])


# CC-00 W01-M08. Each single-field fault has a valid control, so a neighboring
# check cannot hide an untested predicate.
def test_observed_cutoff_independent_of_availability() -> None:
    data = example("completed")
    extra = {"id": "extra", "ref": "fixture-v1/extra", "at": NOW, "available_at": NOW}
    data["sources"].append(extra)
    assert jobs.Report.model_validate(data)
    extra["at"] = "2026-12-15T12:00:01+05:30"
    reject(jobs.Report, data)


def test_citation_resolution_without_a_second_guard() -> None:
    data = example("completed")
    observation = dict(kind="session", observed="morning", evidence=["E1"])
    data["findings"].append(observation)
    assert jobs.Report.model_validate(data)
    observation["evidence"] = ["foreign"]
    reject(jobs.Report, data)


def test_fill_time_must_match_source_time() -> None:
    data = example("completed")
    data["sources"][1]["details"]["executed_at"] = "2026-12-15T11:41:59+05:30"
    reject(jobs.Report, data)


def test_observed_unknown_requires_its_own_evidence() -> None:
    data: dict[str, Any] = dict(kind="market", verdict="unknown", observed=None, evidence=[])
    assert jobs.Observation.model_validate(data)
    reject(jobs.Observation, dict(data, observed="10%"))


@pytest.mark.parametrize("kind", ["gross_pnl", "planned_risk", "limit_excess", "loss_beyond_plan"])
def test_monetary_kind_cannot_be_relabeled_as_text(kind: str) -> None:
    data = dict(kind=kind, evidence=["E1"])
    assert jobs.MonetaryFinding.model_validate(dict(data, inr="1"))
    reject(jobs.Observation, dict(data, observed="1"))


@pytest.mark.parametrize("workflow", ["F01", "F02", "F04"])
def test_explicit_jobs_require_relevant_context(workflow: str) -> None:
    data = {"workflows": [workflow]}
    context = {"question": "Did ABC rise?"} if workflow == "F04" else {"trade_ids": ["Q-001"]}
    assert jobs.InvestigationCommand.model_validate({**data, **context})
    reject(jobs.InvestigationCommand, data)


def test_preview_rejects_future_quote() -> None:
    data = json.loads(BLOCKS[4])
    assert p.Preview.model_validate(data)
    data["quote"]["at"] = "2026-12-15T10:00:01+05:30"
    reject(p.Preview, data)


@pytest.mark.parametrize(
    "changes", [{"closed_at": None}, {"gross_pnl": None}, {"state": "open"}, {"closed_at": NOW}]
)
def test_trade_closure_and_chronology(changes: dict[str, object]) -> None:
    trade = json.loads(BLOCKS[1])["items"][0]
    assert a.Trade.model_validate(trade)
    reject(a.Trade, {**trade, **changes})


def test_receipt_cannot_overdraw() -> None:
    data = json.loads(BLOCKS[5])
    assert p.Receipt.model_validate(dict(data, cash_after="0.00"))
    reject(p.Receipt, dict(data, cash_after="-0.000001"))


def test_truthy_consent_is_not_consent() -> None:
    reject(p.Confirm, dict(preview_id="p", confirmed="yes"))


def test_outer_instrument_is_bound_to_guard() -> None:
    data = dict(
        workflows=["F04", "F05"], inputs={"F04": {"symbol": "OTHER", "claim": "Up?"}, "F05": F05}
    )
    assert jobs.InvestigationCommand.model_validate(dict(data, instrument_id=F05["instrument_id"]))
    reject(jobs.InvestigationCommand, dict(data, instrument_id="sim_other"))


def test_compact_projection_is_read_only() -> None:
    compact = json.loads(BLOCKS[8])
    assert jobs.CompactReport.model_validate(compact)
    for model in (jobs.Report, jobs.Investigation):
        reject(model, compact)
    assert "workflow_results" in jobs.Report.model_json_schema()["required"]
    reject(jobs.CompactReport, dict(compact, status="partial"))
    reject(jobs.CompactReport, dict(compact, workflows=["F01"]))
    reject(jobs.CompactReport, dict(compact, findings=compact["findings"][:-1]))
    reject(jobs.CompactReport, example("completed"))
    compact["findings"][0]["evidence"] = ["E1"]
    reject(jobs.CompactReport, compact)


def test_unrequested_sale_and_unavailable_excess() -> None:
    data = example("completed")
    f01 = data["workflow_results"]["F01"]
    f01["hypothetical_sale"] = {"state": "not_requested"}
    assert jobs.Report.model_validate(data)
    f01["hypothetical_sale"]["gross_pnl"] = "0.00"
    reject(jobs.Report, data)
    data = example("missing-stop")
    rule = data["workflow_results"]["F02"]["assessments"][0]["rules"][0]
    rule["limit_excess"] = {"state": "unavailable"}
    reject(jobs.Report, data)


def test_decimal_equivalence_and_inconsistent_risk() -> None:
    data = example("completed")
    f01 = data["workflow_results"]["F01"]
    f01["gross_pnl"] = "-4500"
    f01["planned_risk"] = "2000.0"
    assessment = data["workflow_results"]["F02"]["assessments"][0]
    rule = assessment["rules"][0]
    rule.update(threshold="1000", limit_excess="1000.0000")
    assert jobs.Report.model_validate(data)
    data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    rule["limit_excess"] = "7"
    reject(jobs.Report, data)
    rule.update(state="pass", limit_excess="1000")
    assessment["state"] = "pass"
    data["workflow_results"]["F02"]["compliance"]["numerator"] = 1
    reject(jobs.Report, data)


def bar_source(key: str, instrument: str, at: str = NOW) -> dict[str, Any]:
    return dict(
        id=key,
        ref="fixture-v1/" + key,
        at=at,
        available_at=at,
        details=dict(
            exchange="NSE",
            instrument_id=instrument,
            interval="5m",
            adjustment_basis="unadjusted",
            open="100",
            high="111",
            low="99",
            close="110",
            volume=210,
        ),
    )


def test_f04_bar_evidence() -> None:
    claim = dict(
        original="Closed at 110?",
        interpretation="Closing price",
        observed="110.00",
        source_at=NOW,
        evidence=["B"],
        verdict="supported",
    )
    data = single_result("F04", dict(claims=[claim]))
    bar = bar_source("B", "sim_abc")
    data["sources"] = [bar]
    assert jobs.Report.model_validate(data)
    for key in ("exchange", "instrument_id", "interval", "adjustment_basis"):
        invalid = {k: v for k, v in bar["details"].items() if k != key}
        reject(jobs.Report, dict(data, sources=[dict(bar, details=invalid)]))
    for bad in (
        {"exchange": "other"},
        {"volume": -1},
        {"close": 110.0},
        {"high": "90"},
        {"low": "101"},
    ):
        reject(jobs.Report, dict(data, sources=[dict(bar, details={**bar["details"], **bad})]))
    for invalid_time in (None, "2026-12-15T09:59:59+05:30", "2026-12-15T12:00:01+05:30"):
        reject(jobs.Report, dict(data, sources=[dict(bar, available_at=invalid_time)]))
    for private in example("completed")["sources"]:
        reject(
            jobs.Report,
            dict(
                data,
                sources=[dict(private, id="B")],
                workflow_results={"F04": {"claims": [dict(claim, source_at=private["at"])]}},
            ),
        )


def test_benchmark_requires_aligned_cited_bars() -> None:
    data = example("completed")
    end = "2026-12-15T10:05:00+05:30"
    bars = [
        bar_source("B1", "sim_abc"),
        bar_source("B2", "sim_abc", end),
        bar_source("B3", "sim_index"),
        bar_source("B4", "sim_index", end),
    ]
    data["sources"].extend(bars)
    benchmark = dict(
        instrument_id="sim_index",
        stock_return_pct="0",
        benchmark_return_pct="0",
        evidence=["B1", "B2", "B3", "B4"],
    )
    data["workflow_results"]["F01"]["benchmark"] = benchmark
    assert jobs.Report.model_validate(data)
    for bad in ({"interval": "15m"}, {"adjustment_basis": "split"}, {"instrument_id": "other"}):
        original = bars[0]["details"]
        bars[0]["details"] = {**original, **bad}
        reject(jobs.Report, data)
        bars[0]["details"] = original
    for bad_ref in ("B3", "E1", "foreign"):
        benchmark["evidence"] = ["B1", "B2", "B3", bad_ref]
        reject(jobs.Report, data)
    benchmark["evidence"] = ["B1", "B2", "B3", "B4"]
    bars[0]["at"] = "2026-12-15T09:55:00+05:30"
    reject(jobs.Report, data)


@pytest.mark.parametrize("stop", ["200", "205"])
def test_preview_invalid_stop_requires_unknown_dependent_amounts(stop: str) -> None:
    data = json.loads(BLOCKS[4])
    checks = data["checks"]
    checks[0]["actual"] = stop
    reject(p.Preview, data)
    guard = dict(
        status="compliant", rule_version=1, checks=[dict(check, evidence=["M"]) for check in checks]
    )
    reject(jobs.Report, single_result("F05", guard))
    checks[0]["state"] = "unknown"
    reject(p.Preview, dict(data, status="incomplete", preview_id=None, expires_at=None))
    reject(
        jobs.Report,
        single_result(
            "F05",
            dict(
                status="incomplete",
                rule_version=1,
                checks=[dict(c, evidence=["M"]) for c in checks],
            ),
        ),
    )
    data.update(status="violation", preview_id=None, expires_at=None)
    checks[0]["state"] = "violation"
    for i in (1, 2):
        checks[i].update(actual=None, state="unknown")
    assert p.Preview.model_validate(data)
    for i in (1, 2):
        for bad in (
            {"actual": "-500.00", "state": "pass"},
            {"actual": "0.00"},
            {"actual": "-500.00"},
        ):
            changed = checks.copy()
            changed[i] = {**checks[i], **bad}
            reject(p.Preview, dict(data, checks=changed))
    reject(p.Preview, dict(data, checks=checks[:1] + checks[2:]))


def test_partial_and_mixed_limits() -> None:
    data = example("missing-stop")
    missing = dict(state="unavailable", reason="Rules timed out")
    f02 = data["workflow_results"]["F02"]
    f02.update(assessments=[], coverage=missing, compliance=missing, failed_work=["rule lookup"])
    data["status"] = "partial"
    reject(jobs.Report, data)
    f02["unassessed"] = [dict(trade_id="Q-001", outcome="lookup_failed", reason="Timed out.")]
    f02["coverage"] = dict(numerator=0, denominator=1)
    assert jobs.Report.model_validate(data)
    data = example("missing-stop")
    data["workflows"].append("F05")
    data["sources"].append(dict(id="M", ref="fixture-v1/proposal", at=NOW))
    checks = [dict(check, evidence=["M"]) for check in json.loads(BLOCKS[4])["checks"]]
    checks[1].update(actual="1500", state="violation")
    checks[2].update(actual="1500")
    checks[0].update(actual="185")
    guard = dict(status="violation", rule_version=1, checks=checks, limit_excess="500.00")
    data["workflow_results"]["F05"] = guard
    assert jobs.Report.model_validate(data)
    guard["limit_excess"] = "0.00"
    reject(jobs.Report, data)


def test_error_projection_and_event_workflow() -> None:
    data = json.loads((ROOT / "contracts/examples/validation-422.json").read_text(encoding="utf-8"))
    assert c.Error.model_validate(data).model_dump(mode="json") == data
    denied = example("denied-404")
    assert "fields" not in c.Error.model_validate(denied).model_dump()
    reject(c.Error, dict(denied, fields=data["fields"]))
    field = data["fields"][0]
    for bad in (
        {"path": "untrusted_key"},
        {"path": "inputs.F05.owner"},
        {"code": "sensitive"},
        {"input": "sensitive"},
        {"value": "sensitive"},
    ):
        reject(c.Error, dict(data, fields=[{**field, **bad}]))
    reject(c.Error, dict(data, fields=[field] * 33))
    event = dict(
        id=1, event="finding", data=dict(kind="gross_pnl", evidence=["E1", "E2"], workflow="F01")
    )
    assert Event.model_validate(event)
    reject(Event, dict(event, data=dict(kind="claim", workflow="F06", evidence=["E1"])))


def test_timeline_resolves_before_matching_gross() -> None:
    data = example("completed")
    data["workflow_results"]["F01"]["timeline"] = ["E1", "foreign"]
    reject(jobs.Report, data)


def test_hypothetical_rejects_unbound_evidence() -> None:
    data = example("completed")
    data["workflow_results"]["F01"]["hypothetical_sale"]["evidence"] = ["E1", "foreign"]
    reject(jobs.Report, data)


def test_open_trade_evidence_is_report_local() -> None:
    section = dict(trade_id="open", open_quantity=1, reason="Open position", evidence=["M"])
    data = single_result("F01", section)
    assert jobs.Report.model_validate(data)
    section["evidence"] = ["foreign"]
    reject(jobs.Report, data)


@pytest.mark.parametrize("group", ["comparisons", "frequency"])
def test_behaviour_evidence_is_report_local(group: str) -> None:
    comparison = dict(
        metric="next_entry_inr",
        after_win=dict(count=5, median="10"),
        after_loss=dict(count=5, median="10"),
        sample="sufficient",
        difference_pct="0",
        evidence=["M"],
    )
    section: dict[str, Any] = dict(
        from_date="2026-12-01",
        to_date="2026-12-15",
        excluded=0,
        comparisons=[comparison],
        frequency=[dict(session="2026-12-15", entries=1, evidence=["M"])],
        sample_limitations=[],
    )
    data = single_result("F03", section)
    assert jobs.Report.model_validate(data)
    section[group][0]["evidence"] = ["M", "M"]
    reject(jobs.Report, data)


def test_claim_rejects_duplicate_support() -> None:
    claim = dict(
        original="Up 10%?",
        interpretation="Close change",
        observed="10%",
        source_at=NOW,
        verdict="supported",
        evidence=["M"],
    )
    data = single_result("F04", dict(claims=[claim]))
    assert jobs.Report.model_validate(data)
    claim["evidence"] = ["M", "M"]
    reject(jobs.Report, data)


def test_guard_rejects_unbound_evidence() -> None:
    checks = [dict(check, evidence=["M"]) for check in json.loads(BLOCKS[4])["checks"]]
    data = single_result("F05", dict(status="compliant", rule_version=1, checks=checks))
    assert jobs.Report.model_validate(data)
    checks[0]["evidence"] = ["foreign"]
    reject(jobs.Report, data)


def test_f01_alone_rejects_risk_without_stop() -> None:
    data = example("completed")
    data["workflows"] = ["F01"]
    del data["workflow_results"]["F02"]
    data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    assert jobs.Report.model_validate(data)
    data["sources"][2]["details"]["stop"] = None
    reject(jobs.Report, data)


@pytest.mark.parametrize("kind", ["gross_pnl", "limit_excess"])
def test_projected_amount_must_match_section(kind: str) -> None:
    data = example("completed")
    fact = next(f for f in data["findings"] if f["kind"] == kind)
    fact["inr"] = "7.00"
    reject(jobs.Report, data)


def test_consistent_strategy_cannot_disagree_with_autopsy() -> None:
    data = example("completed")
    data["findings"] = [f for f in data["findings"] if f["kind"] != "limit_excess"]
    assert jobs.Report.model_validate(data)
    data["workflow_results"]["F02"]["assessments"][0]["rules"][0].update(
        observed="2500.00", limit_excess="1500.00"
    )
    reject(jobs.Report, data)
