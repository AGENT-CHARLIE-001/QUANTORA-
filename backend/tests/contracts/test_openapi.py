"""Check the committed OpenAPI file. The exporter is used only for drift and its own checks."""

import copy
import importlib.util
import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from tests.contracts.test_wire import BLOCKS, BUY, F05, ROOT, example

DOCUMENT = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))


def valid(name: str, data: object) -> bool:
    schema = {"$ref": f"#/components/schemas/{name}", "components": DOCUMENT["components"]}
    return bool(Draft202012Validator(schema).is_valid(data))


def load_exporter() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "export_openapi", ROOT / "backend/scripts/export_openapi.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXPORTER = load_exporter()


def test_committed_file_is_current() -> None:
    assert EXPORTER.build() == DOCUMENT
    assert EXPORTER.problems(DOCUMENT) == []


def test_export_is_a_draft_until_charlie_freezes_it() -> None:
    """Only Charlie may authorise a freeze. Change this test only with that decision."""
    assert DOCUMENT["x-contract-status"] == {"frozen": False, "handler_parity": "pending"}
    assert "-draft." in DOCUMENT["info"]["version"]
    assert DOCUMENT["info"]["description"].startswith("DRAFT. This contract is not frozen")


def operation(document: Any, path: str, method: str) -> Any:
    return document["paths"]["/api/v1" + path][method]


def drop_status(path: str, method: str, status: str) -> Callable[[Any], None]:
    return lambda d: operation(d, path, method)["responses"].pop(status)


@pytest.mark.parametrize(
    "break_it",
    [
        lambda d: d["components"]["securitySchemes"].pop("apiKeyAuth"),
        lambda d: operation(d, "/trades", "get").update(
            security=[{"bearerAuth": ["portfolio:read"], "apiKeyAuth": ["portfolio:read"]}]
        ),
        lambda d: operation(d, "/trades", "get").update(security=[]),
        lambda d: operation(d, "/health", "get").pop("security"),
        drop_status("/portfolio", "get", "401"),
        drop_status("/portfolio", "get", "403"),
        drop_status("/paper/orders", "post", "409"),
        drop_status("/investigations/{id}/cancel", "post", "422"),
        lambda d: operation(d, "/investigations", "post")["responses"]["429"]["headers"].pop(
            "Retry-After"
        ),
        lambda d: operation(d, "/rules", "post")["responses"]["409"]["content"].clear(),
        lambda d: d["components"]["schemas"]["Report"]["properties"]["findings"].pop("maxItems"),
        lambda d: d["components"]["schemas"]["Fill"]["properties"]["quantity"].pop("maximum"),
        lambda d: d["components"]["schemas"]["Fill"]["properties"].update(
            price={"type": "integer", "maximum": 5}
        ),
        lambda d: d["components"]["schemas"]["Source"]["properties"].update(
            purpose={"anyOf": [{"type": "string"}, {"type": "null"}]}
        ),
    ],
)
def test_exporter_refuses_a_broken_document(break_it: Callable[[Any], None]) -> None:
    document = copy.deepcopy(DOCUMENT)
    break_it(document)
    assert EXPORTER.problems(document)


def test_examples_match_the_exported_schemas() -> None:
    seen = set()
    for path in DOCUMENT["paths"].values():
        for item in path.values():
            for part in [item.get("requestBody", {}), *item["responses"].values()]:
                media = part.get("content", {}).get("application/json", {})
                for name, value in media.get("examples", {}).items():
                    seen.add(name)
                    assert valid(media["schema"]["$ref"].rsplit("/", 1)[1], value["value"]), name
    assert seen == {Path(f).stem for f in (ROOT / "contracts/examples").glob("*.json")}


# The twelve P106-F2 values, each with a valid neighbour.
RULES = json.loads(BLOCKS[2])


@pytest.mark.parametrize(
    ("name", "good", "bad"),
    [
        ("InvestigationCommand", {"question": "x"}, {"question": "x", "inputs": {"F01": None}}),
        ("InvestigationCommand", {"question": "x"}, {"question": "x", "inputs": {}}),
        ("InvestigationCommand", {"workflows": ["F01"]}, {"workflows": ["F01", "F01"]}),
        ("GuardInput", F05, dict(F05, entry="-1")),
        ("PreviewCommand", BUY, dict(BUY, stop="0")),
        ("PreviewCommand", BUY, dict(BUY, stop="-190.00")),
        ("RuleCommand", RULES, dict(RULES, config=dict(RULES["config"], max_risk="0.00"))),
        ("RuleCommand", RULES, dict(RULES, config=dict(RULES["config"], max_exposure_pct="101"))),
        ("Error", example("denied-404"), dict(example("denied-404"), fields=None)),
        ("Investigation", example("completed"), dict(example("completed"), workflow_results={})),
        (
            "Investigation",
            example("completed"),
            dict(example("completed"), workflow_results={"F01": None}),
        ),
        (
            "Accepted",
            example("accepted"),
            dict(
                example("accepted"),
                investigation_id="inv.1",
                stream_url="/api/v1/investigations/inv_1/events",
            ),
        ),
        ("Receipt", json.loads(BLOCKS[5]), dict(json.loads(BLOCKS[5]), cash_after="-1")),
    ],
)
def test_schema_rejects_values_the_server_always_rejects(name: str, good: Any, bad: Any) -> None:
    assert valid(name, good)
    assert not valid(name, bad)


def test_export_documents_session_limits_and_times() -> None:
    schemas = DOCUMENT["components"]["schemas"]
    frequency = schemas["Frequency"]
    assert "check" not in frequency["required"]
    assert "no entry limit applied" in frequency["properties"]["check"]["description"]
    assert {"rule_effective_at", "session_opens_at"} <= set(schemas["FrequencyCheck"]["required"])
    about = DOCUMENT["info"]["description"]
    for text in ("T25:00:00Z", "10,000", "2,000", "never truncates"):
        assert text in about
    report = DOCUMENT["paths"]["/api/v1/investigations/{id}"]["get"]["description"]
    assert "at most one core amount of each kind" in report
    plan = schemas["Plan"]
    assert "trade_id" in plan["properties"] and "trade_id" not in plan["required"]
    assert "cannot be shown" in schemas["Frequency"]["properties"]["check"]["description"]
    limits = [
        response["description"]
        for path in DOCUMENT["paths"].values()
        for item in path.values()
        for status, response in item["responses"].items()
        if status == "429"
    ]
    assert len(limits) == 3 and all("RATE_LIMITED" in text for text in limits)
    reply = dict(expected_revision=1, field="as_of", value="2026-12-15T23:59:59Z")
    assert valid("InstantReply", reply)
    for bad in ("T25:00:00Z", "T10:60:00Z", "T10:00:60Z"):
        assert not valid("InstantReply", dict(reply, value=f"2026-12-15{bad}"))
